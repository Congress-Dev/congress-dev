"""
Search within the text of one version of a bill.

There are two kinds of results. Matches have the words of the search, or those of a
synonym (see synonyms.py), in a clause or in the part of the US Code that the clause
changes. They are certain and say where the words are, so the page can filter with them.
Related sections are close in meaning according to an embedding model. Those scores don't
say where related ends, so they are only a short list next to the matches.

Only the provision that changes counts, with the headings above it, and not the rest of its
section. Otherwise most searches would find every bill that changes a long section, such
as 42 U.S.C. 1396a. What changes is taken from the diffs, because citations in the text
often depend on other clauses: "Section 24(h) is amended".
"""

import hashlib
import json
import logging
import re
from collections import defaultdict
from functools import lru_cache
from statistics import mean, pstdev
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, bindparam, delete, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as OrmSession

from congress_db.models import (
    LegislationContent,
    LegislationEmbedding,
    LegislationEmbeddingState,
    LegislationVersion,
    LLMModel,
    LLMTask,
    USCChapter,
    USCContentDiff,
    USCSection,
    Vector,
)
from congress_db.session import engine
from congress_parser.prompt_runners.embeddings import EmbeddingModel, split_text
from congress_parser.prompt_runners.llm import TaskUnavailable, ollama_host
from congress_parser.prompt_runners.utils import (
    get_legis_by_parent_and_id,
    print_clause,
)
from congress_parser.sections import read_sections
from congress_parser.synonyms import Search, parse_search
from congress_parser.uscode_vectors import (
    BATCH_SIZE,
    PART_WORDS,
    SEARCH_TIMEOUT,
    call_model,
    embed_parts,
    get_chosen_model,
    to_embedding_model,
)

TASK = "bill_search"
MAX_RELATED = 5
# How far above the average of its bill a section has to score to be related, in standard
# deviations. In a bill with few sections there is nothing to compare with.
MIN_DEVIATIONS = 2
# And how far compared with the closest section
MIN_SHARE = 0.5
# The same when the words were found, the list is less needed then
MIN_SHARE_FOUND = 0.75
MIN_SECTIONS = 10
# Names of sections of the US Code to put before the text of a section that changes them
MAX_NAMES = 8

# Around the words that were found. Neither is ever in a text
START, STOP = "\x02", "\x03"
MARKS = f'StartSel="{START}", StopSel="{STOP}"'

Range = Tuple[int, int]
TOKEN = re.compile(r"[A-Za-z0-9]+")


def read_marks(marked: Optional[str]) -> Tuple[str, List[Range]]:
    """The text without the marks, and where they were"""
    plain, ranges, length = [], [], 0
    for index, part in enumerate((marked or "").split(START)):
        found, _, rest = part.partition(STOP) if index else ("", "", part)
        if found:
            ranges.append((length, length + len(found)))
        plain += [found, rest]
        length += len(found) + len(rest)
    return "".join(plain), ranges


def same_word(word: str, wanted: str) -> bool:
    """Whether words may only differ in their ending. Postgres already compared them"""
    length = min(len(word), len(wanted), 4)
    return word == wanted or (length > 2 and word[:length] == wanted[:length])


def keep_phrases(content: str, ranges: List[Range], phrases: List[str]) -> List[Range]:
    """
    Joins the words that were found to phrases. Postgres marks every word of a phrase, also
    where it is on its own: "income" for "income-based repayment".
    """
    words = [(x.start(), x.end(), x[0].lower()) for x in TOKEN.finditer(content)]
    marked = [any(a < end and start < b for a, b in ranges) for start, end, _ in words]
    wanted = [[x.lower() for x in TOKEN.findall(phrase)] for phrase in phrases]
    found: List[Range] = []
    index = 0
    while index < len(words):
        size = 0
        for phrase in wanted:
            there = words[index : index + len(phrase)]
            if len(there) == len(phrase) > size and all(
                # Words like "of" are never marked
                same_word(word, x) if is_marked else word == x
                for (_, _, word), is_marked, x in zip(there, marked[index:], phrase)
            ):
                size = len(phrase) if any(marked[index : index + len(phrase)]) else 0
        if size:
            found.append((words[index][0], words[index + size - 1][1]))
        index += size or 1
    return found


