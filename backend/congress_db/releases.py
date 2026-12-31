"""
Finds the US Code release to use when none is asked for.

Don't sort by created_at or usc_release_id instead: older releases are imported after
newer ones, and a release that is still being imported is already in the table.
"""

from sqlalchemy import func, select

from congress_db.models import USCRelease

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


def get_release_for(session, date) -> USCRelease:
    """
    The US Code as it was on a date, for comparing a bill of that date. Older bills than
    the first release get that one, and without a date it's the latest.
    """
    if date is not None:
        completed = select(USCRelease).where(USCRelease.completed_at.isnot(None))
        for query in [
            completed.where(USCRelease.effective_date <= date).order_by(*LATEST_FIRST),
            completed.where(USCRelease.effective_date.isnot(None)).order_by(
                USCRelease.effective_date, USCRelease.usc_release_id
            ),
        ]:
            release = session.execute(query.limit(1)).scalars().first()
            if release is not None:
                return release
    return get_latest_release(session)


def get_latest_release(session) -> USCRelease:
    release = session.execute(latest_release_query()).scalars().first()
    if release is None:
        raise RuntimeError(
            "No US Code release has been imported yet. Run "
            "python3 -m congress_parser.importers.releases first"
        )
    return release
