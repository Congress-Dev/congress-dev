"""
Tests that use the session fixture only run when TEST_DATABASE_URL is set, for example:
    TEST_DATABASE_URL=postgresql://parser:parser@localhost:5432/test pytest congress_parser

Everything happens in a temporary schema that is dropped afterwards.
"""

import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from congress_db.models import Base

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

TABLES = """
    version congress legislation legislation_version legislation_content
    legislation_action_parse legislation_sponsorship legislator
    usc_release usc_chapter usc_section usc_content usc_content_diff usc_note
""".split()


@pytest.fixture
def session():
    if not DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    schema = f"test_{uuid.uuid4().hex}"
    admin = create_engine(DATABASE_URL)
    with admin.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    # Without "public" in the search path, only the temporary schema can be reached
    engine = create_engine(
        DATABASE_URL, connect_args={"options": f"-csearch_path={schema}"}
    )
    Base.metadata.create_all(
        engine, tables=[Base.metadata.tables[x] for x in TABLES], checkfirst=False
    )
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()