class Condition:
    """The SQL for what has to be found, which uses the english endings of Postgres"""

    def __init__(self, search: Search):
        self.values: Dict[str, Any] = {}
        self.phrases = [x for piece in search.pieces for x in piece.phrases]
        self.pieces = []
        for number, piece in enumerate(search.pieces):
            names = []
            for index, phrase in enumerate(piece.phrases):
                name = f"phrase_{number}_{index}"
                self.values[name] = phrase
                names.append(f"phraseto_tsquery('english', :{name})")
            self.values[f"titles_{number}"] = list(piece.titles)
            self.pieces.append("(" + " || ".join(names) + ")")

    @property
    def query(self) -> str:
        return " && ".join(self.pieces)

    @property
    def any_piece(self) -> str:
        return " || ".join(self.pieces)

    def in_code(self, vector: str, title: str) -> str:
        """Whole titles can be about something, and then each provision in them is"""
        return " AND ".join(
            f"({vector} @@ {piece} OR {title} = ANY(CAST(:titles_{number} AS varchar[])))"
            for number, piece in enumerate(self.pieces)
        )


def find_clauses(session, version_id: int, condition: Condition) -> List[dict]:
    """Clauses with the words in their heading or their text"""
    rows = session.execute(
        text(
            f"""
            WITH search AS (SELECT {condition.query} AS query)
            SELECT legislation_content_id, heading, content_str,
                ts_headline('english', heading, query, :options) AS marked_heading,
                ts_headline('english', content_str, query, :options) AS marked_content
            FROM legislation_content, search
            WHERE legislation_version_id = :version_id
                AND to_tsvector('english', concat_ws(' ', heading, content_str)) @@ query
            ORDER BY legislation_content_id
            """
        ),
        {
            **condition.values,
            "version_id": version_id,
            "options": f"HighlightAll=true, {MARKS}",
        },
    )
    clauses = []
    for content_id, heading, content, *marked in rows:
        ranges = []
        for original, value in zip([heading, content], marked):
            plain, found = read_marks(value)
            # The places are only right for the same text
            found = keep_phrases(plain, found, condition.phrases)
            ranges.append(found if plain == (original or "") else [])
        clauses.append(
            {
                "legislation_content_id": content_id,
                "heading_ranges": ranges[0],
                "content_ranges": ranges[1],
            }
        )
    return clauses


def find_code(session, version_id: int, condition: Condition) -> List[dict]:
    """
    Clauses that change a part of the US Code with the words in it, or in the headings
    above it. Has one result for each section that a clause changes.
    """
    rows = session.execute(
        text(
            f"""
            WITH RECURSIVE diff AS (
                SELECT DISTINCT d.legislation_content_id, d.usc_content_id,
                    d.usc_section_id, d.usc_chapter_id
                FROM legislation_version v
                JOIN usc_content_diff d ON d.version_id = v.version_id
                WHERE v.legislation_version_id = :version_id
                    AND d.legislation_content_id IS NOT NULL
            ), chain AS (
                SELECT usc_content_id AS changed, usc_content_id, parent_id, 0 AS depth,
                    concat_ws(' ', heading, content_str) AS part
                FROM usc_content
                WHERE usc_content_id IN (SELECT usc_content_id FROM diff)
                UNION ALL
                SELECT chain.changed, c.usc_content_id, c.parent_id, depth + 1, c.heading
                FROM chain JOIN usc_content c ON c.usc_content_id = chain.parent_id
            ), provision AS (
                SELECT changed, regexp_replace(
                    string_agg(trim(part), ' — ' ORDER BY depth DESC)
                        FILTER (WHERE trim(part) <> ''),
                    '</?usccite[^>]*>', '', 'g') AS part
                FROM chain GROUP BY changed
            )
            SELECT diff.legislation_content_id, s.usc_section_id, s.usc_ident, s.number,
                s.section_display, s.heading, h.short_title,
                ts_headline('english', p.part, {condition.any_piece}, :options) AS marked
            FROM diff
            JOIN provision p ON p.changed = diff.usc_content_id
            JOIN usc_section s ON s.usc_section_id = diff.usc_section_id
            JOIN usc_chapter h ON h.usc_chapter_id = diff.usc_chapter_id
            WHERE {condition.in_code("to_tsvector('english', p.part)", "h.short_title")}
            ORDER BY diff.legislation_content_id, diff.usc_content_id
            """
        ),
        {
            **condition.values,
            "version_id": version_id,
            "options": f"MaxFragments=1, MaxWords=35, MinWords=15, {MARKS}",
        },
    )
    found: Dict[Tuple[int, int], dict] = {}
    for row in rows:
        excerpt, ranges = read_marks(row.marked)
        ranges = keep_phrases(excerpt, ranges, condition.phrases)
        key = (row.legislation_content_id, row.usc_section_id)
        # A part with the words says more than one that is only in the right title
        if key in found and (found[key]["excerpt_ranges"] or not ranges):
            continue
        found[key] = {
            "legislation_content_id": row.legislation_content_id,
            "usc_section_id": row.usc_section_id,
            "usc_ident": row.usc_ident,
            "title": row.short_title,
            "number": row.number,
            "heading": row.heading,
            "excerpt": excerpt,
            "excerpt_ranges": ranges,
        }
    return list(found.values())


