"""
Search of the US Code by meaning, with the embedding model of the task uscode_search.

Each section is split into parts that have a vector each, and is as close to a question as
its closest part. All of them are compared every time, which takes a fraction of a second.
An index would need to know the size of the vectors, which depends on the model.

Vectors of different models can't be compared. So after another model is chosen, the
vectors of the previous one are used until the new one has done every section.
"""

import hashlib
import json
import logging
import re
import time
from collections import defaultdict
from dataclasses import replace
from typing import Dict, List, Optional, Tuple

import numpy as np
from sqlalchemy import bindparam, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as OrmSession

from congress_db.models import (
    LLMModel,
    LLMTask,
    USCChapter,
    USCContent,
    USCEmbedding,
    USCEmbeddingIndex,
    USCSection,
    Vector,
)
from congress_db.releases import get_latest_release
from congress_db.session import engine
from congress_parser.prompt_runners.embeddings import (
    EmbeddingError,
    EmbeddingModel,
    TextTooLong,
    embed_and_count,
    find_model,
    normalize,
    split_text,
)
from congress_parser.prompt_runners.llm import (
    TaskUnavailable,
    ollama_host,
    record_usage,
)
from congress_parser.prompt_runners.utils import (
    get_usc_content_by_parent_and_id,
    print_clause,
)

TASK = "uscode_search"
PART_WORDS = 350
BATCH_SIZE = 16
SECTIONS_AT_ONCE = 50
# Someone is waiting for it. Ollama may have to load the model first
SEARCH_TIMEOUT = 30

# Not those of the appendices, which the site has no pages for
SECTION_IDENT = "^/us/usc/t[0-9]+/s[^/]+$"
TAG = re.compile(r"</?usccite[^>]*>")


def to_embedding_model(row: LLMModel) -> EmbeddingModel:
    settings = {
        "context": row.context,
        "document_prefix": row.document_prefix,
        "query_prefix": row.query_prefix,
    }
    model = find_model(f"{row.provider}/{row.name}")
    return replace(model, **{k: x for k, x in settings.items() if x is not None})


def get_chosen_model(session, key: str = TASK) -> Tuple[int, EmbeddingModel]:
    task = session.get(LLMTask, key, populate_existing=True)
    if task is None or not task.enabled:
        raise TaskUnavailable(f"{key} is turned off")
    row = (
        session.get(LLMModel, task.llm_model_id, populate_existing=True)
        if task.llm_model_id
        else None
    )
    if row is None or not row.enabled or row.kind != "embedding":
        raise TaskUnavailable(f"{key} has no embedding model that is turned on")
    return row.llm_model_id, to_embedding_model(row)


def call_model(
    model: EmbeddingModel, texts: List[str], host: str, key: str = TASK, **options
) -> np.ndarray:
    """Embeds texts and records the usage"""
    start_time = time.monotonic()
    tokens, error = 0, None
    try:
        vectors, tokens = embed_and_count(model, texts, host, **options)
        return vectors
    except EmbeddingError as problem:
        error = type(problem).__name__
        raise
    finally:
        record_usage(
            task_key=key,
            provider=model.provider,
            model=model.name,
            input_tokens=tokens,
            duration_ms=int((time.monotonic() - start_time) * 1000),
            error=error,
        )


def embed_parts(
    model: EmbeddingModel, texts: List[str], host: str, key: str = TASK
) -> np.ndarray:
    """
    Embeds texts that may have more tokens than expected, such as tables of numbers. Those
    get the average of their halves.
    """
    try:
        return call_model(model, texts, host, key)
    except TextTooLong:
        if len(texts) > 1:
            middle = len(texts) // 2
            halves = [texts[:middle], texts[middle:]]
            return np.vstack([embed_parts(model, x, host, key) for x in halves])
        middle = len(texts[0]) // 2
        if middle == 0:
            raise
        halves = embed_parts(model, [texts[0][:middle], texts[0][middle:]], host, key)
        return normalize(halves.mean(axis=0, keepdims=True))


def list_sections(session, version_id: int) -> List[Tuple[int, str, str]]:
    """The id, ident and name of the title of each section"""
    rows = session.execute(
        select(USCSection.usc_section_id, USCSection.usc_ident, USCChapter.long_title)
        .join(USCChapter, USCChapter.usc_chapter_id == USCSection.usc_chapter_id)
        .where(
            USCSection.version_id == version_id,
            USCSection.usc_ident.op("~")(SECTION_IDENT),
        )
        .order_by(USCSection.usc_section_id)
    )
    # A few idents occur twice, pages show the first one
    found: Dict[str, Tuple[int, str, str]] = {}
    for section_id, ident, title in rows:
        found.setdefault(ident, (section_id, ident, (title or "").strip().capitalize()))
    return list(found.values())


