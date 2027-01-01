"""
Finds out in which version of a bill each of its sections first appeared.

    python3 -m congress_parser.importers.sections              # Bills with new versions
    python3 -m congress_parser.importers.sections --bill 119-hr-1  # And show the result
    python3 -m congress_parser.importers.sections --dry-run

Bills with one version have nothing to compare. All versions of a bill are done again when
it gets a new one, or after MATCHER_VERSION was increased.

PARSE_THREADS is the number of bills to do at the same time.
"""

import argparse
import os
from typing import List

from joblib import Parallel, delayed
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import aliased

from congress_db.models import (
    Congress,
    Legislation,
    LegislationContent,
    LegislationSectionMatch,
    LegislationVersion,
)
from congress_db.session import Session
from congress_parser.importers.actions import parse_bill_name
from congress_parser.sections import MATCHER_VERSION, match_one, version_order

THREADS = int(os.environ.get("PARSE_THREADS", -4))


def find_bills(session) -> List[int]:
    """Bills with more than one version, if any of them wasn't matched yet"""
    outdated = or_(
        LegislationVersion.matcher_version.is_(None),
        LegislationVersion.matcher_version < MATCHER_VERSION,
    )
    return list(
        session.execute(
            select(LegislationVersion.legislation_id)
            .where(LegislationVersion.completed_at.isnot(None))
            .group_by(LegislationVersion.legislation_id)
            .having(and_(func.count() > 1, func.bool_or(outdated)))
            .order_by(LegislationVersion.legislation_id.desc())
        ).scalars()
    )


def show(legislation_id: int, session) -> None:
    versions = {
        x.legislation_version_id: x
        for x in session.query(LegislationVersion).filter_by(
            legislation_id=legislation_id
        )
    }
    first = aliased(LegislationContent)
    for version in sorted(versions.values(), key=version_order):
        print(f"\n{version.legislation_version.value} {version.effective_date or ''}")
        rows = (
            session.query(LegislationSectionMatch, LegislationContent, first)
            .join(
                LegislationContent,
                LegislationContent.legislation_content_id
                == LegislationSectionMatch.legislation_content_id,
            )
            .join(
                first,
                first.legislation_content_id
                == LegislationSectionMatch.first_content_id,
            )
            .filter(
                LegislationSectionMatch.legislation_version_id
                == version.legislation_version_id
            )
            .order_by(LegislationSectionMatch.legislation_content_id)
        )
        for match, content, origin in rows:
            since = versions[match.first_version_id].legislation_version.value
            share = "" if match.carried_over is None else f"{match.carried_over:.0%}"
            print(
                f"  {since:4} {share:>4} {match.method or 'new':7} "
                f"{content.section_display or ''} {content.heading or ''}"
                f"  <- {origin.section_display or ''}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Matches sections between versions")
    parser.add_argument("--bill", type=parse_bill_name, help="Only this one: 119-hr-1")
    parser.add_argument("--dry-run", action="store_true", help="Don't change anything")
    args = parser.parse_args()

    session = Session()
    if args.bill:
        congress, chamber, kind, number = args.bill
        ids = list(
            session.execute(
                select(Legislation.legislation_id)
                .join(Congress, Congress.congress_id == Legislation.congress_id)
                .where(
                    Congress.session_number == congress,
                    Legislation.chamber == chamber,
                    Legislation.legislation_type == kind,
                    Legislation.number == number,
                )
            ).scalars()
        )
    else:
        ids = find_bills(session)
    session.close()
    print(f"Found {len(ids)} bills to match")
    if args.dry_run or not ids:
        return
    results = Parallel(n_jobs=THREADS, verbose=5)(delayed(match_one)(x) for x in ids)
    print(f"Matched {sum(results)}, failed {len(results) - sum(results)}")
    if args.bill:
        show(ids[0], session)


if __name__ == "__main__":
    main()
