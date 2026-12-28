"""
Amendment import, on a cut down copy of govinfo's bill status format. The saving is
tested against an in-memory SQLite database with only the tables it uses.
"""

from datetime import date, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from congress_db.models import (
    AmendmentStatus,
    Base,
    Congress,
    CRECGranule,
    CRECIssue,
    CRECSection,
    CRECSpeech,
    Legislation,
    LegislationAmendment,
    LegislationAmendmentAction,
    LegislationAmendmentSponsorship,
    LegislationChamber,
    LegislationType,
    LegislationVote,
    Legislator,
)
from congress_parser.importers.amendments import (
    action_outcome,
    link_bills,
    link_text,
    link_votes,
    parse_bill_status,
    save_amendments,
)

DOCUMENT = (
    Path(__file__).parent / "fixtures" / "bill_status_amendments.xml"
).read_bytes()


@compiles(ARRAY, "sqlite")
@compiles(JSONB, "sqlite")
def compile_as_json(element, compiler, **kw):
    return "JSON"


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    models = [
        Congress,
        CRECGranule,
        CRECIssue,
        CRECSpeech,
        Legislation,
        LegislationAmendment,
        LegislationAmendmentAction,
        LegislationAmendmentSponsorship,
        LegislationVote,
        Legislator,
    ]
    Base.metadata.create_all(engine, tables=[x.__table__ for x in models])
    session = sessionmaker(bind=engine)()
    session.add(Congress(congress_id=1, session_number=119))
    session.add_all(Legislator(bioguide_id=x) for x in ["E000295", "G000386"])
    session.commit()
    yield session
    session.close()


def get(session, number, chamber=LegislationChamber.Senate):
    return (
        session.query(LegislationAmendment)
        .filter_by(number=number, chamber=chamber)
        .one()
    )


def test_parses_an_amendment_with_a_vote():
    amendment = parse_bill_status(DOCUMENT)[1]
    assert amendment["fields"] == {
        "chamber": LegislationChamber.Senate,
        "number": 8,
        "bill_type": "S",
        "bill_number": 5,
        "purpose": "To include crimes resulting in death.",
        "description": None,
        "status": AmendmentStatus.agreed,
        "submitted_date": date(2025, 1, 13),
        "proposed_date": date(2025, 1, 13),
        "latest_action_date": date(2025, 1, 20),
        "latest_action_text": "Amendment SA 8, as amended, agreed to in Senate by "
        "Yea-Nay Vote. 75 - 24. Record Vote Number: 6.",
        "source_updated_at": datetime(2026, 3, 12, 15, 2, 7),
    }
    assert amendment["parent"] is None
    oldest, newest = amendment["actions"]
    assert oldest["text"] == "Considered by Senate. (consideration: CR S197)"
    assert (oldest["roll_number"], oldest["yeas"], oldest["nays"]) == (None,) * 3
    assert (newest["roll_number"], newest["yeas"], newest["nays"]) == (6, 75, 24)


def test_parses_sponsors():
    sponsor, cosponsor, unknown = parse_bill_status(DOCUMENT)[1]["sponsors"]
    assert sponsor["legislator_bioguide_id"] == "E000295"
    assert not sponsor["cosponsor"]
    assert cosponsor["legislator_bioguide_id"] == "G000386"
    assert cosponsor["cosponsor"] and cosponsor["original"]
    assert cosponsor["sponsorship_date"] == date(2025, 1, 13)
    assert not unknown["original"]


def test_amendment_that_was_only_submitted():
    amendment = parse_bill_status(DOCUMENT)[0]
    assert amendment["fields"]["number"] == 94
    assert amendment["fields"]["status"] == AmendmentStatus.submitted
    assert amendment["fields"]["latest_action_text"] is None
    assert amendment["parent"] == (LegislationChamber.Senate, 8)


def test_bill_without_amendments():
    assert parse_bill_status(b"<billStatus><bill/></billStatus>") == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Amendment SA 14 agreed to in Senate by Voice Vote.", "agreed"),
        ("On agreeing to the Meeks amendment (A023) Agreed to by voice vote.", "agreed"),
        (
            "Amendment SA 23 not agreed to in Senate by Yea-Nay Vote. 46 - 49. "
            "Record Vote Number: 4.",
            "rejected",
        ),
        (
            "On agreeing to the Greene (GA) amendment (A005) Failed by recorded vote: "
            "6 - 422 (Roll no. 201).",
            "rejected",
        ),
        (
            "Amendment SA 1, under the order of 1/2/2025, not having achieved 60 votes "
            "in the affirmative, not agreed to in Senate by Yea-Nay Vote. 50 - 49.",
            "rejected",
        ),
        ("SA 9 fell when SA 8 withdrawn.", "fell"),
        ("Proposed amendment SA 8 withdrawn in Senate.", "withdrawn"),
        (
            "Senate amendment agreed to: The amendment SA 8 withdrawn by Unanimous "
            "Consent.",
            "withdrawn",
        ),
        ("Amendment SA 8 ruled out of order by the chair.", "out_of_order"),
        ("Motion to table amendment SA 8 agreed to in Senate by Voice Vote.", "tabled"),
        ("Motion to table amendment SA 8 not agreed to in Senate by Voice Vote.", None),
        (
            "Motion to waive all budgetary discipline with respect to amendment SA 8 "
            "agreed to in Senate by Yea-Nay Vote. 60 - 39.",
            None,
        ),
        (
            "Roll call votes on amendments in Senate: Motion to waive all budgetary "
            "discipline with respect to amendment SA 8 agreed to in Senate.",
            None,
        ),
        (
            "Point of order that the amendment violates section 313(b)(1)(e) of the "
            "Congressional Budget Act withdrawn in Senate with respect to amendment SA 8.",
            None,
        ),
        ("Considered by Senate. (consideration: CR S197)", None),
        ("", None),
    ],
)
def test_action_outcome(text, expected):
    outcome = action_outcome(text)
    assert (outcome.value if outcome else None) == expected


