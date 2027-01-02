"""Matching the sections of a bill between its versions"""

from datetime import date, datetime
from itertools import count

import pytest

from congress_db.models import (
    LegislationContent,
    LegislationSectionMatch,
    LegislationVersion,
    LegislationVersionEnum,
)
from congress_parser.importers.sections import find_bills
from congress_parser.sections import (
    Section,
    match_bill,
    match_sections,
    read_sections,
    version_order,
)

GRANTS = (
    "The Secretary of Agriculture may make grants to States for the repair of rural "
    "bridges that were damaged by flooding during the five years before the application"
)
REPORT = (
    "Not later than 180 days after the date of enactment the Comptroller General shall "
    "submit to Congress a report on the condition of each bridge repaired with a grant"
)
RIDER = (
    "None of the funds made available to the Fish and Wildlife Service may be used to "
    "implement any rule that lists the sage grouse as an endangered species"
)
OTHER = (
    "Each vessel that operates in the coastwise trade shall display its certificate of "
    "documentation where the master and every passenger aboard are able to read it"
)


@pytest.fixture
def build():
    ids = count(1)

    def make(*texts):
        version_id = next(ids)
        return [
            Section(next(ids), version_id, words=x.lower().split(), **options)
            for x, options in [(x, {}) if isinstance(x, str) else x for x in texts]
        ]

    return make


def match(*versions):
    found = {x.section.content_id: x for x in match_sections(list(versions))}
    return [[found[y.content_id] for y in x] for x in versions]


def test_new_section_in_the_last_version(build):
    house, senate, enrolled = (
        build(GRANTS),
        build(GRANTS, REPORT),
        build(REPORT, RIDER, GRANTS),
    )
    [_, _, [report, rider, grants]] = match(house, senate, enrolled)
    assert grants.first is house[0]
    assert grants.previous is senate[0]
    assert report.first is senate[1]
    assert (rider.first, rider.previous, rider.carried_over) == (enrolled[1], None, 0)
    assert report.carried_over == grants.similarity == 1


def test_first_version(build):
    [[only]] = match(build(GRANTS))
    assert only.first is only.section
    assert only.carried_over is None


def test_small_change_keeps_the_section(build):
    old, new = build(GRANTS), build(GRANTS.replace("rural", "urban"))
    [_, [found]] = match(old, new)
    assert (found.previous, found.method) == (old[0], "text")
    assert 0.9 < found.similarity < 1
    # Only the word itself is new
    assert found.carried_over == pytest.approx(1 - 1 / len(GRANTS.split()))


def test_text_added_to_a_section(build):
    old = build(GRANTS)
    [_, [found]] = match(old, build(f"{GRANTS} {RIDER}"))
    assert found.previous is old[0]
    assert 0.4 < found.carried_over < 0.6


def test_split_and_merged_sections(build):
    merged, split = build(f"{GRANTS} {REPORT}"), build(GRANTS, REPORT)
    [_, parts] = match(merged, split)
    assert [x.previous for x in parts] == merged * 2
    [_, [whole]] = match(split, merged)
    assert whole.previous in split
    assert whole.carried_over > 0.99


def test_section_that_came_back(build):
    """The Senate took it out, and the House put it back"""
    house = build(GRANTS, REPORT)
    [_, _, [_, found]] = match(house, build(GRANTS), build(GRANTS, REPORT))
    assert found.previous is found.first is house[1]


@pytest.mark.parametrize("options", [{"ident": "H1"}, {"heading": "bridges"}])
def test_rewritten_section(build, options):
    old = build((GRANTS, options))
    [_, [found]] = match(old, build((OTHER, options)))
    assert found.previous is old[0]
    assert found.method in options
    assert found.carried_over == found.similarity == 0


def test_headings_that_are_used_twice_say_nothing(build):
    heading = {"heading": "definitions"}
    old = build((GRANTS, heading), (REPORT, heading))
    [_, [found]] = match(old, build((RIDER, heading)))
    assert found.previous is None


def row(content_id, parent_id, kind, text=None, heading=None):
    return LegislationContent(
        legislation_content_id=content_id,
        parent_id=parent_id,
        legislation_version_id=1,
        content_type=kind,
        content_str=text,
        heading=heading,
    )


def test_read_sections():
    sections = read_sections(
        [
            row(1, None, "legis-body"),
            row(2, 1, "title", heading="Bridges"),
            row(3, 2, "section", "Section 5 is amended by adding:", "New section"),
            row(4, 3, "quoted-block"),
            row(5, 4, "section", "The quoted text.", "Quoted heading"),
            row(6, 3, "paragraph", "Effective in 2026."),
            row(7, 2, "appropriations-major", None, "Department of Examples"),
            row(8, 7, "appropriations-small", "For expenses, $1,000,000.", "Salaries"),
        ]
    )
    assert [(x.content_id, x.heading, " ".join(x.words)) for x in sections] == [
        (
            3,
            "new section",
            "section 5 is amended by adding quoted heading the quoted text effective "
            "in 2026",
        ),
        (8, "salaries", "for expenses 1,000,000"),
    ]


def test_version_order():
    versions = [
        LegislationVersion(
            legislation_version=LegislationVersionEnum(kind),
            effective_date=day,
            legislation_version_id=index,
        )
        for index, (kind, day) in enumerate(
            [
                ("ENR", None),
                ("RDS", date(2025, 2, 1)),
                ("EAH", date(2025, 6, 1)),
                ("EH", date(2025, 2, 1)),
                ("EAS", date(2025, 5, 1)),
                ("IH", None),
            ]
        )
    ]
    assert [x.legislation_version.value for x in sorted(versions, key=version_order)] == [
        "IH",
        "EH",
        "RDS",
        "EAS",
        "EAH",
        "ENR",
    ]


def add_version(session, legislation_id, kind, *texts, completed_at=datetime.now()):
    version = LegislationVersion(
        legislation_id=legislation_id,
        legislation_version=LegislationVersionEnum(kind),
        completed_at=completed_at,
    )
    session.add(version)
    session.flush()
    session.add_all(
        LegislationContent(
            legislation_version_id=version.legislation_version_id,
            content_type="section",
            content_str=x,
        )
        for x in texts
    )
    session.commit()
    return version


def test_match_bill(session):
    from congress_db.models import Legislation

    bills = [Legislation(number=x) for x in [1, 2]]
    session.add_all(bills)
    session.flush()
    bill, other = [x.legislation_id for x in bills]
    add_version(session, other, "IH", GRANTS)
    house = add_version(session, bill, "IH", GRANTS)
    # Not imported completely yet
    add_version(session, bill, "EH", GRANTS, completed_at=None)
    assert find_bills(session) == []

    enrolled = add_version(session, bill, "ENR", GRANTS, RIDER)
    assert find_bills(session) == [bill]
    for _ in range(2):
        assert match_bill(bill, session) == 3
        session.commit()
    assert find_bills(session) == []
    rows = (
        session.query(LegislationSectionMatch)
        .filter_by(legislation_version_id=enrolled.legislation_version_id)
        .order_by(LegislationSectionMatch.legislation_content_id)
    )
    assert [(x.first_version_id, x.carried_over, x.method) for x in rows] == [
        (house.legislation_version_id, 1, "text"),
        (enrolled.legislation_version_id, 0, None),
    ]

    add_version(session, bill, "RH", GRANTS)
    assert find_bills(session) == [bill]
