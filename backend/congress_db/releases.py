"""
Finds the US Code release to use when none is asked for.

Don't sort by created_at or usc_release_id instead: older releases are imported after
newer ones, and a release that is still being imported is already in the table.
"""

from datetime import date
from typing import Optional

from sqlalchemy import func, select

from congress_db.models import LegislationVersion, USCRelease

# The parser version that started to read the links of the official XML
LINKS_VERSION = 2

LATEST_FIRST = [
    # Releases from before these columns were added may not have them
    USCRelease.congress.desc().nullslast(),
    USCRelease.law_number.desc().nullslast(),
    USCRelease.effective_date.desc().nullslast(),
    # 119-73 is more complete than 119-73not60
    func.length(USCRelease.release_point),
    USCRelease.usc_release_id.desc(),
]


def latest_release_query():
    return (
        select(USCRelease)
        .where(USCRelease.completed_at.isnot(None))
        .order_by(*LATEST_FIRST)
        .limit(1)
    )


def get_release_for(session, day: Optional[date]) -> USCRelease:
    """
    The US Code as it was on a date, for comparing a bill of that date. Older bills than
    the first release get that one, and without a date it's the latest.
    """
    if day is not None:
        completed = select(USCRelease).where(USCRelease.completed_at.isnot(None))
        for query in [
            completed.where(USCRelease.effective_date <= day).order_by(*LATEST_FIRST),
            completed.where(USCRelease.effective_date.isnot(None)).order_by(
                USCRelease.effective_date, USCRelease.usc_release_id
            ),
        ]:
            release = session.execute(query.limit(1)).scalars().first()
            if release is not None:
                return release
    return get_latest_release(session)


def find_bill_date(session, legislation_version) -> Optional[date]:
    """
    The date to compare a version of a bill with the US Code of. Enrolled bills and some
    others have no date of their own. The latest release may already include them, so
    this takes the date of the bill's other versions, or else that of the import.
    """
    if legislation_version.effective_date is not None:
        return legislation_version.effective_date
    other_date = session.execute(
        select(func.max(LegislationVersion.effective_date)).where(
            LegislationVersion.legislation_id == legislation_version.legislation_id
        )
    ).scalar()
    if other_date is not None:
        return other_date
    created_at = legislation_version.created_at
    return created_at.date() if created_at is not None else None


def get_latest_release(session) -> USCRelease:
    release = session.execute(latest_release_query()).scalars().first()
    if release is None:
        raise RuntimeError(
            "No US Code release has been imported yet. Run "
            "python3 -m congress_parser.importers.releases first"
        )
    return release
