"""
Amendment importer.

Reads the amendments listed in govinfo's bill status files, for every kind of bill
and resolution. Those files have no amendment text, so for the Senate it is taken
from the Congressional Record, which has to be imported first. Nothing we import has
the text of House amendments.

Usage:
    python -m congress_parser.importers.amendments
    python -m congress_parser.importers.amendments --congress 119 --type s
    python -m congress_parser.importers.amendments --replace

Amendments that haven't changed at the source are skipped unless --replace is given.
"""

import argparse
import logging
import re
import sys
import tempfile
import zipfile
from datetime import date, datetime
from typing import Dict, Iterator, List, Optional, Tuple

import requests
from lxml import etree

from congress_db.session import Session
from congress_db.models import (
    AmendmentStatus,
    Congress,
    CRECGranule,
    CRECIssue,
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
from congress_parser.importers.congressional_record import congress_for

logger = logging.getLogger(__name__)

ARCHIVE_URL = (
    "https://www.govinfo.gov/bulkdata/BILLSTATUS/{congress}/{bill_type}/"
    "BILLSTATUS-{congress}-{bill_type}.zip"
)

BILL_TYPES = {
    "HR": (LegislationChamber.House, LegislationType.Bill),
    "S": (LegislationChamber.Senate, LegislationType.Bill),
    "HJRES": (LegislationChamber.House, LegislationType.JRes),
    "SJRES": (LegislationChamber.Senate, LegislationType.JRes),
    "HCONRES": (LegislationChamber.House, LegislationType.CRes),
    "SCONRES": (LegislationChamber.Senate, LegislationType.CRes),
    "HRES": (LegislationChamber.House, LegislationType.Res),
    "SRES": (LegislationChamber.Senate, LegislationType.Res),
}
CHAMBERS = {"HAMDT": LegislationChamber.House, "SAMDT": LegislationChamber.Senate}

# Some actions repeat another one behind a label, "Senate amendment agreed to: ..."
LABEL = re.compile(
    r"^(?:(?:House|Senate) amendment [^:]*|Roll call votes on amendments in \w+): "
)
# The first match wins, so the more specific wording comes first
OUTCOMES = [
    # "SA 9 fell when SA 8 withdrawn."
    (re.compile(r"\bfell when\b", re.I), AmendmentStatus.fell),
    (re.compile(r"\bout of order\b", re.I), AmendmentStatus.out_of_order),
    (
        re.compile(r"^Motion to table .*(?<!not )\bagreed to\b", re.I),
        AmendmentStatus.tabled,
    ),
    # Anything else about how to proceed has a result of its own
    (re.compile(r"^(?:Cloture |Motion\b|Point of order\b)", re.I), None),
    (re.compile(r"\bwithdrawn\b", re.I), AmendmentStatus.withdrawn),
    (re.compile(r"\bnot agreed to\b|\bFailed\b", re.I), AmendmentStatus.rejected),
    (re.compile(r"\bagreed to\b", re.I), AmendmentStatus.agreed),
]
# "Yea-Nay Vote. 75 - 24." and "recorded vote: 261 - 167"
TALLY = re.compile(r"\b(?:vote|nays)[.:]?\s+(\d{1,3})\s*-\s*(\d{1,3})\b", re.I)


def action_outcome(text: str) -> Optional[AmendmentStatus]:
    """The result an action describes, or None if it didn't settle anything"""
    text = LABEL.sub("", text)
    for pattern, status in OUTCOMES:
        if pattern.search(text):
            return status
    return None


def parse_date(value: Optional[str]) -> Optional[date]:
    """The day of "2025-01-13" or "2025-01-13T05:00:00Z", which is midnight Eastern"""
    return date.fromisoformat(value[:10]) if value else None


def parse_action(item) -> dict:
    text = item.findtext("text") or ""
    tally = TALLY.search(text)
    roll_number = item.findtext("recordedVotes/recordedVote/rollNumber")
    return {
        "action_date": parse_date(item.findtext("actionDate")),
        "text": text or None,
        "action_type": item.findtext("type"),
        "roll_number": int(roll_number) if roll_number else None,
        "yeas": int(tally[1]) if tally else None,
        "nays": int(tally[2]) if tally else None,
    }


def parse_sponsors(element) -> List[dict]:
    """The sponsor and cosponsors. A committee can sponsor too, but isn't included."""
    sponsors = {}
    for path in ["sponsors/item", "cosponsors/item"]:
        for item in element.findall(path):
            bioguide_id = item.findtext("bioguideId")
            if not bioguide_id or bioguide_id in sponsors:
                continue
            cosponsor = path.startswith("co")
            original = item.findtext("isOriginalCosponsor")
            sponsors[bioguide_id] = {
                "legislator_bioguide_id": bioguide_id,
                "cosponsor": cosponsor,
                "original": original == "True" if cosponsor else None,
                "sponsorship_date": parse_date(item.findtext("sponsorshipDate")),
                "sponsorship_withdrawn_date": parse_date(
                    item.findtext("sponsorshipWithdrawnDate")
                ),
            }
    return list(sponsors.values())


def parse_amendment(element) -> dict:
    """
    One <amendment> of a bill status file: "fields" for the amendment itself, and
    its "actions" from oldest to newest, "sponsors" and "parent".
    """
    # The source has the newest action first
    actions = [parse_action(x) for x in element.findall("actions/actions/item")][::-1]
    outcomes = [action_outcome(x["text"] or "") for x in reversed(actions)]
    proposed_date = parse_date(element.findtext("proposedDate"))
    chamber = CHAMBERS[element.findtext("type")]
    # In the House, only amendments that are offered get a number
    offered = proposed_date or chamber == LegislationChamber.House
    status = next(
        (x for x in outcomes if x),
        AmendmentStatus.proposed if offered else AmendmentStatus.submitted,
    )

    updated = element.findtext("updateDate")
    parent = element.find("amendedAmendment")
    return {
        "fields": {
            "chamber": chamber,
            "number": int(element.findtext("number")),
            "bill_type": element.findtext("amendedBill/type"),
            "bill_number": int(element.findtext("amendedBill/number")),
            "purpose": element.findtext("purpose"),
            "description": element.findtext("description"),
            "status": status,
            "submitted_date": parse_date(element.findtext("submittedDate")),
            "proposed_date": proposed_date,
            "latest_action_date": parse_date(
                element.findtext("latestAction/actionDate")
            ),
            "latest_action_text": element.findtext("latestAction/text"),
            "source_updated_at": (
                datetime.fromisoformat(updated.replace("Z", "")) if updated else None
            ),
        },
        "actions": actions,
        "sponsors": parse_sponsors(element),
        "parent": (
            (CHAMBERS[parent.findtext("type")], int(parent.findtext("number")))
            if parent is not None
            else None
        ),
    }


def parse_bill_status(document: bytes) -> List[dict]:
    """The amendments in a bill status file"""
    if b"<amendments>" not in document:
        return []
    root = etree.fromstring(document)
    return [parse_amendment(x) for x in root.findall("bill/amendments/amendment")]


def save_amendments(
    amendments: List[dict], congress_id: int, session, replace: bool = False
) -> int:
    """
    Adds or updates the amendments of one bill, and returns how many there were
    to save
    """
    in_congress = session.query(LegislationAmendment).filter(
        LegislationAmendment.congress_id == congress_id
    )
    existing = {
        (x.chamber, x.number): x
        for x in in_congress.filter(
            LegislationAmendment.number.in_([x["fields"]["number"] for x in amendments])
        )
    }
    changed = []
    for amendment in amendments:
        fields = amendment["fields"]
        row = existing.get((fields["chamber"], fields["number"]))
        if row is None:
            row = LegislationAmendment(congress_id=congress_id)
            session.add(row)
            existing[fields["chamber"], fields["number"]] = row
        elif row.source_updated_at == fields["source_updated_at"] and not replace:
            continue
        for name, value in fields.items():
            setattr(row, name, value)
        changed.append((amendment, row))
    session.flush()

    # The source can name people the legislator table doesn't have yet
    named = {x["legislator_bioguide_id"] for a, _ in changed for x in a["sponsors"]}
    known = {
        bioguide_id
        for (bioguide_id,) in session.query(Legislator.bioguide_id).filter(
            Legislator.bioguide_id.in_(named)
        )
    }
    if named - known:
        logger.warning(f"Unknown sponsors: {', '.join(sorted(named - known))}")

    for amendment, row in changed:
        amendment_id = row.legislation_amendment_id
        for model in [LegislationAmendmentAction, LegislationAmendmentSponsorship]:
            session.query(model).filter(
                model.legislation_amendment_id == amendment_id
            ).delete(synchronize_session=False)
        session.add_all(
            LegislationAmendmentAction(
                legislation_amendment_id=amendment_id, order_number=index, **action
            )
            for index, action in enumerate(amendment["actions"])
        )
        session.add_all(
            LegislationAmendmentSponsorship(
                legislation_amendment_id=amendment_id, **sponsor
            )
            for sponsor in amendment["sponsors"]
            if sponsor["legislator_bioguide_id"] in known
        )
        parent = existing.get(amendment["parent"])
        if parent is None and amendment["parent"]:
            chamber, number = amendment["parent"]
            parent = in_congress.filter(
                LegislationAmendment.chamber == chamber,
                LegislationAmendment.number == number,
            ).first()
        row.parent_amendment_id = parent.legislation_amendment_id if parent else None
    return len(changed)


def link_bills(congress_id: int, session) -> int:
    """Links amendments to their bill, which may have been imported after them"""
    unlinked = (
        session.query(LegislationAmendment)
        .filter(
            LegislationAmendment.congress_id == congress_id,
            LegislationAmendment.legislation_id.is_(None),
        )
        .all()
    )
    bills = {
        (chamber, legislation_type, number): legislation_id
        for legislation_id, chamber, legislation_type, number in session.query(
            Legislation.legislation_id,
            Legislation.chamber,
            Legislation.legislation_type,
            Legislation.number,
        ).filter(
            Legislation.congress_id == congress_id,
            Legislation.number.in_({x.bill_number for x in unlinked}),
        )
    }
    for amendment in unlinked:
        amendment.legislation_id = bills.get(
            (*BILL_TYPES[amendment.bill_type], amendment.bill_number)
        )
    return sum(x.legislation_id is not None for x in unlinked)


def link_votes(congress_id: int, session) -> int:
    """Links the actions that were roll call votes to the votes we have"""
    unlinked = (
        session.query(LegislationAmendmentAction, LegislationAmendment.chamber)
        .join(
            LegislationAmendment,
            LegislationAmendment.legislation_amendment_id
            == LegislationAmendmentAction.legislation_amendment_id,
        )
        .filter(
            LegislationAmendment.congress_id == congress_id,
            LegislationAmendmentAction.roll_number.isnot(None),
            LegislationAmendmentAction.legislation_vote_id.is_(None),
        )
        .all()
    )
    # Roll call numbers start over every year
    votes = {
        (chamber, number, held_at.year): vote_id
        for vote_id, chamber, number, held_at in session.query(
            LegislationVote.id,
            LegislationVote.chamber,
            LegislationVote.number,
            LegislationVote.datetime,
        ).filter(
            LegislationVote.congress_id == congress_id,
            LegislationVote.datetime.isnot(None),
        )
    }
    for action, chamber in unlinked:
        action.legislation_vote_id = votes.get(
            (chamber, action.roll_number, action.action_date.year)
        )
    return sum(action.legislation_vote_id is not None for action, _ in unlinked)


def link_text(congress_id: int, session) -> int:
    """
    Copies the text of Senate amendments from the Congressional Record, where each
    has an entry of its own named "Text of Senate Amendment 8"
    """
    missing = {
        f"Text of Senate Amendment {x.number}": x
        for x in session.query(LegislationAmendment).filter(
            LegislationAmendment.congress_id == congress_id,
            LegislationAmendment.chamber == LegislationChamber.Senate,
            LegislationAmendment.crec_granule_id.is_(None),
        )
    }
    if not missing:
        return 0
    # An amendment can be printed again as a correction, so the newest entry wins
    entries = {
        title: granule_id
        for title, granule_id in session.query(
            CRECGranule.title, CRECGranule.crec_granule_id
        )
        .join(CRECIssue, CRECIssue.crec_issue_id == CRECGranule.crec_issue_id)
        .filter(
            CRECIssue.congress_id == congress_id,
            CRECGranule.title.like("Text of Senate Amendment %"),
        )
        .order_by(CRECIssue.issue_date, CRECGranule.order_number)
        if title in missing
    }
    for title, granule_id in entries.items():
        speeches = (
            session.query(CRECSpeech.content_text)
            .filter(CRECSpeech.crec_granule_id == granule_id)
            .order_by(CRECSpeech.order_number)
        )
        amendment = missing[title]
        amendment.crec_granule_id = granule_id
        amendment.text = "\n".join(text for (text,) in speeches if text)
    return len(entries)


def download_statuses(congress: int, bill_type: str) -> Iterator[Tuple[str, bytes]]:
    """The name and content of every bill status file of this type"""
    url = ARCHIVE_URL.format(congress=congress, bill_type=bill_type.lower())
    logger.info(f"Downloading {url}")
    with tempfile.TemporaryFile() as download:
        with requests.get(url, timeout=120, stream=True) as response:
            response.raise_for_status()
            for chunk in response.iter_content(1 << 20):
                download.write(chunk)
        with zipfile.ZipFile(download) as archive:
            for name in archive.namelist():
                yield name, archive.read(name)


def import_type(
    congress: int, congress_id: int, bill_type: str, session, replace: bool = False
) -> Dict[str, int]:
    """Imports the amendments to every bill of one type, one transaction per bill"""
    counts = {"found": 0, "saved": 0, "failed bills": 0}
    for name, document in download_statuses(congress, bill_type):
        try:
            amendments = parse_bill_status(document)
            if amendments:
                counts["saved"] += save_amendments(
                    amendments, congress_id, session, replace
                )
                session.commit()
                counts["found"] += len(amendments)
        except Exception:
            logger.exception(f"Error importing the amendments in {name}")
            session.rollback()
            counts["failed bills"] += 1
    logger.info(f"{bill_type}: {counts}")
    return counts


def run_import(congress: int, bill_types: List[str], replace: bool = False) -> bool:
    """Returns whether everything was imported"""
    session = Session()
    try:
        row = (
            session.query(Congress).filter(Congress.session_number == congress).first()
        )
        if row is None:
            raise ValueError(f"Congress {congress} not found in database")
        congress_id = row.congress_id

        complete = True
        for bill_type in bill_types:
            try:
                counts = import_type(congress, congress_id, bill_type, session, replace)
                complete = complete and not counts["failed bills"]
            except (requests.RequestException, zipfile.BadZipFile):
                logger.exception(f"Could not download the {bill_type} files")
                complete = False

        for link in [link_bills, link_votes, link_text]:
            logger.info(f"{link.__name__}: {link(congress_id, session)}")
            session.commit()
        return complete
    finally:
        Session.remove()


def main():
    parser = argparse.ArgumentParser(description="Import amendments to bills.")
    parser.add_argument(
        "--congress",
        type=int,
        default=congress_for(date.today()),
        help="(default: %(default)s)",
    )
    parser.add_argument(
        "--type",
        type=str.upper,
        choices=list(BILL_TYPES),
        help="only amendments to this type of bill",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="update amendments that haven't changed at the source too",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    bill_types = [args.type] if args.type else list(BILL_TYPES)
    if not run_import(args.congress, bill_types, args.replace):
        sys.exit(1)


if __name__ == "__main__":
    main()