def read_bill_sections(session, version_id: int) -> Tuple[List, Dict[int, List]]:
    """All rows of the bill, and those of each section by the id of the section"""
    rows = (
        session.execute(
            select(LegislationContent)
            .where(LegislationContent.legislation_version_id == version_id)
            .order_by(LegislationContent.legislation_content_id)
        )
        .scalars()
        .all()
    )
    sections: Dict[int, List] = {x.content_id: [] for x in read_sections(rows)}
    section_of: Dict[int, Optional[int]] = {}
    for row in rows:
        content_id = row.legislation_content_id
        # Parents are stored before their children
        section = content_id if content_id in sections else section_of.get(row.parent_id)
        section_of[content_id] = section
        if section is not None:
            sections[section].append(row)
    return rows, sections


def read_changed_names(session, version_id: int) -> Dict[int, List[str]]:
    """The names of the sections of the US Code that each clause changes"""
    rows = session.execute(
        select(
            USCContentDiff.legislation_content_id,
            USCChapter.long_title,
            USCSection.heading,
        )
        .distinct()
        .join(LegislationVersion, LegislationVersion.version_id == USCContentDiff.version_id)
        .join(USCSection, USCSection.usc_section_id == USCContentDiff.usc_section_id)
        .join(USCChapter, USCChapter.usc_chapter_id == USCContentDiff.usc_chapter_id)
        .where(LegislationVersion.legislation_version_id == version_id)
        .order_by(USCContentDiff.legislation_content_id, USCSection.heading)
    )
    names = defaultdict(list)
    for content_id, title, heading in rows:
        name = f"{(title or '').strip().capitalize()}: {(heading or '').strip()}"
        names[content_id].append(name)
    return names