def read_parts(
    session, version_id: int, sections: List[Tuple[int, str, str]], max_words: int
) -> Dict[str, List[str]]:
    """The text of sections in parts, which all start with the title and the heading"""
    contents = defaultdict(list)
    for row in session.execute(
        select(USCContent)
        .where(
            USCContent.usc_section_id.in_([x[0] for x in sections]),
            USCContent.version_id == version_id,
        )
        .order_by(USCContent.usc_content_id)
    ).scalars():
        contents[row.usc_section_id].append(row)

    parts = {}
    for section_id, ident, title in sections:
        rows = contents[section_id]
        # Repealed sections only have a heading, or nothing
        if not any((x.content_str or "").strip() for x in rows):
            parts[ident] = []
            continue
        by_parent, by_id = get_usc_content_by_parent_and_id(rows)
        text = TAG.sub("", print_clause(by_id, by_parent, rows[0].usc_content_id))
        name = f"{rows[0].section_display or ''} {rows[0].heading or ''}".strip()
        header = f"{title} — {name}"
        room = max(max_words - len(header.split()), max_words // 2)
        parts[ident] = [f"{header}\n{x}" for x in split_text(text, room)]
    return parts


def hash_parts(model: EmbeddingModel, parts: List[str]) -> str:
    values = [model.document_prefix, parts]
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def update_vectors(session, host: Optional[str] = None) -> Dict[str, int]:
    """
    Embeds the sections of the latest release that are new or changed. Saves as it goes,
    so a run that was stopped continues where it was.
    """
    model_id, model = get_chosen_model(session)
    host = host or ollama_host()
    version_id = get_latest_release(session).version_id
    sections = list_sections(session, version_id)
    if not sections:
        raise TaskUnavailable("The latest release has no sections")
    stored = dict(
        session.execute(
            select(USCEmbedding.usc_ident, USCEmbedding.text_hash)
            .where(USCEmbedding.llm_model_id == model_id)
            .distinct()
        ).all()
    )
    progress = {"sections": len(sections), "sections_done": 0}
    session.execute(
        insert(USCEmbeddingIndex)
        .values(llm_model_id=model_id, **progress)
        .on_conflict_do_update(
            index_elements=["llm_model_id"], set_={**progress, "updated_at": func.now()}
        )
    )
    session.commit()

    counts = {"sections": len(sections), "embedded": 0, "removed": 0}
    unused = set(stored)
    max_words = min(PART_WORDS, model.max_words)
    for start in range(0, len(sections), SECTIONS_AT_ONCE):
        # This can take hours, so notice when it's turned off or changed
        if get_chosen_model(session) != (model_id, model):
            raise TaskUnavailable("The model was changed, the next run uses the new one")
        group = sections[start : start + SECTIONS_AT_ONCE]
        parts = read_parts(session, version_id, group, max_words)
        # Ends the transaction while the model works
        session.commit()
        hashes = {k: hash_parts(model, x) for k, x in parts.items() if x}
        unused.difference_update(hashes)
        changed = [k for k, x in hashes.items() if stored.get(k) != x]
        save_vectors(session, model_id, model, host, changed, parts, hashes)
        counts["embedded"] += len(changed)
        index = session.get(USCEmbeddingIndex, model_id)
        index.sections_done = start + len(group)
        index.updated_at = func.now()
        session.commit()
        if changed:
            logging.info(f"{start + len(group)} of {len(sections)} sections")

    counts["removed"] = len(unused)
    session.execute(
        delete(USCEmbedding).where(
            USCEmbedding.llm_model_id == model_id, USCEmbedding.usc_ident.in_(unused)
        )
    )
    index = session.get(USCEmbeddingIndex, model_id)
    index.completed_at = func.coalesce(USCEmbeddingIndex.completed_at, func.now())
    # Search doesn't need the other models anymore
    for table in [USCEmbedding, USCEmbeddingIndex]:
        session.execute(
            delete(table)
            .where(table.llm_model_id != model_id)
            .execution_options(synchronize_session=False)
        )
    session.commit()
    return counts


def save_vectors(
    session,
    model_id: int,
    model: EmbeddingModel,
    host: str,
    idents: List[str],
    parts: Dict[str, List[str]],
    hashes: Dict[str, str],
) -> None:
    # Texts of the same length take the least time together
    todo = sorted(
        ((ident, number, x) for ident in idents for number, x in enumerate(parts[ident])),
        key=lambda x: len(x[2]),
    )
    rows = []
    for start in range(0, len(todo), BATCH_SIZE):
        batch = todo[start : start + BATCH_SIZE]
        vectors = embed_parts(model, [x[2] for x in batch], host)
        rows += [
            {
                "llm_model_id": model_id,
                "usc_ident": ident,
                "part": number,
                "text_hash": hashes[ident],
                "vector": vector.tolist(),
            }
            for (ident, number, _), vector in zip(batch, vectors)
        ]
    if rows:
        session.execute(
            delete(USCEmbedding).where(
                USCEmbedding.llm_model_id == model_id,
                USCEmbedding.usc_ident.in_(idents),
            )
        )
        session.execute(insert(USCEmbedding), rows)


def find_sections(session, query: str, count: int, host: Optional[str] = None) -> List[str]:
    """The idents of the sections that are closest to the text, the closest first"""
    task = session.get(LLMTask, TASK)
    if task is None or not task.enabled:
        raise TaskUnavailable(f"{TASK} is turned off")
    row = (
        session.execute(
            select(LLMModel)
            .join(
                USCEmbeddingIndex,
                USCEmbeddingIndex.llm_model_id == LLMModel.llm_model_id,
            )
            .where(USCEmbeddingIndex.completed_at.isnot(None))
            .order_by(
                (LLMModel.llm_model_id == task.llm_model_id).desc().nullslast(),
                USCEmbeddingIndex.completed_at.desc(),
            )
            .limit(1)
        )
        .scalars()
        .first()
    )
    if row is None:
        raise TaskUnavailable("No model has done all sections yet")
    model_id, model = row.llm_model_id, to_embedding_model(row)
    host = host or ollama_host()
    session.rollback()
    (vector,) = call_model(model, [query], host, query=True, timeout=SEARCH_TIMEOUT)
    distance = USCEmbedding.vector.op("<=>")(bindparam("query", vector, type_=Vector))
    return (
        session.execute(
            select(USCEmbedding.usc_ident)
            .where(USCEmbedding.llm_model_id == model_id)
            .group_by(USCEmbedding.usc_ident)
            .order_by(func.min(distance), USCEmbedding.usc_ident)
            .limit(count)
        )
        .scalars()
        .all()
    )


def search(query: str, count: int) -> List[str]:
    with OrmSession(engine) as session:
        return find_sections(session, query, count)
