from datetime import date, datetime

import pytest
import requests
from lxml import etree

from congress_db.models import (
    Congress,
    Legislation,
    LegislationChamber,
    LegislationType,
    LegislationVote,
)
from congress_parser.importers import votes
from congress_parser.utils.congresses import congress_for, congresses_to_import

HOUSE = """<rollcall-vote><vote-metadata><legis-num>H R 5</legis-num>
<vote-question>On Passage</vote-question><vote-type>YEA-AND-NAY</vote-type>
<vote-result>Passed</vote-result><action-date>9-Jan-2026</action-date>
<action-time>1:30 PM</action-time><vote-totals>
<totals-by-party><party>Republican</party>{0}</totals-by-party>
<totals-by-party><party>Democratic</party>{0}</totals-by-party>
<totals-by-vote>{0}</totals-by-vote></vote-totals></vote-metadata>
<vote-data><recorded-vote><legislator name-id="X1">X</legislator><vote>Yea</vote>
</recorded-vote></vote-data></rollcall-vote>""".format(
    "<yea-total>1</yea-total><nay-total>0</nay-total>"
    "<present-total>0</present-total><not-voting-total>0</not-voting-total>"
)


@pytest.mark.parametrize(
    "day, sitting, imported",
    [
        (date(2026, 12, 31), 119, [119]),
        (date(2027, 1, 2), 119, [119]),
        (date(2027, 1, 3), 120, [119, 120]),
        (date(2027, 6, 1), 120, [120]),
    ],
)
def test_congresses(day, sitting, imported):
    assert congress_for(day) == sitting
    assert congresses_to_import(day) == imported


@pytest.mark.parametrize(
    "status, content_type, found",
    [
        (200, "application/xml; charset=UTF-8", True),
        (200, "text/xml", True),
        (500, "text/plain; charset=UTF-8", False),
        (301, "text/html", False),
        (404, "text/html", False),
    ],
)
def test_missing_votes(monkeypatch, status, content_type, found):
    response = requests.Response()
    response.status_code = status
    response._content = b"<vote/>" if found else b"The vote file could not be read."
    response.headers["Content-Type"] = content_type
    monkeypatch.setattr(votes.requests, "get", lambda *args, **kwargs: response)
    assert (votes.fetch_rollcall("x") is not None) == found


@pytest.fixture
def congress(session):
    congress = Congress(session_number=119)
    session.add(congress)
    session.flush()
    bill = Legislation(
        number=5,
        chamber=LegislationChamber.House,
        legislation_type=LegislationType.Bill,
        congress_id=congress.congress_id,
    )
    session.add_all(
        [
            bill,
            LegislationVote(
                number=362,
                chamber=LegislationChamber.House,
                congress_id=congress.congress_id,
                datetime=datetime(2025, 12, 18),
            ),
        ]
    )
    session.commit()
    return congress


@pytest.mark.parametrize("every, first", [(False, 4), (True, 1)])
def test_numbers_restart_every_year(session, congress, monkeypatch, every, first):
    session.add(
        LegislationVote(
            number=3,
            chamber=LegislationChamber.House,
            congress_id=congress.congress_id,
            datetime=datetime(2026, 1, 8),
        )
    )
    session.commit()
    asked = []

    def fetch(url):
        if "senate" in url:
            assert "vote1192/vote_119_2_00001" in url
            raise requests.ConnectionError
        asked.append(int(url[-7:-4]))
        if len(asked) == 1:
            # No question or date, as in the vote for a Speaker
            return etree.fromstring("<rollcall-vote><vote-metadata/></rollcall-vote>")
        return etree.fromstring(HOUSE) if len(asked) < 4 else None

    monkeypatch.setattr(votes, "fetch_rollcall", fetch)
    assert votes.import_year(session, 2026, every) == [2, 0]
    assert asked == [x for x in range(first, first + 5) if x != 3][:4]
    numbers = votes.get_rollcalls(
        session, LegislationChamber.House, congress.congress_id, 2026
    )
    assert numbers == {3, *asked[1:3]}
