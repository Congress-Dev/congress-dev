"""
Finds out where the sections of a bill come from: which section of an earlier version they
were, and how much of their text was in any earlier version at all.

Text is compared by runs of RUN_LENGTH words. Shorter runs are so common in bills that a
new section would look familiar in a long one. A word counts as the same if it is in any
run that both have, so a change only affects itself, unless it is close to another
change or to the end of the text.
"""

import logging
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set, Tuple

from sqlalchemy import select

from congress_db.models import (
    LegislationContent,
    LegislationSectionMatch,
    LegislationVersion,
    LegislationVersionEnum,
)
from congress_db.session import Session

# Increase this when the same bill would get other matches
MATCHER_VERSION = 1

RUN_LENGTH = 8
# Sections with less of the same text than this are only the same section if their id or
# heading says so
MIN_SIMILARITY = 0.5
# Runs in more sections than this are boilerplate, and don't help to find a section
MAX_SECTIONS = 50
# How many of the sections with the most runs in common are compared
MAX_CANDIDATES = 10

WORD = re.compile(r"[a-z0-9]+(?:[.,'][a-z0-9]+)*")
# Appropriations bills have paragraphs under headings instead of sections
SECTION_TYPES = {
    "section",
    "appropriations-major",
    "appropriations-intermediate",
    "appropriations-small",
}

# For versions of the same day. Versions that aren't here are between these
INTRODUCED = {"IH", "IS"}
STAGES = [
    {"RH", "RS"},
    {"CPH", "CPS", "EH", "ES"},
    {"RFH", "RFS", "RDS", "RHS"},
    {"PCH", "PCS"},
    {"EAS", "EAH"},
]
OTHER_STAGE = 2


@dataclass
class Section:
    content_id: int
    version_id: int
    ident: Optional[str] = None
    heading: str = ""
    words: List[str] = field(default_factory=list)

    def runs(self) -> List[int]:
        """Hashes of the runs of words, by the position where they start"""
        # The whole text if it is too short, so that it has to be the same
        count = max(len(self.words) - RUN_LENGTH + 1, 1)
        return [hash(tuple(self.words[i : i + RUN_LENGTH])) for i in range(count)]


@dataclass
class Match:
    section: Section
    first: Section
    previous: Optional[Section] = None
    method: Optional[str] = None
    similarity: Optional[float] = None
    carried_over: Optional[float] = None


def split_words(text: str) -> List[str]:
    return WORD.findall(text.lower())


def version_order(version: LegislationVersion) -> tuple:
    """
    Sorts the versions of a bill. Enrolled bills often have no date, and other versions
    sometimes.
    """
    kind = version.legislation_version.value
    if kind in INTRODUCED:
        place = 0
    elif kind == LegislationVersionEnum.ENR.value:
        place = 2
    else:
        place = 1
    stage = next((i for i, kinds in enumerate(STAGES) if kind in kinds), OTHER_STAGE)
    day = version.effective_date
    return (
        place,
        day.toordinal() if day else float("inf"),
        stage,
        version.legislation_version_id,
    )


def read_sections(rows: Iterable[LegislationContent]) -> List[Section]:
    """
    The sections of one version in the order of the bill, with the text below them.
    Sections in quotes are the text of other laws, so they belong to the section that they
    are quoted in.
    """
    # Parents are stored before their children
    section_of: Dict[int, Optional[Section]] = {}
    quoted: Set[int] = set()
    sections = []
    for row in sorted(rows, key=lambda x: x.legislation_content_id):
        content_id = row.legislation_content_id
        section = section_of.get(row.parent_id)
        if row.content_type == "quoted-block" or row.parent_id in quoted:
            quoted.add(content_id)
        if row.content_type in SECTION_TYPES and content_id not in quoted:
            section = Section(
                content_id,
                row.legislation_version_id,
                row.lc_ident,
                " ".join(split_words(row.heading or "")),
            )
            sections.append(section)
        elif section is not None and row.heading:
            section.words += split_words(row.heading)
        section_of[content_id] = section
        if section is not None:
            section.words += split_words(row.content_str or "")
    # Headings that only have other headings below them
    return [x for x in sections if x.words]


def covered(runs: List[int], other, word_count: int) -> int:
    """How many words are in a run that the other text has too"""
    count, end = 0, 0
    for start, run in enumerate(runs):
        if run in other:
            stop = min(start + RUN_LENGTH, word_count)
            count += stop - max(start, end)
            end = stop
    return count


def unique_by(sections: Iterable[Section], name: str) -> Dict[str, Section]:
    """Sections by a property, without those that share it or don't have it"""
    found = defaultdict(list)
    for section in sections:
        if getattr(section, name):
            found[getattr(section, name)].append(section)
    return {key: x[0] for key, x in found.items() if len(x) == 1}


