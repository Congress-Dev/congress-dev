"""
Bill status importer: actions, committees, subjects, titles, summaries and related bills.

Usage:
    python3 -m congress_parser.importers.statuses
    python3 -m congress_parser.importers.statuses --congress 118
    python3 -m congress_parser.importers.statuses --replace

Bills that haven't changed at the source are skipped unless --replace is given.
"""

import argparse
import logging
from datetime import date
from typing import List

from congress_db.models import Congress, Legislation
from congress_db.session import Session
from congress_parser.importers.amendments import ARCHIVE_URL, BILL_TYPES
from congress_parser.importers.bills import download_path
from congress_parser.status_parser import link_related_bills, parse_archive
from congress_parser.utils.congresses import congresses_to_import

logger = logging.getLogger(__name__)


def types_with_bills(congress: int, session) -> List[str]:
    """The types of bills that we have any of, there is no use in the files of others"""
    found = {
        tuple(x)
        for x in session.query(Legislation.chamber, Legislation.legislation_type)
        .join(Congress, Congress.congress_id == Legislation.congress_id)
        .filter(Congress.session_number == congress)
        .distinct()
    }
    return [name for name, key in BILL_TYPES.items() if key in found]


def main() -> None:
    parser = argparse.ArgumentParser(description="Import the status of bills.")
    parser.add_argument("--congress", type=int, help="(default: the current one)")
    parser.add_argument(
        "--replace",
        action="store_true",
        help="read bills that haven't changed at the source too",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)

    session = Session()
    congresses = [args.congress] if args.congress else congresses_to_import(date.today())
    for congress in congresses:
        for name in types_with_bills(congress, session):
            url = ARCHIVE_URL.format(congress=congress, bill_type=name.lower())
            path = download_path(url, dir_name="statuses")
            if path is None:
                logger.info(f"No {name} statuses for the {congress}th Congress yet")
                continue
            counts = parse_archive(path, session, args.replace)
            logger.info(f"{congress} {name}: {counts}")
    logger.info(f"Linked {link_related_bills(session)} related bills")
    session.commit()


if __name__ == "__main__":
    main()