def test_saves_amendments(session):
    # SA 94 comes before the one it amends
    assert save_amendments(parse_bill_status(DOCUMENT), 1, session) == 3
    session.commit()

    amendment = get(session, 8)
    assert get(session, 94).parent_amendment_id == amendment.legislation_amendment_id
    assert amendment.parent_amendment_id is None
    # The legislator table doesn't have the third one
    sponsors = session.query(LegislationAmendmentSponsorship).filter_by(
        legislation_amendment_id=amendment.legislation_amendment_id
    )
    assert {x.legislator_bioguide_id for x in sponsors} == {"E000295", "G000386"}
    # Both chambers can use the same number
    house = get(session, 8, LegislationChamber.House)
    assert house.status == AmendmentStatus.proposed
    assert house.description == "An amendment printed in House Report 119-255."


def test_importing_again(session):
    save_amendments(parse_bill_status(DOCUMENT), 1, session)
    session.commit()
    amendment_id = get(session, 8).legislation_amendment_id

    assert save_amendments(parse_bill_status(DOCUMENT), 1, session) == 0

    updated = DOCUMENT.replace(b"2026-03-12T15:02:07Z", b"2026-04-01T00:00:00Z")
    updated = updated.replace(b"crimes resulting in death", b"other crimes")
    assert save_amendments(parse_bill_status(updated), 1, session) == 1
    session.commit()
    amendment = get(session, 8)
    assert amendment.legislation_amendment_id == amendment_id
    assert amendment.purpose == "To include other crimes."
    actions = session.query(LegislationAmendmentAction).filter_by(
        legislation_amendment_id=amendment_id
    )
    assert actions.count() == 2

    assert save_amendments(parse_bill_status(updated), 1, session, replace=True) == 3
    session.commit()
    assert session.query(LegislationAmendment).count() == 3


def test_links_bills_once_they_exist(session):
    save_amendments(parse_bill_status(DOCUMENT), 1, session)
    assert link_bills(1, session) == 0
    bill = {"number": 5, "legislation_type": LegislationType.Bill, "congress_id": 1}
    session.add_all(
        [
            Legislation(legislation_id=7, chamber=LegislationChamber.House, **bill),
            Legislation(legislation_id=9, chamber=LegislationChamber.Senate, **bill),
        ]
    )
    assert link_bills(1, session) == 3
    assert get(session, 8).legislation_id == 9


def test_links_the_vote_of_the_same_year(session):
    save_amendments(parse_bill_status(DOCUMENT), 1, session)
    vote = {"number": 6, "congress_id": 1}
    senate = LegislationChamber.Senate
    session.add_all(
        [
            LegislationVote(id=1, chamber=senate, datetime=datetime(2026, 1, 9), **vote),
            LegislationVote(
                id=2,
                chamber=LegislationChamber.House,
                datetime=datetime(2025, 1, 9),
                **vote,
            ),
            LegislationVote(id=3, chamber=senate, datetime=datetime(2025, 1, 20), **vote),
        ]
    )
    assert link_votes(1, session) == 1
    linked = session.query(LegislationAmendmentAction).filter_by(roll_number=6).one()
    assert linked.legislation_vote_id == 3


def test_takes_the_text_from_the_record(session):
    save_amendments(parse_bill_status(DOCUMENT), 1, session)
    for issue_id, congress_id, day, text in [
        (1, 1, date(2025, 1, 14), "SA 8. As corrected"),
        (2, 1, date(2025, 1, 13), "SA 8. First printing"),
        (3, 2, date(2027, 1, 14), "SA 8. Another Congress"),
    ]:
        session.add(
            CRECIssue(crec_issue_id=issue_id, issue_date=day, congress_id=congress_id)
        )
        session.add(
            CRECGranule(
                crec_granule_id=issue_id,
                crec_issue_id=issue_id,
                section=CRECSection.Senate,
                title="Text of Senate Amendment 8",
            )
        )
        for order_number, part in enumerate([text, "    (1) in paragraph (1);\n  and"]):
            session.add(
                CRECSpeech(
                    crec_granule_id=issue_id,
                    order_number=order_number,
                    content_text=part,
                )
            )
    assert link_text(1, session) == 1
    amendment = get(session, 8)
    assert amendment.text == "SA 8. As corrected\n    (1) in paragraph (1);\n  and"
    assert amendment.crec_granule_id == 1
    assert get(session, 8, LegislationChamber.House).text is None
    assert link_text(1, session) == 0
