"""Search within a bill, with a model that counts words"""

import asyncio
from datetime import datetime

import httpx
import pytest
from sqlalchemy import func, select

from congress_db.models import (
    Legislation,
    LegislationChamber,
    LegislationContent,
    LegislationEmbedding,
    LegislationEmbeddingState,
    LegislationType,
    LegislationVersion,
    LegislationVersionEnum,
    LLMModel,
    LLMTask,
    PromptsBase,
    USCChapter,
    USCContent,
    USCContentDiff,
    USCSection,
    Version,
)
from congress_parser import bill_search, uscode_vectors
from congress_parser.bill_search import Condition, keep_phrases, read_marks
from congress_parser.prompt_runners.embeddings import EmbeddingError
from congress_parser.prompt_runners.llm import TaskUnavailable
from congress_parser.synonyms import parse_search
from congress_parser.tests.test_uscode_vectors import (  # noqa: F401
    database,
    model_calls,
    model_id,
)


def test_read_marks():
    assert read_marks("a \x02b\x03 c\x02d\x03") == ("a b cd", [(2, 3), (5, 6)])
    assert read_marks(None) == ("", [])


def test_only_whole_phrases_are_kept():
    text = "Income of income-based repayment plans; Department of Defense"
    words = [(0, 6), (10, 16), (17, 22), (23, 32), (40, 50), (54, 61)]
    found = keep_phrases(
        text, words, ["income-based repayment", "departments of defense"]
    )
    assert [text[a:b] for a, b in found] == [
        "income-based repayment",
        "Department of Defense",
    ]


class Bill:
    """Writes a bill, and the US Code that it changes"""

    def __init__(self, session):
        self.session = session
        self.usc_version = self.add(Version()).version_id
        self.legislation = self.add(
            Legislation(
                title="Bill",
                number=1,
                chamber=LegislationChamber.House,
                legislation_type=LegislationType.Bill,
            )
        )
        self.new_version()

    def add(self, row):
        self.session.add(row)
        self.session.flush()
        return row

    def new_version(self, kind=LegislationVersionEnum.IH):
        self.version = self.add(
            LegislationVersion(
                legislation_id=self.legislation.legislation_id,
                legislation_version=kind,
                version_id=self.add(Version()).version_id,
                parsed_at=datetime(2027, 1, 1),
            )
        )
        self.id = self.version.legislation_version_id

    def write(self, content=None, heading=None, parent=None, kind=None):
        return self.add(
            LegislationContent(
                legislation_version_id=self.id,
                parent_id=parent and parent.legislation_content_id,
                heading=heading,
                content_str=content,
                content_type=kind or ("paragraph" if parent else "section"),
            )
        )

    def add_code(self, title, number, heading, *provisions):
        common = {"version_id": self.usc_version}
        chapter = self.add(
            USCChapter(short_title=title, long_title=f"TITLE {title}", **common)
        )
        section = self.add(
            USCSection(
                usc_ident=f"/us/usc/t{title}/s{number}",
                number=number,
                heading=heading,
                usc_chapter_id=chapter.usc_chapter_id,
                **common,
            )
        )
        common["usc_section_id"] = section.usc_section_id
        top = self.add(USCContent(heading=heading, **common))
        return [
            (
                chapter,
                self.add(
                    USCContent(content_str=x, parent_id=top.usc_content_id, **common)
                ),
            )
            for x in provisions
        ]

    def change(self, clause, provision):
        chapter, content = provision
        self.add(
            USCContentDiff(
                usc_content_id=content.usc_content_id,
                usc_section_id=content.usc_section_id,
                usc_chapter_id=chapter.usc_chapter_id,
                version_id=self.version.version_id,
                legislation_content_id=clause.legislation_content_id,
            )
        )


@pytest.fixture
def bill(session):
    return Bill(session)


def find(bill, text):
    condition = Condition(parse_search(text))
    return (
        bill_search.find_clauses(bill.session, bill.id, condition),
        bill_search.find_code(bill.session, bill.id, condition),
    )


def test_clauses_with_the_words_or_their_synonyms(bill):
    section = bill.write(heading="Nutrition")
    snap = bill.write(
        "The supplemental nutrition assistance program <b>ends</b>", "SNAP", section
    )
    bill.write("Assistance with supplemental nutrition", parent=section)
    clauses, code = find(bill, "food stamps")
    assert [x["legislation_content_id"] for x in clauses] == [
        snap.legislation_content_id
    ]
    assert clauses[0]["heading_ranges"] == [(0, 4)]
    assert clauses[0]["content_ranges"] == [(4, 37)]
    assert code == []


