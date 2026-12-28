"""Tests for the US Code release importer"""

import os
import zipfile
from types import SimpleNamespace

import pytest

from congress_db.models import USCChapter, USCContent, USCRelease, USCSection
from congress_parser.importers import releases

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "usc_title_sample.xml")
PAGE = b"""<html><body>
    <a href="releasepoints/us/pl/117/328/usc-rp@117-328.htm">Public Law 117-328 (12/21/2022)</a>
</body></html>"""


def test_files_are_sorted_by_title():
    names = ["10", "02", "05"]
    assert sorted(names, key=releases.get_number) == ["02", "05", "10"]


def test_missing_page_is_an_error(monkeypatch):
    monkeypatch.setattr(
        releases.requests, "get", lambda url, **kwargs: SimpleNamespace(status_code=404)
    )
    with pytest.raises(RuntimeError, match="--release-point"):
        releases.process_all_release_points()


@pytest.fixture
def archive(session, tmp_path, monkeypatch):
    """Serves the fixture as the archive, and imports it within this process"""
    path = tmp_path / "xml_uscAll@117-328.zip"
    with zipfile.ZipFile(path, "w") as zip_file:
        zip_file.write(FIXTURE, "usc42.xml")
    urls = []
    monkeypatch.setattr(releases, "Session", lambda: session)
    monkeypatch.setattr(
        releases, "download_path", lambda url: urls.append(url) or str(path)
    )
    monkeypatch.setattr(
        releases,
        "Parallel",
        lambda **kwargs: lambda jobs: [f(*args, **kw) for f, args, kw in jobs],
    )
    return urls


def check_import(session):
    release = session.query(USCRelease).one()
    chapter = session.query(USCChapter).one()
    assert (chapter.short_title, chapter.version_id) == ("42", release.version_id)
    assert session.query(USCSection).filter_by(content_type="section").count() == 3
    content = {x.usc_ident: x for x in session.query(USCContent)}
    child = content["/us/usc/t42/s1395/b/2"]
    assert child.content_str == "an individual who is enrolled under part B."
    assert child.parent_id == content["/us/usc/t42/s1395/b"].usc_content_id


def test_single_release(session, archive):
    releases.process_single_release_point("https://example.com/x.zip")
    check_import(session)


def test_all_releases(session, archive, monkeypatch):
    monkeypatch.setattr(
        releases.requests, "get", lambda url, **kwargs: SimpleNamespace(content=PAGE, status_code=200)
    )
    releases.process_all_release_points()
    check_import(session)
    assert archive == [
        "https://uscode.house.gov/download/releasepoints/us/pl/117/328/xml_uscAll@117-328.zip"
    ]
    # It's there now, so nothing happens the second time
    releases.process_all_release_points()
    check_import(session)
    assert len(archive) == 1


def test_section_in_wrapper_without_identifier(session, archive):
    xml = b"""<uscDoc><title identifier="/us/usc/t29"><num value="29"/><heading>LABOR</heading>
    <chapter identifier="/us/usc/t29/ch16" id="c"><num value="16">16</num><heading>H</heading>
    <level><num/><heading>General</heading>
    <section identifier="/us/usc/t29/s701" id="s"><num value="701">701.</num><heading>Findings</heading>
    <content>Text.</content></section></level></chapter></title></uscDoc>"""
    release = {"usc_release_id": None, "version_id": None}
    releases.import_title(xml, "29", None, release)
    sections = {x.usc_ident: x for x in session.query(USCSection)}
    parent_id = sections["/us/usc/t29/ch16"].usc_section_id
    assert sections["/us/usc/t29/s701"].parent_id == parent_id
    assert session.query(USCContent).one().content_str == "Text."
