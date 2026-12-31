"""
Congressional roll-call vote importer.

Fetches and parses roll-call vote XML from both chambers:

    House: clerk.house.gov/evs/{year}/roll{index}.xml
        - Uses <vote-metadata> for vote summary and <recorded-vote> for individual votes
        - Vote types: YEA-AND-NAY (others are skipped)
        - Legislators identified by name-id (bioguide ID)

    Senate: senate.gov/legislative/LIS/roll_call_votes/vote{congress}{session}/vote_{congress}_{session}_{index}.xml
        - Uses <count> for totals and <members><member> for individual votes
        - Legislators identified by lis_member_id (LIS ID, mapped to bioguide)

Both number their votes from 1 again every year. The importer continues after the last
vote we have of the year, until the site answers with something that isn't a vote.

Usage:
    python -m congress_parser.importers.votes
    python -m congress_parser.importers.votes --year 2026 --all  # Votes that were missed
"""

import argparse
from datetime import date, datetime
from typing import List, Optional, Set

import requests
from sqlalchemy import extract
from lxml import etree
from lxml.etree import Element
import json
import logging
import re
import os

from congress_db.session import Session
from congress_db.models import LegislationVote, LegislatorVote, LegislatorVoteType, Legislation, LegislationChamber, Legislator, Congress
from congress_parser.utils.congresses import congress_for

webhook_url = os.environ.get("DISCORD_WEBHOOK", None)

NO_VOTES = {'yay': 0, 'nay': 0, 'present': 0, 'abstain': 0}
HOUSE_ROLL_TEMPLATE = "https://clerk.house.gov/evs/{year}/roll{index:03}.xml"
SENATE_ROLL_TEMPLATE = (
    "https://www.senate.gov/legislative/LIS/roll_call_votes/vote{congress}{session_number}/"
    "vote_{congress}_{session_number}_{index:05}.xml"
)


def get_rollcalls(
    session, chamber: LegislationChamber, congress_id: int, year: int
) -> Set[int]:
    """Numbers of the votes that we have of a year"""
    return {
        number
        for number, in session.query(LegislationVote.number).filter(
            LegislationVote.chamber == chamber,
            LegislationVote.congress_id == congress_id,
            extract("year", LegislationVote.datetime) == year,
        )
    }


def fetch_rollcall(url: str) -> Optional[Element]:
    """The vote, or None if there is none (yet)"""
    logging.info(f"Fetching rollcall vote from {url}")
    # The Senate redirects to a page, the House answers with an error in plain text
    resp = requests.get(url, timeout=60, allow_redirects=False)
    if resp.status_code != 200 or "xml" not in resp.headers.get("Content-Type", ""):
        return None
    return etree.fromstring(resp.content)


def download_rollcalls(session, template, parse, congress_id, known, start, **values):
    """
    Imports the votes after a number, until there are no more. A vote that can't be read
    doesn't stop the ones after it.
    """
    rec = []
    index = start
    while True:
        index += 1
        if index in known:
            continue
        root = fetch_rollcall(template.format(index=index, **values))
        if root is None:
            logging.info(f"No vote {index}, done")
            return rec
        try:
            vote = parse(session, root, index, congress_id)
        except Exception:
            logging.exception(f"Could not parse rollcall {index}")
            session.rollback()
            continue
        if vote is not None:
            rec.append(vote)