def test_endings_and_places(bill):
    bill.write("A taxpayer pays taxes on the taxable amount")
    ((clause,), _) = find(bill, "tax")
    assert clause["content_ranges"] == [(2, 10), (16, 21), (29, 36)]


def test_all_words_have_to_be_found(bill):
    bill.write("Guns")
    both = bill.write("Taxes on firearms")
    clauses, _ = find(bill, "gun taxes")
    assert [x["legislation_content_id"] for x in clauses] == [
        both.legislation_content_id
    ]


def test_only_what_changes_in_the_code_counts(bill):
    first, second = bill.add_code(
        "42", "1", "Plans", "About <usccite src='/x'>child care</usccite>", "About boats"
    )
    one = bill.write("Subsection (a) is amended")
    bill.change(one, first)
    two = bill.write("Subsection (b) is amended")
    bill.change(two, second)

    clauses, (code,) = find(bill, "daycare")
    assert clauses == []
    assert code["legislation_content_id"] == one.legislation_content_id
    assert (code["title"], code["number"], code["heading"]) == ("42", "1", "Plans")
    assert code["excerpt"] == "Plans — About child care"
    assert code["excerpt_ranges"] == [(14, 24)]
    # Headings are about everything below them, and a section is listed once
    bill.change(one, second)
    _, code = find(bill, "plans")
    assert [x["legislation_content_id"] for x in code] == [
        one.legislation_content_id,
        two.legislation_content_id,
    ]


def test_whole_titles(bill):
    (meals,) = bill.add_code("26", "274", "Expenses", "No deduction for meals")
    (other,) = bill.add_code("7", "1", "Farms", "Farms")
    clause = bill.write("Section 274 is amended")
    bill.change(clause, meals)
    bill.change(clause, other)
    _, (code,) = find(bill, "taxes")
    assert (code["number"], code["excerpt_ranges"]) == ("274", [])
    # The other words still have to be there
    assert find(bill, "taxes on meals")[1] == []
    assert len(find(bill, "tax meals")[1]) == 1


def test_changes_of_other_bills_are_left_out(bill):
    (meals,) = bill.add_code("26", "274", "Expenses", "meals")
    bill.change(bill.write("x"), meals)
    bill.new_version()
    bill.write("x")
    assert find(bill, "meals") == ([], [])


def test_unknown_version_and_empty_search(bill):
    assert bill_search.search_bill(bill.session, bill.id + 1, "tax") is None
    bill.write("tax")
    for text in ["?", "the"]:
        found = bill_search.search_bill(bill.session, bill.id, text)
        assert (found["clauses"], found["code"], found["related"]) == ([], [], [])


@pytest.fixture
def vectors(database, model_calls, monkeypatch):  # noqa: F811
    PromptsBase.metadata.create_all(
        database.connection(),
        tables=[LegislationEmbeddingState.__table__, LegislationEmbedding.__table__],
        checkfirst=False,
    )
    database.add(
        LLMTask(
            key=bill_search.TASK,
            title="Search",
            enabled=True,
            prompt_parts=[],
            llm_model_id=model_id(database, "first"),
        )
    )
    database.commit()
    monkeypatch.setattr(bill_search, "ollama_host", lambda: "host")
    bill_search.embed_query.cache_clear()
    return Bill(database)


def choose(session, name):
    session.get(LLMTask, bill_search.TASK).llm_model_id = model_id(session, name)
    session.commit()


def update(bill):
    return bill_search.update_vectors(bill.session, "host")


def test_related_sections(vectors, model_calls):  # noqa: F811
    bill = vectors
    for _ in range(30):
        bill.write("tax")
    # The model knows that these are about ships, the words don't say so
    ship = bill.write("shipyard shipyard shipyard shipyard")
    quoted = bill.write("farm", parent=ship, kind="quoted-block")
    bill.write("farm", parent=quoted)
    match = bill.write("ship")
    assert update(bill) == {"bills": 1, "sections": 32}
    found = bill_search.search_bill(bill.session, bill.id, "ship")
    assert [x["legislation_content_id"] for x in found["clauses"]] == [
        match.legislation_content_id
    ]
    assert found["related"] == [ship.legislation_content_id]
    # The same search isn't embedded twice
    count = len(model_calls)
    bill_search.search_bill(bill.session, bill.id, "ship")
    assert len(model_calls) == count


