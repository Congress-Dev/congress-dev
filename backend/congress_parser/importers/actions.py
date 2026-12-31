"""
Works out what bills change in the US Code, for the versions that are in the database.

    python3 -m congress_parser.importers.actions             # Not parsed yet
    python3 -m congress_parser.importers.actions --outdated  # By an older parser too
    python3 -m congress_parser.importers.actions --bill 119-hr-1
    python3 -m congress_parser.importers.actions --report    # Why amendments failed

--outdated and --bill replace the changes that are stored for a bill, and compare it with
the US Code of its own date. Bills keep their old changes until they are parsed again, and
also if that fails. Use --dry-run to only see how many there are, and --limit to do some
of them, newest first.

PARSE_THREADS is the number of bills to parse at the same time.
"""

import argparse
import os
import re
from collections import Counter
from typing import List, Optional

from joblib import Parallel, delayed
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as SessionType

from congress_db.models import (
    Congress,
    Legislation,
    LegislationActionParse,
    LegislationChamber,
    LegislationType,
    LegislationVersion,
)
from congress_db.session import Session
from congress_parser.actions.parser import PARSER_VERSION, parse_version

THREADS = int(os.environ.get("PARSE_THREADS", -4))

HOUSE, SENATE = LegislationChamber.House, LegislationChamber.Senate
BILL_TYPES = {
    "hr": (HOUSE, LegislationType.Bill),
    "hjres": (HOUSE, LegislationType.JRes),
    "hconres": (HOUSE, LegislationType.CRes),
    "hres": (HOUSE, LegislationType.Res),
    "s": (SENATE, LegislationType.Bill),
    "sjres": (SENATE, LegislationType.JRes),
    "sconres": (SENATE, LegislationType.CRes),
    "sres": (SENATE, LegislationType.Res),
}


def parse_bill_name(name: str):
    """Splits a name like 119-hr-1 or 120-sjres-5"""
    match = re.fullmatch(rf"(\d+)-({'|'.join(BILL_TYPES)})-(\d+)", name.lower())
    if match is None:
        raise argparse.ArgumentTypeError(f"{name} doesn't look like 119-hr-1")
    return (int(match[1]), *BILL_TYPES[match[2]], int(match[3]))


def find_versions(
    session: "SessionType",
    *,
    outdated: bool = False,
    bill: Optional[tuple] = None,
    limit: Optional[int] = None,
) -> List[int]:
    """Ids of the bill versions to parse, newest first"""
    query = select(LegislationVersion.legislation_version_id).order_by(
        LegislationVersion.legislation_version_id.desc()
    )
    if bill:
        congress, chamber, kind, number = bill
        query = (
            query.join(
                Legislation,
                Legislation.legislation_id == LegislationVersion.legislation_id,
            )
            .join(Congress, Congress.congress_id == Legislation.congress_id)
            .where(
                Congress.session_number == congress,
                Legislation.chamber == chamber,
                Legislation.legislation_type == kind,
                Legislation.number == number,
            )
        )
    elif outdated:
        query = query.where(
            or_(
                LegislationVersion.parser_version.is_(None),
                LegislationVersion.parser_version < PARSER_VERSION,
            )
        )
    else:
        # Bills from before parser_version was stored only have the actions
        query = query.where(
            LegislationVersion.parser_version.is_(None),
            ~select(LegislationActionParse.legislation_action_parse_id)
            .where(
                LegislationActionParse.legislation_version_id
                == LegislationVersion.legislation_version_id
            )
            .exists(),
        )
    return list(session.execute(query.limit(limit)).scalars())


def count_failures(session: "SessionType") -> Counter:
    """How many amendments could not be applied, by reason"""
    query = select(LegislationActionParse.failures).where(
        LegislationActionParse.failures.isnot(None)
    )
    return Counter(
        x["reason"] for failures in session.execute(query).scalars() for x in failures
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Parses the amendments in bills")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--outdated", action="store_true", help="Replace older results")
    group.add_argument("--bill", type=parse_bill_name, help="Only this one: 119-hr-1")
    group.add_argument("--report", action="store_true", help="Count failures by reason")
    parser.add_argument("--limit", type=int, help="The most versions to parse")
    parser.add_argument("--dry-run", action="store_true", help="Don't change anything")
    args = parser.parse_args()

    session = Session()
    if args.report:
        for reason, count in count_failures(session).most_common():
            print(f"{count:8} {reason}")
        errors = select(func.count()).where(LegislationVersion.parse_error.isnot(None))
        print(f"{session.execute(errors).scalar():8} bills that could not be parsed")
        return
    ids = find_versions(
        session, outdated=args.outdated, bill=args.bill, limit=args.limit
    )
    session.close()
    print(f"Found {len(ids)} versions to parse")
    if args.dry_run or not ids:
        return
    update_release = bool(args.outdated or args.bill)
    results = Parallel(n_jobs=THREADS, verbose=5)(
        delayed(parse_version)(x, update_release) for x in ids
    )
    print(f"Parsed {sum(results)}, failed {len(results) - sum(results)}")


if __name__ == "__main__":
    main()
