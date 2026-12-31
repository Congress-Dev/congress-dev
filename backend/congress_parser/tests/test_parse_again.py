"""Tests for parsing bills more than once, and against which release"""

import argparse
import datetime

import pytest

from congress_db.models import (
    LegislationActionParse,
    LegislationChamber,
    LegislationType,
    LegislationVersion,
    USCContent,
    USCContentDiff,
    USCRelease,
    USCSection,
    Version,
)
from congress_db.releases import find_bill_date, get_release_for
from congress_parser.actions import parser as action_parser
from congress_parser.importers.actions import (
    count_failures,
    find_versions,
    parse_bill_name,
)
from congress_parser.tests.test_apply_actions import (  # noqa: F401
    AMENDED,
    clause,
    code,
    new,
    quoted,
)

NOW = datetime.datetime(2027, 1, 3)


def add_release(session, name, date, version_id=None, completed_at=NOW):
    if version_id is None:
        version = Version()
        session.add(version)
        session.flush()
        version_id = version.version_id
    session.add(
        USCRelease(
            release_point=name,
            congress=119,
            law_number=int(name.split("-")[1]),
            effective_date=date,
            completed_at=completed_at,
            version_id=version_id,
        )
    )
    session.commit()
    return version_id


def test_get_release_for(session):
    add_release(session, "119-1", datetime.date(2025, 4, 1))
    add_release(session, "119-9", datetime.date(2025, 9, 1))
    add_release(session, "119-20", datetime.date(2026, 6, 1))
    add_release(session, "119-15", datetime.date(2026, 1, 1), completed_at=None)

    def find(*date):
        return get_release_for(session, datetime.date(*date)).release_point

    assert find(2025, 1, 3) == "119-1"
    assert find(2025, 9, 1) == "119-9"
    assert find(2026, 2, 1) == "119-9"
    assert find(2027, 1, 3) == "119-20"
    assert get_release_for(session, None).release_point == "119-20"


@pytest.fixture
def bill(session, code):  # noqa: F811
    code.apply(
        clause(AMENDED, clause("by striking subsection (z);")),
        clause(
            "The X Act is amended by inserting after section 5 (42 U.S.C. 10) the following:",
            quoted(new("Sec. 10A.", "Whole text.", new("(a)", "Sub."), type="section")),
        ),
    )
    return session.query(LegislationVersion).one()


def count_rows(session, bill):
    session.expire_all()
    return [
        session.query(model).filter_by(version_id=bill.version_id).count()
        for model in [USCContentDiff, USCContent, USCSection]
    ] + [session.query(LegislationActionParse).count()]


def test_parse_again(session, bill):
    before = count_rows(session, bill)
    assert all(before)
    assert action_parser.parse_bill_for_actions(bill)
    assert count_rows(session, bill) == before
    assert bill.parser_version == action_parser.PARSER_VERSION
    assert bill.parsed_at is not None


def test_failures_are_stored(session, bill):
    [failures] = [
        x.failures for x in session.query(LegislationActionParse) if x.failures
    ]
    assert failures == [
        {"reason": "PARENT_CONTENT_NOT_FOUND", "detail": "/us/usc/t42/s10/z"}
    ]
    assert count_failures(session) == {"PARENT_CONTENT_NOT_FOUND": 1}


def test_crash_keeps_the_earlier_result(session, bill, monkeypatch):
    before = count_rows(session, bill)

    def crash(*args, **kwargs):
        raise RuntimeError("broken")

    monkeypatch.setattr(action_parser, "parse_edits", crash)
    assert not action_parser.parse_bill_for_actions(bill)
    assert count_rows(session, bill) == before
    assert bill.parse_error == "RuntimeError: broken"
    # It is not tried again until there is a new parser
    assert find_versions(session, outdated=True) == []


def test_update_release(session, code, bill):  # noqa: F811
    session.commit()
    old = add_release(
        session, "119-1", datetime.date(2025, 1, 1), code.old_release.version_id
    )
    add_release(session, "119-9", datetime.date(2026, 1, 1), code.release.version_id)
    bill.effective_date = datetime.date(2025, 5, 1)
    session.commit()
    assert action_parser.parse_bill_for_actions(bill, update_release=True)
    assert session.get(Version, bill.version_id).base_id == old
    # Section 10 isn't in that release
    assert count_rows(session, bill)[:3] == [0, 0, 0]


def test_bill_without_a_date(session, bill):
    bill.effective_date = None
    bill.created_at = datetime.datetime(2026, 12, 1)
    session.commit()
    assert find_bill_date(session, bill) == datetime.date(2026, 12, 1)
    for day in [5, 9]:
        session.add(
            LegislationVersion(
                legislation_id=bill.legislation_id,
                effective_date=datetime.date(2026, 1, day),
            )
        )
    session.commit()
    assert find_bill_date(session, bill) == datetime.date(2026, 1, 9)
    bill.effective_date = datetime.date(2026, 1, 2)
    assert find_bill_date(session, bill) == datetime.date(2026, 1, 2)


def test_releases_are_never_cleared(session, code, bill):  # noqa: F811
    bill.version_id = code.release.version_id
    session.commit()
    before = session.query(USCContent).count()
    assert not action_parser.parse_bill_for_actions(bill)
    assert session.query(USCContent).count() == before


def test_find_versions(session, bill):
    ids = [bill.legislation_version_id]
    assert find_versions(session) == find_versions(session, outdated=True) == []
    # Parsed before there were versions of the parser
    bill.parser_version = None
    session.commit()
    assert find_versions(session) == []
    assert find_versions(session, outdated=True) == ids
    session.query(LegislationActionParse).delete()
    assert find_versions(session) == ids


def test_parse_bill_name():
    house, senate = LegislationChamber.House, LegislationChamber.Senate
    assert parse_bill_name("119-hr-1") == (119, house, LegislationType.Bill, 1)
    assert parse_bill_name("120-SJRes-5") == (120, senate, LegislationType.JRes, 5)
    with pytest.raises(argparse.ArgumentTypeError):
        parse_bill_name("hr-1")
