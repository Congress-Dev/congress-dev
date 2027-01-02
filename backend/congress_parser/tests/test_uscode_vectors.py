"""Search of the US Code by meaning, with a model that counts words"""

import asyncio
from datetime import datetime

import numpy as np
import pytest
from sqlalchemy import func, select, text

from congress_db.models import (
    LLMModel,
    LLMTask,
    PromptsBase,
    USCChapter,
    USCContent,
    USCEmbedding,
    USCEmbeddingIndex,
    USCRelease,
    USCSection,
    Version,
)
from congress_fastapi.handlers import uscode as handler
from congress_parser import uscode_vectors
from congress_parser.prompt_runners.embeddings import (
    EmbeddingError,
    EmbeddingModel,
    TextTooLong,
)
from congress_parser.prompt_runners.llm import TaskUnavailable

WORDS = ["farm", "ship", "tax"]


@pytest.fixture
def model_calls(monkeypatch):
    """Stands in for Ollama. A vector has the number of times each word occurs"""
    calls = []

    def embed(model, texts, host, query=False, timeout=0):
        if any(len(x.split()) > model.context for x in texts):
            raise TextTooLong("too long")
        calls.append((model.name, query, list(texts)))
        vectors = [[x.count(w) + 0.01 for w in WORDS] for x in texts]
        if model.name == "second":
            vectors = [x + [0.0] for x in vectors]
        return np.array([np.array(x) / np.linalg.norm(x) for x in vectors]), 5

    monkeypatch.setattr(uscode_vectors, "embed_and_count", embed)
    monkeypatch.setattr(uscode_vectors, "record_usage", lambda **x: None)
    return calls


@pytest.fixture
def database(session):
    if not session.execute(
        text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
    ).first():
        pytest.skip("pgvector is not installed")
    schema = session.execute(text("SELECT current_schema()")).scalar()
    found = session.execute(
        text(
            "SELECT nspname FROM pg_extension JOIN pg_namespace n"
            " ON n.oid = extnamespace WHERE extname = 'vector'"
        )
    ).scalar()
    if found is None:
        session.execute(text("CREATE EXTENSION vector"))
    else:
        # The tables of the test still come first
        session.execute(text(f'SET search_path = {schema}, "{found}"'))
    session.commit()
    PromptsBase.metadata.create_all(
        session.connection(),
        tables=[USCEmbeddingIndex.__table__, USCEmbedding.__table__],
        checkfirst=False,
    )
    for name in ["first", "second"]:
        session.add(
            LLMModel(provider="ollama", name=name, kind="embedding", context=200)
        )
    session.flush()
    session.add(
        LLMTask(
            key=uscode_vectors.TASK,
            title="Search",
            enabled=True,
            prompt_parts=[],
            llm_model_id=model_id(session, "first"),
        )
    )
    session.commit()
    return session


def model_id(session, name):
    return session.execute(
        select(LLMModel.llm_model_id).where(LLMModel.name == name)
    ).scalar_one()


def choose(session, name):
    session.get(LLMTask, uscode_vectors.TASK).llm_model_id = model_id(session, name)
    session.commit()


def add_release(session, law_number, sections):
    version = Version()
    session.add(version)
    session.flush()
    common = {"version_id": version.version_id}
    release = USCRelease(
        congress=119, law_number=law_number, completed_at=datetime.now(), **common
    )
    session.add(release)
    session.flush()
    chapter = USCChapter(
        long_title="COMMERCE", usc_release_id=release.usc_release_id, **common
    )
    session.add(chapter)
    session.flush()
    for ident, content in sections:
        section = USCSection(
            usc_ident=ident, usc_chapter_id=chapter.usc_chapter_id, **common
        )
        session.add(section)
        session.flush()
        common_content = {"usc_section_id": section.usc_section_id, **common}
        top = USCContent(
            usc_ident=ident, section_display="§ 1.", heading="Heading", **common_content
        )
        session.add(top)
        session.flush()
        if content:
            session.add(
                USCContent(
                    parent_id=top.usc_content_id, content_str=content, **common_content
                )
            )
    session.commit()


SECTIONS = [
    ("/us/usc/t15/s1", "farm <usccite src='/x'>farm</usccite>"),
    ("/us/usc/t15/s2", "ship"),
    ("/us/usc/t15/s3", "tax " * 500 + "ship " * 300),
    ("/us/usc/t15/s4", None),
    ("/us/usc/t5a/s1", "farm"),
    ("/us/usc/t15/s1", "ship, but the second one with this ident"),
]