def test_changed_sections_are_in_the_text(vectors):
    (provision,) = vectors.add_code("26", "30D", "Clean vehicle credit", "x")
    section = vectors.write(heading="Termination")
    clause = vectors.write("Section 30D is repealed", parent=section)
    vectors.change(clause, provision)
    parts = bill_search.read_parts(vectors.session, vectors.id, 350)
    assert parts == {
        section.legislation_content_id: [
            "Termination\nChanges Title 26: Clean vehicle credit\n"
            "Termination\n\tSection 30D is repealed"
        ]
    }


def test_only_changes_are_done_again(vectors, model_calls):  # noqa: F811
    bill = vectors
    bill.write("farm")
    ship = bill.write("ship")
    assert update(bill) == {"bills": 1, "sections": 2}
    assert update(bill) == {"bills": 0, "sections": 0}
    # Its amendments were parsed again
    ship.content_str = "tax"
    bill.version.parsed_at = datetime(2027, 1, 2)
    bill.session.commit()
    assert update(bill) == {"bills": 1, "sections": 1}

    # Only the version that the site shows has vectors
    bill.new_version(LegislationVersionEnum.EH)
    bill.write("farm")
    bill.session.commit()
    assert update(bill) == {"bills": 1, "sections": 1}
    assert count(bill, LegislationEmbedding) == count(bill, LegislationEmbeddingState)


def count(bill, table):
    return bill.session.execute(select(func.count()).select_from(table)).scalar()


def test_previous_model_is_used_until_the_bill_is_done(
    vectors, model_calls, monkeypatch  # noqa: F811
):
    bill = vectors
    bill.write("farm")
    update(bill)
    choose(bill.session, "second")
    bill_search.score_sections(bill.session, bill.id, "farm")
    assert model_calls[-1][:2] == ("first", True)

    def fails(*args, **options):
        raise EmbeddingError("stopped")

    with monkeypatch.context() as patch:
        patch.setattr(uscode_vectors, "embed_and_count", fails)
        with pytest.raises(EmbeddingError):
            update(bill)
    bill.session.rollback()
    assert count(bill, LegislationEmbedding) == 1
    assert update(bill) == {"bills": 1, "sections": 1}
    bill_search.score_sections(bill.session, bill.id, "farm")
    assert model_calls[-1][:2] == ("second", True)
    assert count(bill, LegislationEmbedding) == 1


@pytest.mark.parametrize("error", [TaskUnavailable("off"), EmbeddingError("down")])
def test_matches_do_not_need_the_model(bill, monkeypatch, error):
    def fails(*args, **options):
        raise error

    monkeypatch.setattr(bill_search, "find_related", fails)
    bill.write("tax")
    found = bill_search.search_bill(bill.session, bill.id, "tax")
    assert len(found["clauses"]) == 1 and found["related"] == []


def test_settings_of_the_model_make_other_vectors(vectors):
    vectors.write("farm")
    update(vectors)
    model = vectors.session.get(LLMModel, model_id(vectors.session, "first"))
    model.document_prefix = "text: "
    vectors.session.commit()
    assert update(vectors) == {"bills": 1, "sections": 1}


def test_endpoint(bill, monkeypatch):
    from congress_fastapi.app import app

    clause = bill.write("tax")
    monkeypatch.setattr(
        bill_search,
        "search",
        lambda version_id, query: bill_search.search_bill(
            bill.session, version_id, query
        ),
    )

    def get(version_id, **params):
        async def request():
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                path = f"/legislation_version/{version_id}/search"
                return await client.get(path, params=params)

        return asyncio.run(request())

    response = get(bill.id, query="taxes")
    assert response.status_code == 200
    (found,) = response.json()["clauses"]
    assert found == {
        "legislation_content_id": clause.legislation_content_id,
        "heading_ranges": [],
        "content_ranges": [[0, 3]],
    }
    assert get(bill.id + 1, query="taxes").status_code == 404
    assert get(bill.id, query="").status_code == 422
    assert get(bill.id, query="x" * 201).status_code == 422
