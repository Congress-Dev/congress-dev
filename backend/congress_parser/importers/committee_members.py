"""
Who sits on which committee now, from the unitedstates/congress-legislators repository.

Usage:
    python -m congress_parser.importers.committee_members

The file only has the present, so each run replaces what was there. Subcommittees are
left out. The committees themselves come from importers.committees.
"""
import sys

import requests
import yaml

from congress_db.models import (
    LegislationCommittee,
    Legislator,
    LegislatorCommittee,
)
from congress_db.session import Session

URL = (
    "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/"
    "committee-membership-current.yaml"
)


def find_seats(membership: dict, committees: dict, legislators: set) -> list:
    """
    The seats of the file for the committees and legislators we have.

    :param membership: the file, committee code to its members
    :param committees: committee code to legislation_committee_id
    :param legislators: known bioguide ids
    """
    return [
        {
            "bioguide_id": member["bioguide"],
            "legislation_committee_id": committees[code],
            "rank": member.get("rank"),
            "title": member.get("title"),
            "side": member.get("party"),
        }
        for code, members in membership.items()
        if code in committees
        for member in members
        if member.get("bioguide") in legislators
    ]


def import_committee_members(session, membership: dict) -> int:
    # The same committee has a row for each time it was imported, the last one wins
    committees = dict(
        session.query(
            LegislationCommittee.thomas_id,
            LegislationCommittee.legislation_committee_id,
        )
        .filter(LegislationCommittee.parent_id.is_(None))
        .order_by(
            LegislationCommittee.congress_id,
            LegislationCommittee.legislation_committee_id,
        )
        .all()
    )
    legislators = {x for (x,) in session.query(Legislator.bioguide_id)}
    seats = find_seats(membership, committees, legislators)
    if not seats:
        raise ValueError("No seats matched, so the old ones are kept")
    session.query(LegislatorCommittee).delete()
    session.bulk_insert_mappings(LegislatorCommittee, seats)
    return len(seats)


if __name__ == "__main__":
    response = requests.get(URL, timeout=120)
    response.raise_for_status()
    session = Session()
    try:
        count = import_committee_members(session, yaml.safe_load(response.text))
        session.commit()
    except ValueError as e:
        print(e)
        sys.exit(1)
    print(f"Imported {count} committee seats")
