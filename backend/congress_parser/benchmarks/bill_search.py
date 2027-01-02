"""
Checks that searches within a bill find the sections that people mean, on H.R. 1 of the
119th Congress. Run it after changing synonyms.py, the text that is embedded or the model.

    python3 -m congress_parser.benchmarks.bill_search

The bill has to be in the database, with its changes (importers.actions) and its vectors
(importers.bill_embeddings). Exits with 1 if a search of SEARCHES misses a section.
"""

import re
import sys
from typing import Dict, List, Set

from sqlalchemy import select

from congress_db.models import (
    Congress,
    Legislation,
    LegislationChamber,
    LegislationType,
    LegislationVersion,
    LegislationVersionEnum,
)
from congress_db.session import Session
from congress_parser.bill_search import (
    MAX_RELATED,
    Condition,
    find_clauses,
    find_code,
    find_related,
    read_bill_sections,
    score_sections,
)
from congress_parser.prompt_runners.llm import TaskUnavailable
from congress_parser.synonyms import parse_search

# The words of the search or their synonyms have to find all of these. Searches that
# someone reports as missing something belong here
SEARCHES: Dict[str, str] = {
    "taxes": "70101 70104 70201 70305 70604 71115",
    "food stamps": "10101 10102 10103 10105 10106 10108",
    "SNAP": "10101 10102 10103 10105 10106 10108",
    "Obamacare": "71301 71302 71303 71304 71305",
    "abortion": "71113",
    "guns": "70436",
    "electric cars": "60001 70501 70502 70503 70504",
    "death tax": "70106",
    "SALT cap": "70120",
    "tips": "70201",
    "student debt": "70119 70412 81001 82001 82004",
    "daycare": "70401 70404 70405",
    "undocumented immigrants": "10108 71109 100002 100017",
    "ICE": "100052",
    "border wall": "90001",
    "debt ceiling": "72001",
    "AI": "50404",
    "drilling": "50101 50102 50104 50105",
    "climate change": "60002 60010 60012 60013",
    "university": "70415 83002 84001",
    "nursing homes": "71111",
    "HSA": "71306 71307 71308",
    "unemployment": "73001",
    "farmers": "10501 70437",
}

# Not in the synonyms on purpose, to see what the model adds. One of these should be found
CONCEPTS: Dict[str, str] = {
    "gambling losses": "70114",
    "rooftop solar panels": "70506",
    "trips to the moon": "40005 20306",
    "savings accounts for babies": "70204",
    "business lunches": "70305",
    "rich universities": "70415",
    "sending money to family abroad": "70604",
    "rural hospitals": "71401",
    "cancer from uranium mining": "100203",
    "gas mileage rules for cars": "40006",
    "detention centers": "90003",
    "heating bills": "10103",
    "cheap packages from China": "70531",
    "dead people getting benefits": "71104 71105",
    "jobs program for poor people on health insurance": "71119",
    "missile defense": "20003",
    "orphan disease medicine": "71203",
    "logging": "50301",
    "statues of famous Americans": "86001",
    "adopting a child": "70402 70403",
}


def find_version(session) -> int:
    version_id = session.execute(
        select(LegislationVersion.legislation_version_id)
        .join(
            Legislation, Legislation.legislation_id == LegislationVersion.legislation_id
        )
        .join(Congress, Congress.congress_id == Legislation.congress_id)
        .where(
            Congress.session_number == 119,
            Legislation.chamber == LegislationChamber.House,
            Legislation.legislation_type == LegislationType.Bill,
            Legislation.number == 1,
            LegislationVersion.legislation_version == LegislationVersionEnum.ENR,
        )
    ).scalar()
    if version_id is None:
        sys.exit("The enrolled version of 119-hr-1 is not in the database")
    return version_id


def main() -> None:
    session = Session()
    version_id = find_version(session)
    rows, sections = read_bill_sections(session, version_id)
    by_id = {x.legislation_content_id: x for x in rows}
    section_of = {x.legislation_content_id: k for k, v in sections.items() for x in v}

    def number(section_id: int) -> str:
        found = re.search(r"\d+", by_id[section_id].section_display or "")
        return found[0] if found else ""

    def match(query: str) -> Set[str]:
        condition = Condition(parse_search(query))
        found = [
            *find_clauses(session, version_id, condition),
            *find_code(session, version_id, condition),
        ]
        ids = {section_of.get(x["legislation_content_id"]) for x in found}
        return {number(x) for x in ids if x is not None}

    missed = 0
    print("Words and synonyms: sections found, and which are missing")
    for query, expected in SEARCHES.items():
        found = match(query)
        missing = [x for x in expected.split() if x not in found]
        missed += bool(missing)
        print(f"  {query:28} {len(found):4}  {' '.join(missing)}")

    try:
        score_sections(session, version_id, "test")
    except TaskUnavailable as reason:
        print(f"Related sections were not checked: {reason}")
    else:
        print("\nRelated: place of the first right one, how many are shown, and those")
        places: List[int] = []
        shown_right = 0
        for query, expected in CONCEPTS.items():
            order = [number(x) for x, _ in score_sections(session, version_id, query)]
            place = min(order.index(x) for x in expected.split() if x in order) + 1
            related = find_related(session, version_id, query)[:MAX_RELATED]
            shown = [number(x) for x in related]
            direct = bool(match(query) & set(expected.split()))
            places.append(place)
            shown_right += direct or bool(set(shown) & set(expected.split()))
            print(
                f"  {query:50} {place:4} {len(shown):2}  {' '.join(shown)}"
                f"{'  (words match)' if direct else ''}"
            )
        top = sum(x <= MAX_RELATED for x in places)
        print(
            f"First: {sum(x == 1 for x in places)}, in the first {MAX_RELATED}: {top}, "
            f"found by the page: {shown_right} of {len(CONCEPTS)}"
        )
    sys.exit(1 if missed else 0)


if __name__ == "__main__":
    main()
