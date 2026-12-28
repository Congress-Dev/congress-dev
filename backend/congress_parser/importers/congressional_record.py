"""
Congressional Record importer.

Downloads each day's package from govinfo.gov, which gives every entry's text
separately along with an index naming its chamber and speakers. See crec_text.

Usage:
    python -m congress_parser.importers.congressional_record
    python -m congress_parser.importers.congressional_record --workers 8
    python -m congress_parser.importers.congressional_record \
        --start 2025-01-06 --end 2025-01-06 --replace

Days are imported in parallel, one process and one transaction each. PARSE_THREADS
or --workers sets how many; a run without --start fills in every missing day of
the current Congress.
"""

import argparse
import io
import logging
import os
import sys
import zipfile
from datetime import date, timedelta
from typing import List, Optional

import requests
from joblib import Parallel, delayed
from sqlalchemy import func

from congress_db.session import Session
from congress_db.models import (
    CRECIssue,
    CRECGranule,
    CRECSpeech,
    CRECBillReference,
    CRECSection,
    Congress,
    Legislator,
    LegislatorJob,
    Legislation,
    LegislationChamber,
    LegislationType,
)

from congress_parser.importers.crec_text import (
    clean_text,
    match_member,
    parse_mods,
    split_speeches,
    surname,
)
from congress_parser.utils.cite_parser import extract_bill_references

logger = logging.getLogger(__name__)

PACKAGE_URL = "https://www.govinfo.gov/content/pkg/CREC-{date}.zip"
# Days mostly wait on govinfo and the database
WORKERS = int(os.environ.get("PARSE_THREADS", 8))


def congress_for(day: date) -> int:
    """The Congress sitting on a day; a new one starts on January 3 of odd years"""
    year = day.year - 1 if (day.month, day.day) < (1, 3) else day.year
    return (year - 2001) // 2 + 107


def get_congress_start_date(congress_number: int) -> date:
    """Get the start date for a given Congress number."""
    start_year = 2001 + (congress_number - 107) * 2
    return date(start_year, 1, 3)


def find_senator(label: str, congress_number: int, session) -> Optional[str]:
    """
    A "Senator X" speaking in the House is often missing from the index, and the
    title says which chamber to look in.
    """
    if not label or not label.startswith("Senator "):
        return None
    senators = [
        legislator
        for legislator in session.query(Legislator)
        .filter(
            func.upper(Legislator.last_name) == surname(label),
            Legislator.job == LegislatorJob.Senator,
        )
        .all()
        if congress_number in (legislator.congress_id or [])
    ]
    return senators[0].bioguide_id if len(senators) == 1 else None


def resolve_bill_reference(ref: dict, congress_id: int, session) -> Optional[int]:
    """Resolve a bill reference dict to a legislation_id, or None."""
    chamber_map = {
        "House": LegislationChamber.House,
        "Senate": LegislationChamber.Senate,
    }
    type_map = {
        "Bill": LegislationType.Bill,
        "Resolution": LegislationType.Res,
        "Joint Resolution": LegislationType.JRes,
        "Continuing Resolution": LegislationType.CRes,
    }

    chamber = chamber_map.get(ref["chamber"])
    leg_type = type_map.get(ref["legislation_type"])

    if not chamber or not leg_type:
        return None

    legislation = (
        session.query(Legislation)
        .filter(
            Legislation.chamber == chamber,
            Legislation.number == ref["number"],
            Legislation.legislation_type == leg_type,
            Legislation.congress_id == congress_id,
        )
        .first()
    )
    return legislation.legislation_id if legislation else None


def download_package(issue_date: date) -> Optional[bytes]:
    """The day's zip, or None when there was no Record that day"""
    url = PACKAGE_URL.format(date=issue_date.isoformat())
    logger.info(f"Downloading {url}")
    # govinfo answers a missing package with a redirect to its error page
    response = requests.get(url, timeout=120, allow_redirects=False)
    if response.status_code in (302, 404):
        return None
    response.raise_for_status()
    return response.content