def match_sections(versions: List[List[Section]]) -> List[Match]:
    """Matches the sections of the versions of a bill, which have to be in order"""
    matches: Dict[int, Match] = {}
    # Of all versions before the current one
    sections_with: Dict[int, List[int]] = defaultdict(list)
    runs_of: Dict[int, Set[int]] = {}
    sections_by_id: Dict[int, Section] = {}
    order: Dict[int, int] = {}
    earlier: List[List[Section]] = []

    for index, sections in enumerate(versions):
        runs = {x.content_id: x.runs() for x in sections}
        lookups = [
            (method, unique_by(sections, method), [unique_by(x, method) for x in earlier])
            for method in ["ident", "heading"]
        ]
        for section in sections:
            match = Match(section, section)
            matches[section.content_id] = match
            if not earlier:
                continue
            own_runs = runs[section.content_id]
            size = len(section.words)
            match.carried_over = covered(own_runs, sections_with, size) / size

            candidates = Counter()
            for run in set(own_runs):
                places = sections_with.get(run, ())
                if len(places) <= MAX_SECTIONS * len(earlier):
                    candidates.update(places)

            def compare(other: Section) -> Tuple[float, float]:
                mine = covered(own_runs, runs_of[other.content_id], size)
                theirs = covered(other.runs(), set(own_runs), len(other.words))
                return (mine + theirs) / (size + len(other.words)), mine / size

            best = None
            # The newest first if they have as much in common
            likely = sorted(
                candidates, key=lambda x: (candidates[x], order[x]), reverse=True
            )
            for content_id in likely[:MAX_CANDIDATES]:
                other = sections_by_id[content_id]
                similarity, share = compare(other)
                # A part of a section that was split up is still that section
                if max(similarity, share) < MIN_SIMILARITY:
                    continue
                key = (similarity, order[content_id])
                if best is None or key > best[0]:
                    best = (key, other)
                if similarity == 1:
                    break
            if best:
                match.previous, match.method = best[1], "text"
                match.similarity = best[0][0]
            else:
                for method, own, others in lookups:
                    name = getattr(section, method)
                    if own.get(name) is not section:
                        continue
                    found = next((x[name] for x in reversed(others) if name in x), None)
                    if found:
                        match.previous, match.method = found, method
                        match.similarity = compare(found)[0]
                        break
            if match.previous:
                match.first = matches[match.previous.content_id].first

        for section in sections:
            content_id = section.content_id
            runs_of[content_id] = set(runs[content_id])
            sections_by_id[content_id] = section
            order[content_id] = index
            for run in runs_of[content_id]:
                sections_with[run].append(content_id)
        earlier.append(sections)
    return list(matches.values())


def match_bill(legislation_id: int, session) -> int:
    """Replaces the matches of a bill, and returns how many sections it has"""
    versions = (
        session.query(LegislationVersion)
        .filter(
            LegislationVersion.legislation_id == legislation_id,
            LegislationVersion.completed_at.isnot(None),
        )
        .all()
    )
    versions.sort(key=version_order)
    contents = []
    for version in versions:
        rows = session.execute(
            select(
                LegislationContent.legislation_content_id,
                LegislationContent.parent_id,
                LegislationContent.legislation_version_id,
                LegislationContent.lc_ident,
                LegislationContent.content_type,
                LegislationContent.heading,
                LegislationContent.content_str,
            ).where(
                LegislationContent.legislation_version_id
                == version.legislation_version_id
            )
        ).all()
        contents.append(read_sections(rows))
    matches = match_sections(contents)

    session.query(LegislationSectionMatch).filter(
        LegislationSectionMatch.legislation_version_id.in_(
            [x.legislation_version_id for x in versions]
        )
    ).delete(synchronize_session=False)
    session.bulk_insert_mappings(
        LegislationSectionMatch,
        [
            {
                "legislation_content_id": x.section.content_id,
                "legislation_version_id": x.section.version_id,
                "previous_content_id": x.previous and x.previous.content_id,
                "method": x.method,
                "similarity": x.similarity,
                "first_content_id": x.first.content_id,
                "first_version_id": x.first.version_id,
                "carried_over": x.carried_over,
                "word_count": len(x.section.words),
            }
            for x in matches
        ],
    )
    for version in versions:
        version.matcher_version = MATCHER_VERSION
    return len(matches)


def match_one(legislation_id: int) -> bool:
    """For use in other processes, which can only be given functions of a module"""
    session = Session()
    try:
        match_bill(legislation_id, session)
        session.commit()
        return True
    except Exception:
        # Its versions stay outdated, so the next run tries it again
        logging.exception(f"Could not match the sections of bill {legislation_id}")
        session.rollback()
        return False
    finally:
        session.close()