def test_update_and_search(database, model_calls):
    add_release(database, 1, SECTIONS)
    with pytest.raises(TaskUnavailable):
        uscode_vectors.find_sections(database, "farm", 5, "host")

    counts = uscode_vectors.update_vectors(database, "host")
    assert counts == {"sections": 4, "embedded": 3, "removed": 0}
    texts = [x for _, _, batch in model_calls for x in batch]
    assert all(x.startswith("Commerce — § 1. Heading\n") for x in texts)
    assert not any("usccite" in x for x in texts)

    found = uscode_vectors.find_sections(database, "farm", 2, "host")
    assert found[0] == "/us/usc/t15/s1" and len(found) == 2
    assert model_calls[-1][1] is True
    # Found by one of its parts, and only once
    found = uscode_vectors.find_sections(database, "tax", 5, "host")
    assert found[0] == "/us/usc/t15/s3" and len(found) == 3


def test_only_changes_are_done_again(database, model_calls):
    add_release(database, 1, SECTIONS[:3])
    uscode_vectors.update_vectors(database, "host")
    model_calls.clear()
    assert uscode_vectors.update_vectors(database, "host")["embedded"] == 0
    assert model_calls == []

    add_release(database, 2, [SECTIONS[0], ("/us/usc/t15/s2", "farm")])
    counts = uscode_vectors.update_vectors(database, "host")
    assert counts == {"sections": 2, "embedded": 1, "removed": 1}

    # Other words before the text make other vectors
    database.get(LLMModel, model_id(database, "first")).document_prefix = "text: "
    database.commit()
    assert uscode_vectors.update_vectors(database, "host")["embedded"] == 2


def test_previous_model_is_used_until_the_new_one_is_complete(
    database, model_calls, monkeypatch
):
    monkeypatch.setattr(uscode_vectors, "SECTIONS_AT_ONCE", 1)
    add_release(database, 1, SECTIONS[:3])
    uscode_vectors.update_vectors(database, "host")
    choose(database, "second")

    working = uscode_vectors.embed_and_count

    def fails_on_ships(model, texts, *args, **options):
        if any("ship" in x for x in texts):
            raise EmbeddingError("stopped")
        return working(model, texts, *args, **options)

    monkeypatch.setattr(uscode_vectors, "embed_and_count", fails_on_ships)
    with pytest.raises(EmbeddingError):
        uscode_vectors.update_vectors(database, "host")
    database.rollback()
    index = database.get(USCEmbeddingIndex, model_id(database, "second"))
    assert (index.sections, index.sections_done, index.completed_at) == (3, 1, None)
    uscode_vectors.find_sections(database, "farm", 1, "host")
    assert model_calls[-1][0] == "first"

    monkeypatch.setattr(uscode_vectors, "embed_and_count", working)
    assert uscode_vectors.update_vectors(database, "host")["embedded"] == 2
    found = uscode_vectors.find_sections(database, "ship", 1, "host")
    assert (model_calls[-1][0], found) == ("second", ["/us/usc/t15/s2"])
    models = select(func.count(USCEmbedding.llm_model_id.distinct()))
    assert database.execute(models).scalar() == 1


def test_stops_when_turned_off_or_changed(database, model_calls, monkeypatch):
    monkeypatch.setattr(uscode_vectors, "SECTIONS_AT_ONCE", 1)
    add_release(database, 1, SECTIONS[:3])
    save = uscode_vectors.save_vectors

    def save_and_switch(session, *args):
        save(session, *args)
        choose(session, "second")

    monkeypatch.setattr(uscode_vectors, "save_vectors", save_and_switch)
    with pytest.raises(TaskUnavailable, match="changed"):
        uscode_vectors.update_vectors(database, "host")
    database.get(LLMTask, uscode_vectors.TASK).enabled = False
    database.commit()
    with pytest.raises(TaskUnavailable, match="off"):
        uscode_vectors.update_vectors(database, "host")


def test_long_texts_are_halved(model_calls):
    model = EmbeddingModel("ollama", "first", context=10)
    vectors = uscode_vectors.embed_parts(model, ["farm", "ship " * 35], "host")
    assert vectors.shape == (2, 3)
    assert np.linalg.norm(vectors, axis=1) == pytest.approx([1, 1])
    assert vectors.argmax(axis=1).tolist() == [0, 1]


@pytest.mark.parametrize("error", [TaskUnavailable("off"), EmbeddingError("down")])
def test_falls_back_to_chroma(monkeypatch, error):
    def search(query, count):
        raise error

    async def chroma(query, count):
        return [query, count]

    async def contents(idents):
        assert idents == ["farms", 3]
        return []

    async def chapters(titles):
        return []

    monkeypatch.setattr(handler.uscode_vectors, "search", search)
    monkeypatch.setattr(handler, "search_chroma", chroma)
    monkeypatch.setattr(handler, "get_usc_content_by_citations", contents)
    monkeypatch.setattr(handler, "get_usc_chapter_by_short_titles", chapters)
    assert asyncio.run(handler.search_uscode("farms", 3)) == []