def import_package(
    package: bytes, issue_date: date, session, congress_id: int
) -> int:
    """Adds a day's zip to the session and returns the number of entries"""
    package_id = f"CREC-{issue_date.isoformat()}"
    archive = zipfile.ZipFile(io.BytesIO(package))
    entries = parse_mods(archive.read(f"{package_id}/mods.xml"))
    if not entries:
        raise ValueError(f"{package_id} lists no entries")
    everyone = [member for entry in entries for member in entry["members"]]
    # The index can name people the legislator table doesn't have yet
    known = {
        bioguide_id
        for (bioguide_id,) in session.query(Legislator.bioguide_id).filter(
            Legislator.bioguide_id.in_([m["bioguide_id"] for m in everyone])
        )
    }

    issue = CRECIssue(
        issue_date=issue_date,
        congress_id=congress_id,
        package_id=package_id,
    )
    session.add(issue)
    session.flush()

    for order_number, entry in enumerate(entries):
        document = archive.read(f"{package_id}/html/{entry['access_id']}.htm")
        granule = CRECGranule(
            crec_issue_id=issue.crec_issue_id,
            granule_id=entry["access_id"],
            section=CRECSection[entry["section"]],
            title=entry["title"],
            page_start=entry["page_start"],
            page_end=entry["page_end"],
            order_number=order_number,
        )
        session.add(granule)
        session.flush()

        text = clean_text(document.decode("utf-8", errors="replace"))
        for speech_number, segment in enumerate(
            split_speeches(text, entry["section"])
        ):
            label = segment["speaker_raw"]
            bioguide_id = match_member(label, entry["members"], everyone)
            if bioguide_id not in known:
                bioguide_id = find_senator(label, congress_for(issue_date), session)

            content_text = segment["content_text"]
            speech = CRECSpeech(
                crec_granule_id=granule.crec_granule_id,
                speaker_raw=label,
                legislator_bioguide_id=bioguide_id,
                order_number=speech_number,
                content_text=content_text,
                word_count=len(content_text.split()),
            )
            session.add(speech)
            session.flush()

            seen_refs = set()
            for ref in extract_bill_references(content_text):
                ref_key = (ref["chamber"], ref["number"], ref["legislation_type"])
                if ref_key in seen_refs:
                    continue
                seen_refs.add(ref_key)
                session.add(
                    CRECBillReference(
                        crec_speech_id=speech.crec_speech_id,
                        legislation_id=resolve_bill_reference(ref, congress_id, session),
                        cite_text=ref["cite_text"],
                        cite_type=ref["cite_type"],
                        start_offset=ref["start"],
                        end_offset=ref["end"],
                    )
                )

    return len(entries)


def import_daily_record(issue_date: date, session, replace: bool = False) -> bool:
    """
    Import a single day's Congressional Record. With replace, a day that is
    already there is swapped for a fresh copy in the same transaction.
    """
    package_id = f"CREC-{issue_date.isoformat()}"
    existing = session.query(CRECIssue).filter(CRECIssue.package_id == package_id)
    if existing.first() and not replace:
        logger.info(f"Skipping {package_id} - already imported")
        return False

    congress_number = congress_for(issue_date)
    congress = (
        session.query(Congress)
        .filter(Congress.session_number == congress_number)
        .first()
    )
    if not congress:
        raise ValueError(f"Congress {congress_number} not found in database")

    package = download_package(issue_date)
    if package is None:
        return False

    # The database cascades this to the entries, speeches and summaries
    existing.delete(synchronize_session=False)
    count = import_package(package, issue_date, session, congress.congress_id)
    session.commit()
    logger.info(f"Imported {package_id}: {count} entries")
    return True


def import_day(issue_date: date, replace: bool = False) -> Optional[date]:
    """
    Imports one day with its own database session, so that it can run in its own
    process. Returns the day if it failed.
    """
    # A worker process starts without the parent's logging setup
    logging.basicConfig(level=logging.INFO)
    session = Session()
    try:
        import_daily_record(issue_date, session, replace)
    except Exception as e:
        logger.error(f"Error importing {issue_date}: {e}", exc_info=True)
        session.rollback()
        return issue_date
    finally:
        Session.remove()
    return None


def run_import(
    start_date: date = None,
    end_date: date = None,
    replace: bool = False,
    workers: int = WORKERS,
) -> List[date]:
    """
    Run the Congressional Record import for a date range and return the days
    that failed.
    """
    # Not "the day after the newest one": days finish out of order, so a failed
    # or interrupted run can leave gaps. Days already imported cost one query.
    if start_date is None:
        start_date = get_congress_start_date(congress_for(date.today()))
    if end_date is None:
        end_date = date.today()

    logger.info(
        f"Importing Congressional Record from {start_date} to {end_date} "
        f"with {workers} workers"
    )

    # Weekends included: the chambers do sometimes sit then
    days = [
        start_date + timedelta(days=offset)
        for offset in range((end_date - start_date).days + 1)
    ]
    results = Parallel(n_jobs=workers, backend="loky")(
        delayed(import_day)(day, replace) for day in days
    )

    failed = [day for day in results if day]
    if failed:
        logger.error(
            f"{len(failed)} days failed: {', '.join(str(day) for day in failed)}"
        )
    return failed


def main():
    parser = argparse.ArgumentParser(description="Import the Congressional Record.")
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    parser.add_argument(
        "--replace",
        action="store_true",
        help="import days again that are already there; needs --start",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=WORKERS,
        help="days to import at once, -1 for one per CPU (default: %(default)s)",
    )
    args = parser.parse_args()
    if args.replace and not args.start:
        parser.error("--replace needs --start")
    if args.workers == 0:
        parser.error("--workers cannot be 0")

    logging.basicConfig(level=logging.INFO)
    if run_import(args.start, args.end, args.replace, args.workers):
        sys.exit(1)


if __name__ == "__main__":
    # Run the imported copy of this module: joblib sends functions of __main__ to its
    # workers by value, and that fails on the database session they use
    from congress_parser.importers.congressional_record import main as run_main

    run_main()