def read_parts(session, version_id: int, max_words: int) -> Dict[int, List[str]]:
    """
    The text of the sections in parts. All of them start with the heading of the section and
    what it changes: "Section 30D(b) is amended by striking" doesn't say what it is about.
    """
    _, sections = read_bill_sections(session, version_id)
    changed = read_changed_names(session, version_id)
    parts = {}
    for section_id, rows in sections.items():
        by_parent, by_id = get_legis_by_parent_and_id(rows)
        lines = [f"{rows[0].section_display or ''} {rows[0].heading or ''}".strip()]
        names = [x for row in rows for x in changed.get(row.legislation_content_id, [])]
        # Without duplicates, in the order of the bill
        names = list(dict.fromkeys(names))[:MAX_NAMES]
        if names:
            lines.append(f"Changes {'; '.join(names)}")
        header = "\n".join(lines)
        content = print_clause(by_id, by_parent, section_id)
        room = max(max_words - len(header.split()), max_words // 2)
        parts[section_id] = [f"{header}\n{x}" for x in split_text(content, room)]
    return parts


def hash_values(*values) -> str:
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def hash_settings(model: EmbeddingModel) -> str:
    return hash_values(model.context, model.document_prefix, PART_WORDS)


def shown_versions():
    """The version of each bill that the site shows"""
    return select(func.max(LegislationVersion.legislation_version_id)).group_by(
        LegislationVersion.legislation_id
    )


def find_outdated(session, model_id: int, model: EmbeddingModel) -> List[int]:
    """Versions that have no vectors yet, or of an older text or model, newest first"""
    state = LegislationEmbeddingState
    return list(
        session.execute(
            select(LegislationVersion.legislation_version_id)
            .outerjoin(
                state,
                and_(
                    state.legislation_version_id
                    == LegislationVersion.legislation_version_id,
                    state.llm_model_id == model_id,
                ),
            )
            .where(
                LegislationVersion.legislation_version_id.in_(shown_versions()),
                or_(
                    state.settings_hash.is_(None),
                    state.settings_hash != hash_settings(model),
                    state.parsed_at.is_distinct_from(LegislationVersion.parsed_at),
                ),
            )
            .order_by(LegislationVersion.legislation_version_id.desc())
        ).scalars()
    )


def content_of(version_ids):
    return select(LegislationContent.legislation_content_id).where(
        LegislationContent.legislation_version_id.in_(version_ids)
    )


def delete_vectors(session, version_ids, *, except_model: Optional[int] = None) -> None:
    vectors = delete(LegislationEmbedding).where(
        LegislationEmbedding.legislation_content_id.in_(content_of(version_ids))
    )
    states = delete(LegislationEmbeddingState).where(
        LegislationEmbeddingState.legislation_version_id.in_(version_ids)
    )
    if except_model is not None:
        vectors = vectors.where(LegislationEmbedding.llm_model_id != except_model)
        states = states.where(LegislationEmbeddingState.llm_model_id != except_model)
    for query in [vectors, states]:
        session.execute(query.execution_options(synchronize_session=False))


def update_version(
    session, version_id: int, model_id: int, model: EmbeddingModel, host: str
) -> int:
    """Embeds the sections of a version that changed, and returns how many"""
    settings = hash_settings(model)
    parsed_at = session.execute(
        select(LegislationVersion.parsed_at).where(
            LegislationVersion.legislation_version_id == version_id
        )
    ).scalar()
    parts = read_parts(session, version_id, min(PART_WORDS, model.max_words))
    hashes = {k: hash_values(settings, x) for k, x in parts.items()}
    table = LegislationEmbedding
    stored = dict(
        session.execute(
            select(table.legislation_content_id, table.text_hash)
            .where(
                table.llm_model_id == model_id,
                table.legislation_content_id.in_(content_of([version_id])),
            )
            .distinct()
        ).all()
    )
    # Ends the transaction while the model works
    session.commit()
    changed = [k for k, x in hashes.items() if stored.get(k) != x]
    # Texts of the same length take the least time together
    todo = sorted(
        ((k, number, x) for k in changed for number, x in enumerate(parts[k])),
        key=lambda x: len(x[2]),
    )
    rows = []
    for start in range(0, len(todo), BATCH_SIZE):
        batch = todo[start : start + BATCH_SIZE]
        vectors = embed_parts(model, [x[2] for x in batch], host, TASK)
        rows += [
            {
                "legislation_content_id": content_id,
                "llm_model_id": model_id,
                "part": number,
                "text_hash": hashes[content_id],
                "vector": vector.tolist(),
            }
            for (content_id, number, _), vector in zip(batch, vectors)
        ]

    unused = [*changed, *(set(stored) - set(hashes))]
    session.execute(
        delete(table)
        .where(
            table.llm_model_id == model_id, table.legislation_content_id.in_(unused)
        )
        .execution_options(synchronize_session=False)
    )
    if rows:
        session.execute(insert(table), rows)
    values = {"settings_hash": settings, "parsed_at": parsed_at}
    session.execute(
        insert(LegislationEmbeddingState)
        .values(legislation_version_id=version_id, llm_model_id=model_id, **values)
        .on_conflict_do_update(
            index_elements=["legislation_version_id", "llm_model_id"], set_=values
        )
    )
    delete_vectors(session, [version_id], except_model=model_id)
    session.commit()
    return len(changed)


def update_vectors(
    session,
    host: Optional[str] = None,
    versions: Optional[List[int]] = None,
    limit: Optional[int] = None,
) -> Dict[str, int]:
    """
    Embeds the bills that are new or changed, newest first. Saves each one, so a run that
    was stopped continues where it was. Bills that aren't done yet only have no related
    sections.
    """
    model_id, model = get_chosen_model(session, TASK)
    host = host or ollama_host()
    hidden = select(LegislationEmbeddingState.legislation_version_id).where(
        LegislationEmbeddingState.legislation_version_id.notin_(shown_versions())
    )
    delete_vectors(session, list(session.execute(hidden).scalars()))
    session.commit()

    if versions is None:
        versions = find_outdated(session, model_id, model)
    counts = {"bills": len(versions), "sections": 0}
    for number, version_id in enumerate(versions[:limit], 1):
        # This can take hours, so notice when it's turned off or changed
        if get_chosen_model(session, TASK) != (model_id, model):
            raise TaskUnavailable("The model was changed, the next run uses the new one")
        counts["sections"] += update_version(session, version_id, model_id, model, host)
        if number % 100 == 0:
            logging.info(f"{number} of {len(versions)} bills")
    return counts


@lru_cache(maxsize=500)
def embed_query(model: EmbeddingModel, host: str, query: str) -> Tuple[float, ...]:
    """People often search several bills for the same"""
    (vector,) = call_model(
        model, [query], host, TASK, query=True, timeout=SEARCH_TIMEOUT
    )
    return tuple(vector.tolist())


def score_sections(
    session, version_id: int, query: str, host: Optional[str] = None
) -> List[Tuple[int, float]]:
    """
    How close each section is to the search, the closest first. A section is as close as its
    closest part. Uses the previous model for bills that the chosen one hasn't done yet.
    """
    task = session.get(LLMTask, TASK)
    if task is None or not task.enabled:
        raise TaskUnavailable(f"{TASK} is turned off")
    row = (
        session.execute(
            select(LLMModel)
            .join(
                LegislationEmbeddingState,
                LegislationEmbeddingState.llm_model_id == LLMModel.llm_model_id,
            )
            .where(LegislationEmbeddingState.legislation_version_id == version_id)
            .order_by((LLMModel.llm_model_id == task.llm_model_id).desc().nullslast())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if row is None:
        raise TaskUnavailable("The bill has no vectors yet")
    model_id, model = row.llm_model_id, to_embedding_model(row)
    host = host or ollama_host()
    session.rollback()
    vector = embed_query(model, host, query)
    distance = LegislationEmbedding.vector.op("<=>")(
        bindparam("query", vector, type_=Vector)
    )
    closest = func.min(distance)
    rows = session.execute(
        select(LegislationEmbedding.legislation_content_id, closest)
        .where(
            LegislationEmbedding.llm_model_id == model_id,
            LegislationEmbedding.legislation_content_id.in_(content_of([version_id])),
        )
        .group_by(LegislationEmbedding.legislation_content_id)
        .order_by(closest, LegislationEmbedding.legislation_content_id)
    )
    return [(content_id, 1 - value) for content_id, value in rows]


def find_related(
    session,
    version_id: int,
    query: str,
    host: Optional[str] = None,
    share: float = MIN_SHARE,
) -> List[int]:
    """Sections that stand out from the rest of the bill, the closest first"""
    scores = score_sections(session, version_id, query, host)
    if len(scores) < MIN_SECTIONS:
        return []
    values = [x for _, x in scores]
    average = mean(values)
    limit = max(MIN_DEVIATIONS * pstdev(values), share * (max(values) - average))
    return [content_id for content_id, x in scores if x - average >= limit]


def search_bill(session, version_id: int, query: str) -> Optional[dict]:
    """None if there is no such version"""
    if session.get(LegislationVersion, version_id) is None:
        return None
    search = parse_search(query)
    result = {"synonyms": search.added, "clauses": [], "code": [], "related": []}
    if not search.pieces:
        return result
    condition = Condition(search)
    result["clauses"] = find_clauses(session, version_id, condition)
    result["code"] = find_code(session, version_id, condition)
    matches = {x["legislation_content_id"] for x in result["clauses"] + result["code"]}
    share = MIN_SHARE_FOUND if matches else MIN_SHARE
    try:
        related = find_related(session, version_id, query, share=share)
    except TaskUnavailable:
        return result
    except Exception as error:
        # The matches are still good. Only the kind of error, messages can hold the search
        logging.error(f"Could not find related sections: {type(error).__name__}")
        session.rollback()
        return result

    _, sections = read_bill_sections(session, version_id)
    result["related"] = [
        section_id
        for section_id in related
        if section_id in sections
        and not any(x.legislation_content_id in matches for x in sections[section_id])
    ][:MAX_RELATED]
    return result


def search(version_id: int, query: str) -> Optional[dict]:
    with OrmSession(engine) as session:
        return search_bill(session, version_id, query)
