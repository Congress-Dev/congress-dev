"""Bill status import, against an in-memory SQLite database with the tables it uses"""

import zipfile
from datetime import date, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from congress_db.models import (
    Base,
    Congress,
    Legislation,
    LegislationAction,
    LegislationChamber,
    LegislationCommittee,
    LegislationCommitteeAssociation,
    LegislationCRSSummary,
    LegislationRelatedBill,
    LegislationTitle,
    LegislationType,
    LegislativePolicyArea,
    LegislativePolicyAreaAssociation,
    LegislativeSubject,
    LegislativeSubjectAssociation,
)
from congress_parser.importers.statuses import types_with_bills
from congress_parser.status_parser import (
    link_related_bills,
    parse_archive,
    parse_status,
)
from congress_parser.tests.test_amendments_import import compile_as_json  # noqa: F401

FIXTURES = Path(__file__).parent / "fixtures"
DOCUMENT = (FIXTURES / "bill_status_full.xml").read_bytes()
HOUSE, SENATE = LegislationChamber.House, LegislationChamber.Senate


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    models = [
        Congress,
        Legislation,
        LegislationAction,
        LegislationCommittee,
        LegislationCommitteeAssociation,
        LegislationCRSSummary,
        LegislationRelatedBill,
        LegislationTitle,
        LegislativePolicyArea,
        LegislativePolicyAreaAssociation,
        LegislativeSubject,
        LegislativeSubjectAssociation,
    ]
    Base.metadata.create_all(engine, tables=[x.__table__ for x in models])
    session = sessionmaker(bind=engine)()
    session.add(Congress(congress_id=1, session_number=119))
    session.commit()
    yield session
    session.close()


def add_bill(session, chamber, number, kind=LegislationType.Bill):
    bill = Legislation(
        chamber=chamber, number=number, legislation_type=kind, congress_id=1
    )
    session.add(bill)
    session.commit()
    return bill


def test_saves_everything(session):
    bill = add_bill(session, SENATE, 5)
    assert parse_status(DOCUMENT, session)
    session.commit()

    # Not the action of the amendment
    [action] = session.query(LegislationAction)
    assert (action.text, action.source_code) == ("Introduced in Senate", "9")
    assert [x.name for x in session.query(LegislativePolicyArea)] == ["Immigration"]
    assert {x.subject for x in session.query(LegislativeSubject)} == {
        "Detention of persons",
        "Border security",
    }
    assert [
        (x.title_type, x.chamber, x.version_code)
        for x in session.query(LegislationTitle)
    ] == [
        ("Display Title", None, None),
        ("Short Title(s) as Passed Senate", "Senate", "ES"),
    ]
    [summary] = session.query(LegislationCRSSummary)
    assert summary.action_date == date(2025, 1, 6)
    assert summary.text.endswith("<p>This bill does a thing.</p>")
    assert bill.status_updated_at == datetime(2025, 3, 1, 12)


def test_committees(session):
    add_bill(session, SENATE, 5)
    known = LegislationCommittee(
        name="Senate Committee on the Judiciary",
        chamber=SENATE,
        thomas_id="SSJU",
        congress_id=1,
    )
    session.add(known)
    parse_status(DOCUMENT, session)

    committee, subcommittee = session.query(LegislationCommittee).order_by(
        LegislationCommittee.legislation_committee_id
    )
    assert committee is known
    assert committee.name == "Senate Committee on the Judiciary"
    assert (committee.system_code, committee.committee_type) == ("ssju00", "Standing")
    assert subcommittee.parent_id == committee.legislation_committee_id
    links = {
        x.legislation_committee_id: (x.referred_date, x.discharge_date)
        for x in session.query(LegislationCommitteeAssociation)
    }
    assert links == {
        committee.legislation_committee_id: (datetime(2025, 1, 6, 22, 5), None),
        subcommittee.legislation_committee_id: (
            datetime(2025, 1, 8, 14),
            datetime(2025, 2, 1, 14),
        ),
    }


def test_older_format(session):
    add_bill(session, HOUSE, 1)
    assert parse_status((FIXTURES / "bill_status.xml").read_bytes(), session)
    assert session.query(LegislationAction).count() == 3
    assert session.query(LegislationCommitteeAssociation).count() == 2
    assert session.query(LegislativeSubject).count() == 3


def test_importing_again(session):
    add_bill(session, SENATE, 5)

    def count():
        return [
            session.query(x).count()
            for x in [
                LegislationAction,
                LegislationCommittee,
                LegislationCommitteeAssociation,
                LegislationRelatedBill,
                LegislationTitle,
                LegislativePolicyAreaAssociation,
                LegislativeSubjectAssociation,
            ]
        ]

    assert parse_status(DOCUMENT, session)
    before = count()
    assert not parse_status(DOCUMENT, session)
    assert parse_status(DOCUMENT, session, replace=True)
    assert count() == before == [1, 2, 2, 2, 2, 1, 2]
    newer = DOCUMENT.replace(b"2025-03-01T12", b"2025-03-02T12")
    assert parse_status(newer, session)
    assert count() == before


@pytest.mark.parametrize(
    "chamber,kind",
    [(SENATE, LegislationType.JRes), (HOUSE, LegislationType.Bill)],
)
def test_other_bills_with_the_same_number(session, chamber, kind):
    add_bill(session, chamber, 5, kind)
    assert not parse_status(DOCUMENT, session)
    assert session.query(LegislationAction).count() == 0


def test_links_related_bills_once_they_exist(session):
    add_bill(session, SENATE, 5)
    parse_status(DOCUMENT, session)
    assert link_related_bills(session) == 0
    add_bill(session, HOUSE, 29, LegislationType.JRes)
    related = add_bill(session, HOUSE, 29)
    assert link_related_bills(session) == 1
    session.commit()
    rows = session.query(LegislationRelatedBill).order_by(
        LegislationRelatedBill.congress.desc()
    )
    assert [(x.bill_type, x.bill_number, x.related_legislation_id) for x in rows] == [
        ("HR", 29, related.legislation_id),
        ("HR", 7511, None),
    ]
    assert rows[0].relationships == [
        {"type": "Identical bill", "identified_by": "CRS"},
        {"type": "Related bill", "identified_by": "House"},
    ]


def test_broken_file_does_not_stop_the_others(session, tmp_path):
    add_bill(session, SENATE, 5)
    path = tmp_path / "statuses.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("1.xml", b"<billStatus><bill>")
        archive.writestr("2.xml", DOCUMENT)
    counts = parse_archive(str(path), session)
    assert counts == {"files": 2, "saved": 1, "failed": 1}


def test_types_with_bills(session):
    add_bill(session, SENATE, 5)
    add_bill(session, HOUSE, 5, LegislationType.JRes)
    assert types_with_bills(119, session) == ["S", "HJRES"]
    assert types_with_bills(118, session) == []