def parse_house_rollcall(
    session, root: Element, index: int, congress: int
) -> Optional[LegislationVote]:
    """
    Stores the totals by party and the votes of the members, if the vote was about a bill
    that we have.
    """
    if not root.xpath("//vote-metadata"):
        return None

    by_total = {}
    by_party = {}
    by_legislator = {}

    vote_date = root.xpath("//action-date/text()")[0]
    vote_time = root.xpath("//action-time/text()")[0]
    vote_question = root.xpath("//vote-question/text()")[0]
    vote_type = root.xpath("//vote-type/text()")[0]
    vote_result = root.xpath("//vote-result/text()")[0]

    legislation_number = None
    legislation_number_data = root.xpath("//legis-num/text()")

    if len(legislation_number_data) > 0:
        legislation_pattern = r"H R (\d+)"
        legislation_match = re.match(legislation_pattern, legislation_number_data[0])

        if legislation_match:
            legislation_number = legislation_match.group(1)
        else:
            logging.info(f"Skipping rollcall {index} due to unsupported legislation_number {legislation_number_data[0]}")
            return None
    else:
        logging.info(f"Skipping rollcall {index} due to missing legislation_number")
        return None

    if "YEA-AND-NAY" not in vote_type:
        logging.info(f"Skipping rollcall {index} due to unsupported vote_type {vote_type}")
        return None

    totals_data = root.xpath("//totals-by-vote")
    if len(totals_data) == 1:
        by_total = {
            'yay': int(totals_data[0].xpath("./yea-total/text()")[0]),
            'nay': int(totals_data[0].xpath("./nay-total/text()")[0]),
            'present': int(totals_data[0].xpath("./present-total/text()")[0]),
            'abstain': int(totals_data[0].xpath("./not-voting-total/text()")[0]),
        }

    party_data = root.xpath("//totals-by-party")
    if len(party_data) > 0:
        for party in party_data:
            party_type = party.xpath("./party/text()")[0]  # Get the party name
            by_party[party_type] = {
                'yay': int(party.xpath("./yea-total/text()")[0]),
                'nay': int(party.xpath("./nay-total/text()")[0]),
                'present': int(party.xpath("./present-total/text()")[0]),
                'abstain': int(party.xpath("./not-voting-total/text()")[0]),
            }

    vote_data = root.xpath("//recorded-vote")
    if len(vote_data) > 0:
        for vote in vote_data:
            legislator = vote.xpath('./legislator')[0]
            by_legislator[legislator.get('name-id')] = {
                'vote': LegislatorVoteType.from_string(vote.xpath('./vote/text()')[0])
            }

    if by_total and by_party and by_legislator:
        legislation = (session
            .query(Legislation)
            .filter(Legislation.number == legislation_number)
            .filter(Legislation.chamber == 'House')
            .filter(Legislation.congress_id == congress)
            .first())

        if legislation is None:
            logging.error(f"Could not find matching legislation for H.R.{legislation_number}")
            return None

        legislation_vote_data = {
            'number': index,
            'datetime': datetime.strptime(f"{vote_date} {vote_time}", "%d-%b-%Y %I:%M %p"),
            'legislation_id': legislation.legislation_id,
            'question': vote_question,
            'independent': json.dumps(by_party.get('Independent', NO_VOTES)),
            'republican': json.dumps(by_party['Republican']),
            'democrat': json.dumps(by_party['Democratic']),
            'total': json.dumps(by_total),
            'passed': (vote_result == 'Passed'),
            'chamber': LegislationChamber.House,
            'congress_id': congress,
        }

        legislation_vote = LegislationVote(**legislation_vote_data)

        try:
            session.add(legislation_vote)
            session.commit()
        except Exception:
            session.rollback()
            logging.error("Could not commit LegislationVote to database")
            return None

        legislator_votes = []
        for bioguide_id, vote_info in by_legislator.items():
            legislator = (session
                .query(Legislator)
                .filter(Legislator.bioguide_id == bioguide_id)
                .first())

            if legislator is None:
                logging.info(f"Missing legislator information for {bioguide_id}")
                continue

            legislator_vote_data = {
                'legislation_vote_id': legislation_vote.id,
                'legislator_bioguide_id': bioguide_id,
                **vote_info
            }

            legislator_vote = LegislatorVote(**legislator_vote_data)
            legislator_votes.append(legislator_vote)

        try:
            session.add_all(legislator_votes)
            session.commit()
        except Exception:
            session.rollback()
            logging.error("Could not commit LegislatorVote to database")

        logging.info(f"Finished parsing rollcall {index}")
        return legislation_vote
    else:
        logging.info(f"Skipping rollcall {index} due to missing vote data")
    return None

