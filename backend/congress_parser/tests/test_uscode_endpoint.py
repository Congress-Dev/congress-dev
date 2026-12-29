"""Tests for GET /uscode/{title}/{section} of the FastAPI app"""

import asyncio
from datetime import datetime

import httpx
import pytest
from databases import Database

from congress_db.models import (
    USCChapter,
    USCContent,
    USCRelease,
    USCSection,
    Version,
)
from congress_parser.prompt_runners.utils import (
    get_usc_content_by_parent_and_id,
    print_clause,
)
from congress_parser.tests.conftest import DATABASE_URL


class Row:
    """Like the rows of the async database, which have None for unknown attributes"""

    def __init__(self, **values):
        self.values = values

    def __getattr__(self, name):
        return self.values.get(name)


def test_print_clause_of_database_rows():
    rows = [
        Row(usc_content_id=1, section_display="§ 1.", heading="Words"),
        Row(usc_content_id=2, parent_id=1, section_display="(a)", content_str="One."),
        Row(usc_content_id=3, parent_id=2, section_display="(1)", content_str="Two."),
    ]
    by_parent, by_id = get_usc_content_by_parent_and_id(rows)
    assert print_clause(by_id, by_parent, 1) == "§ 1. Words\n\t(a) One.\n\t\t(1) Two."


def add_release(session, law_number, text, completed=True):
    version = Version()
    session.add(version)
    session.flush()
    common = {"version_id": version.version_id}
    release = USCRelease(
        congress=119,
        law_number=law_number,
        completed_at=datetime.now() if completed else None,
        **common,
    )
    session.add(release)
    session.flush()
    chapter = USCChapter(
        short_title="15", usc_release_id=release.usc_release_id, **common
    )
    session.add(chapter)
    session.flush()
    for name in ["80a-22", "80a-22a"]:
        ident = f"/us/usc/t15/s{name}"
        section = USCSection(
            usc_ident=ident, usc_chapter_id=chapter.usc_chapter_id, **common
        )
        session.add(section)
        session.flush()
        common_content = {"usc_section_id": section.usc_section_id, **common}
        parent = USCContent(
            usc_ident=ident,
            section_display=f"§ {name}.",
            heading="Securities",
            **common_content,
        )
        session.add(parent)
        session.flush()
        session.add(
            USCContent(
                usc_ident=f"{ident}/a",
                parent_id=parent.usc_content_id,
                section_display="(a)",
                content_str=text,
                **common_content,
            )
        )
    session.commit()


@pytest.fixture
def get(session, monkeypatch):
    """Requests a path from the app, connected to the temporary schema of the session"""
    # Not at the top, because chromadb can't be imported where sqlite is too old, such as
    # on the CI runner. The other test here doesn't need it.
    from congress_fastapi.app import app
    from congress_fastapi.handlers import uscode

    schema = session.execute("SELECT current_schema()").scalar()

    async def request(path):
        settings = {"search_path": schema}
        async with Database(DATABASE_URL, server_settings=settings) as database:

            async def get_database():
                return database

            monkeypatch.setattr(uscode, "get_database", get_database)
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                return await client.get(path)

    return lambda path: asyncio.run(request(path))


def test_section_of_the_latest_completed_release(session, get):
    add_release(session, 154, "New.")
    # Neither of these may be used, though they were added later
    add_release(session, 73, "Old.")
    add_release(session, 162, "Incomplete.", completed=False)

    # People don't always use the same case as the US Code
    for name in ["80a-22", "80A-22"]:
        response = get(f"/uscode/15/{name}")
        assert response.status_code == 200
        assert response.json() == "§ 80a-22. Securities\n\t(a) New."


def test_content_that_a_bill_adds_is_left_out(session, get):
    add_release(session, 154, "New.")
    bill = Version()
    session.add(bill)
    session.flush()
    parent = session.query(USCContent).filter_by(usc_ident="/us/usc/t15/s80a-22").one()
    session.add(
        USCContent(
            usc_ident="/us/usc/t15/s80a-22/b",
            parent_id=parent.usc_content_id,
            usc_section_id=parent.usc_section_id,
            version_id=bill.version_id,
            content_str="Proposed.",
        )
    )
    session.commit()
    response = get("/uscode/15/80a-22")
    assert response.json() == "§ 80a-22. Securities\n\t(a) New."


def test_unknown_section(session, get):
    response = get("/uscode/15/1")
    assert response.status_code == 404
    assert response.json() == {"detail": "No US Code release has been imported"}

    add_release(session, 154, "New.")
    response = get("/uscode/15/1")
    assert response.status_code == 404
    assert response.json() == {"detail": "US Code section not found"}
