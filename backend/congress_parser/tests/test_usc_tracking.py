"""Tests for finding the bills that change a tracked path of the US Code"""

import asyncio

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from congress_db.models import USCContent
from congress_db.usc_idents import is_at_or_below

SECTION = "/us/usc/t42/s1395"
INSIDE = [SECTION, f"{SECTION}/a", f"{SECTION}/a/1", f"{SECTION}/ab"]
# Other sections with a number that starts the same
OUTSIDE = [f"{SECTION}a", f"{SECTION}ww/d", "/us/usc/t42/s139", "/us/usc/t4/s1395"]


def get_parameters(*idents):
    query = select(USCContent).where(is_at_or_below(USCContent.usc_ident, idents))
    return list(query.compile(dialect=postgresql.dialect()).params.values())


def test_patterns():
    assert get_parameters(SECTION) == [SECTION, f"{SECTION}/%"]
    # Tracked with a wildcard, from when only exact paths matched
    assert get_parameters(f"{SECTION}/%") == [SECTION, f"{SECTION}/%"]
    assert get_parameters("/us/usc/t42/s1_5") == [
        "/us/usc/t42/s1\\_5",
        "/us/usc/t42/s1\\_5/%",
    ]


@pytest.mark.parametrize("idents", [[], [None], [""], ["/%"]])
def test_no_paths_match_nothing(idents):
    condition = is_at_or_below(USCContent.usc_ident, idents)
    assert str(condition.compile(dialect=postgresql.dialect())) == "false"


@pytest.mark.parametrize(
    "tracked, expected",
    [
        ([SECTION], INSIDE),
        ([f"{SECTION}/%"], INSIDE),
        ([SECTION.upper()], INSIDE),
        ([f"{SECTION}/a"], [f"{SECTION}/a", f"{SECTION}/a/1"]),
        ([f"{SECTION}/a/1", f"{SECTION}a"], [f"{SECTION}/a/1", f"{SECTION}a"]),
        ([], []),
    ],
)
def test_finds_content_at_or_below_a_path(session, tracked, expected):
    session.add_all(USCContent(usc_ident=x) for x in INSIDE + OUTSIDE)
    session.flush()
    query = select(USCContent.usc_ident).where(
        is_at_or_below(USCContent.usc_ident, tracked)
    )
    assert sorted(session.execute(query).scalars()) == sorted(expected)


def test_folder_without_paths_has_no_bills(monkeypatch):
    user = pytest.importorskip("congress_fastapi.handlers.user")

    class EmptyDatabase:
        queries = 0

        async def fetch_all(self, query):
            self.queries += 1
            return []

    database = EmptyDatabase()

    async def get_database():
        return database

    monkeypatch.setattr(user, "get_database", get_database)
    result = asyncio.run(user.handle_get_usc_tracking_results("someone", 1))
    assert result == {"legislation": []}
    # It didn't look for bills
    assert database.queries == 1