def parse_senate_rollcall(
    session, root: Element, index: int, congress: int
) -> Optional[LegislationVote]:
    """
    The same for the Senate, whose XML has the totals in <count> and the votes in
    <members><member> with LIS IDs.
    """
    by_total = {}
    by_party = {}
    by_legislator = {}

    vote_date = root.xpath("//vote_date/text()")[0]
    vote_question = root.xpath("//question/text()")[0]
    vote_result = root.xpath("//vote_result/text()")[0]

    legislation_number = None
    legislation_number_data = root.xpath("//document//document_name/text()")

    if len(legislation_number_data) > 0:
        legislation_pattern = r"S. (\d+)"
        legislation_match = re.match(legislation_pattern, legislation_number_data[0])

        if legislation_match:
            legislation_number = legislation_match.group(1)
        else:
            logging.info(f"Skipping rollcall {index} due to unsupported legislation_number {legislation_number_data[0]}")
            return None
    else:
        logging.info(f"Skipping rollcall {index} due to missing legislation_number")
        return None

    totals_data = root.xpath("//count")
    if len(totals_data) == 1:
        by_total = {
            'yay': int(totals_data[0].xpath("./yeas/text()")[0]),
            'nay': int(totals_data[0].xpath("./nays/text()")[0]),
            'present': int(totals_data[0].xpath("./present/text()")[0] if len(totals_data[0].xpath("./present/text()")) > 0 else 0),
            'abstain': int(totals_data[0].xpath("./absent/text()")[0] if len(totals_data[0].xpath("./absent/text()")) > 0 else 0),
        }

    for party in ['D', 'R', 'I']:
        by_party[party] = {
            'yay': 0,
            'nay': 0,
            'present': 0,
            'abstain': 0,
        }

    vote_data = root.xpath("//members//member")
    if len(vote_data) > 0:
        for vote in vote_data:
            legislator = vote.xpath('./lis_member_id/text()')[0]
            party = vote.xpath('./party/text()')[0]
            vote = LegislatorVoteType.from_string(vote.xpath('./vote_cast/text()')[0])

            by_legislator[legislator] = { 'vote': vote }
            by_party[party][vote.value] = by_party[party][vote.value] + 1

    if by_total and by_party and by_legislator:
        legislation = (session
            .query(Legislation)
            .filter(Legislation.number == legislation_number)
            .filter(Legislation.chamber == 'Senate')
            .filter(Legislation.congress_id == congress)
            .first())

        if legislation is None:
            logging.error(f"Could not find matching legislation for S.{legislation_number}")
            return None

        legislation_vote_data = {
            'number': index,
            'datetime': datetime.strptime(vote_date, "%B %d, %Y, %I:%M %p"),
            'legislation_id': legislation.legislation_id,
            'question': vote_question,
            'independent': json.dumps(by_party['I']),
            'republican': json.dumps(by_party['R']),
            'democrat': json.dumps(by_party['D']),
            'total': json.dumps(by_total),
            'passed': (' Agreed' in vote_result),
            'chamber': LegislationChamber.Senate,
            'congress_id': congress,
        }

        legislation_vote = LegislationVote(**legislation_vote_data)

        try:
            session.add(legislation_vote)
            session.commit()
        except Exception:
            session.rollback()
            logging.error("Could not commit LegislationVote to database")
            return None

        legislator_votes = []
        for lis_id, vote_info in by_legislator.items():
            legislator = (session
                .query(Legislator)
                .filter(Legislator.lis_id == lis_id)
                .first())

            if legislator is None:
                logging.info(f"Missing legislator information for {lis_id}")
                continue

            legislator_vote_data = {
                'legislation_vote_id': legislation_vote.id,
                'legislator_bioguide_id': legislator.bioguide_id,
                **vote_info
            }

            legislator_vote = LegislatorVote(**legislator_vote_data)
            legislator_votes.append(legislator_vote)

        try:
            session.add_all(legislator_votes)
            session.commit()
        except Exception:
            session.rollback()
            logging.error("Could not commit LegislatorVote to database")

        logging.info(f"Finished parsing rollcall {index}")
        return legislation_vote
    else:
        logging.info(f"Skipping rollcall {index} due to missing vote data")
    return None

def send_message(text):
    if webhook_url is not None:
        import requests

        requests.post(webhook_url, json={"content": text})

def import_year(session, year: int, every: bool) -> List[int]:
    """Imports the votes of a year. Returns how many there were in each chamber"""
    # The first days of an odd year belong to the previous Congress, but have no votes
    number = congress_for(date(year, 12, 31))
    congress = session.query(Congress).filter(Congress.session_number == number).first()
    if congress is None:
        logging.error(f"The {number}th Congress is not in the database")
        return [0, 0]

    counts = []
    for chamber, template, parse in [
        (LegislationChamber.House, HOUSE_ROLL_TEMPLATE, parse_house_rollcall),
        (LegislationChamber.Senate, SENATE_ROLL_TEMPLATE, parse_senate_rollcall),
    ]:
        try:
            known = get_rollcalls(session, chamber, congress.congress_id, year)
            votes = download_rollcalls(
                session,
                template,
                parse,
                congress.congress_id,
                known,
                0 if every else max(known, default=0),
                year=year,
                congress=number,
                session_number=2 - year % 2,
            )
            counts.append(len(votes))
        except (requests.RequestException, etree.XMLSyntaxError):
            logging.exception(f"Could not get the votes of the {chamber.value}")
            session.rollback()
            counts.append(0)
    return counts


def download_to_database(year: Optional[int] = None, every: bool = False):
    session = Session()
    today = date.today()
    # The last votes of a year are published after it ended
    years = [year] if year else [today.year - 1] * (today.month == 1) + [today.year]
    counts = [import_year(session, x, every) for x in years]
    house, senate = (sum(x) for x in zip(*counts))
    send_message(f"Added {house} House and {senate} Senate rollcall votes today")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import roll call votes.")
    parser.add_argument("--year", type=int, help="(default: the current one)")
    parser.add_argument(
        "--all",
        action="store_true",
        help="start at the first vote of the year, to fill gaps",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    download_to_database(args.year, args.all)
