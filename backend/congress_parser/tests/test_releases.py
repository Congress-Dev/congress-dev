"""Tests for the US Code release importer"""

import os
import zipfile
from datetime import date, datetime

import pytest

from congress_db.models import (
    USCChapter,
    USCContent,
    USCNote,
    USCRelease,
    USCSection,
    Version,
)
from congress_db.releases import get_latest_release
from congress_parser.importers import releases
from congress_parser.importers.releases import ReleasePoint

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "usc_title_sample.xml")
BAD_TITLE = b"<uscDoc><title><mystery>Text</mystery></title></uscDoc>"
NEW = ReleasePoint.parse("119-162not155")
OLD = ReleasePoint.parse("119-154")
CURRENT = """<p>current through Public Law 119-162 (December 17, 2026)</p>
    All files are current through Public Law 119-162 (December 17, 2026), except for
    Public Law 119-155. <a href="download/releasepoints/us/pl/119/162not155/xml_uscAll@119-162not155.zip">
"""
PAGES = {
    releases.CURRENT_PAGE: CURRENT,
    releases.PRIOR_PAGE: '<a href="download/119-170not160not161.html">A</a>'
    '<a href="download/119-154.html">B</a><a href="about.html">C</a>',
    OLD.page: "current through Public Law 119-162 (December 17, 2026) "
    "All files are current through Public Law 119-154 (December 2, 2026).",
}


@pytest.fixture
def pages(monkeypatch):
    pages = dict(PAGES)
    monkeypatch.setattr(releases, "fetch", pages.__getitem__)
    return pages


def test_release_point():
    assert NEW.title == "Public Law 119-162, except 119-155"
    assert NEW.url == (
        "https://uscode.house.gov/download/releasepoints/us/pl/119/162not155/"
        "xml_uscAll@119-162not155.zip"
    )
    assert str(ReleasePoint.parse("119-170not160not161")) == "119-170not160not161"
    with pytest.raises(ValueError):
        ReleasePoint.parse("latest")


def test_list_is_oldest_first(pages):
    names = [str(x) for x in releases.list_releases()]
    assert names[:4] == ["119-73not60", "119-73", "119-83", "119-84"]
    assert names[-2:] == ["119-162not155", "119-170not160not161"]
    assert len(names) == len(set(names))


def test_changed_page_is_an_error(pages):
    pages[releases.PRIOR_PAGE] = "<p>Moved</p>"
    with pytest.raises(RuntimeError, match="lists no releases"):
        releases.list_releases()


def test_release_date(pages):
    assert releases.get_release_date(NEW) == date(2026, 12, 17)
    assert releases.get_release_date(OLD) == date(2026, 12, 2)


@pytest.fixture
def archive(session, tmp_path, monkeypatch, pages):
    """Imports within this process, from archives that write() makes"""
    monkeypatch.setenv("USC_ARCHIVE_DIR", str(tmp_path))
    monkeypatch.setattr(releases, "Session", lambda: session)
    monkeypatch.setattr(
        releases,
        "Parallel",
        lambda **kwargs: lambda jobs: [f(*args, **kw) for f, args, kw in jobs],
    )

    def write(point, **titles):
        with zipfile.ZipFile(tmp_path / point.file_name, "w") as zip_file:
            zip_file.write(FIXTURE, "usc42.xml")
            for name, xml in titles.items():
                zip_file.writestr(f"{name}.xml", xml)

    write(NEW)
    write(OLD)
    return write


def test_import(session, archive):
    releases.import_release(NEW)
    release = session.query(USCRelease).one()
    assert release.release_point == "119-162not155"
    assert (release.congress, release.law_number) == (119, 162)
    assert release.completed_at and release.parser_version

    chapter = session.query(USCChapter).one()
    assert (chapter.short_title, chapter.version_id) == ("42", release.version_id)
    sections = {x.usc_ident: x for x in session.query(USCSection)}
    parent = sections["/us/usc/t42/s1395"].parent_id
    assert parent == sections["/us/usc/t42/ch7/schXVIII"].usc_section_id
    assert all(x.content_hash and x.occurrence == 1 for x in sections.values())

    content = {x.usc_ident: x for x in session.query(USCContent)}
    child = content["/us/usc/t42/s1395/b/2"]
    assert child.content_str == "an individual who is enrolled under part B."
    assert child.parent_id == content["/us/usc/t42/s1395/b"].usc_content_id
    assert child.order_number == 1
    section_id = sections["/us/usc/t42/s1395"].usc_section_id
    assert child.usc_section_id == section_id

    # It's complete, so nothing happens the second time
    releases.import_release(NEW)
    assert session.query(USCChapter).one() is chapter


def test_older_release_is_not_the_latest(session, archive):
    releases.import_release(NEW)
    releases.import_release(OLD)
    assert get_latest_release(session).release_point == str(NEW)
    first, second = [
        {
            x.usc_ident: x.content_hash
            for x in session.query(USCSection).filter_by(version_id=y.version_id)
        }
        for y in session.query(USCRelease)
    ]
    assert first == second


def test_latest_needs_a_completed_release(session):
    session.add(USCRelease(release_point="119-1", congress=119, law_number=1))
    session.flush()
    with pytest.raises(RuntimeError, match="No US Code release"):
        get_latest_release(session)
    # Imported before the law was stored, with the day of the import as its date
    session.add(
        USCRelease(effective_date=date(2027, 1, 1), completed_at=datetime.now())
    )
    session.flush()
    assert get_latest_release(session).release_point is None
    for name in ["119-73not60", "119-73"]:
        point = ReleasePoint.parse(name)
        session.add(
            USCRelease(
                release_point=name,
                congress=point.congress,
                law_number=point.law_number,
                effective_date=date(2026, 1, 23),
                completed_at=datetime.now(),
            )
        )
    session.flush()
    assert get_latest_release(session).release_point == "119-73"


def test_failed_title_is_repeated(session, archive):
    archive(NEW, usc05A=BAD_TITLE)
    with pytest.raises(RuntimeError, match="1 of 2 titles failed(.|\n)*mystery"):
        releases.import_release(NEW)
    release = session.query(USCRelease).one()
    assert release.completed_at is None

    archive(NEW)
    releases.import_release(NEW)
    assert session.query(USCRelease).one().completed_at
    assert session.query(USCChapter).count() == 1


def test_notes_are_stored(session, archive):
    archive(
        NEW,
        usc01=b"""<uscDoc><title identifier="/us/usc/t1"><num value="1"/><heading>H</heading>
        <note topic="enacting"><p>Of the title</p></note>
        <section identifier="/us/usc/t1/s1" id="s"><num value="1">1.</num>
        <heading>Words</heading><content>Text.</content>
        <sourceCredit>(1947)</sourceCredit></section></title></uscDoc>""",
    )
    releases.import_release(NEW)
    notes = session.query(USCNote).order_by(USCNote.usc_note_id).all()
    assert [(x.note_type, x.content_str) for x in notes] == [
        ("enacting", "Of the title"),
        ("sourceCredit", "(1947)"),
    ]
    section = session.query(USCSection).filter_by(usc_ident="/us/usc/t1/s1").one()
    assert [x.usc_section_id for x in notes] == [None, section.usc_section_id]


def test_replace(session, archive):
    releases.import_release(NEW)
    release = session.query(USCRelease).one()
    ids = {x.usc_section_id for x in session.query(USCSection)}
    releases.import_release(NEW, replace=True)
    assert session.query(USCRelease).one() is release and release.completed_at
    assert ids.isdisjoint(x.usc_section_id for x in session.query(USCSection))

    session.add(Version(base_id=release.version_id))
    session.commit()
    with pytest.raises(RuntimeError, match="1 bill versions are compared with it"):
        releases.import_release(NEW, replace=True)
    session.rollback()
    assert session.query(USCRelease).one().completed_at


def test_add_links_to_an_older_import(session, archive):
    xml = (
        b'<uscDoc><title identifier="/us/usc/t2"><section identifier="/us/usc/t2/s1">'
        b'<num value="1">1.</num><content>See <ref href="/us/usc/t2/s2">section 254b '
        b"of this title</ref>.</content></section></title></uscDoc>"
    )
    archive(NEW, usc02=xml)
    releases.import_release(NEW)
    release = session.query(USCRelease).one()
    query = session.query(USCContent).filter_by(usc_ident="/us/usc/t2/s1")
    content = query.one()
    imported = (content.content_str, content.links)
    # As parser version 1 left it
    content.content_str, content.links = "See section 254 of this title.", None
    release.parser_version = 1
    session.commit()
    assert releases.releases_without_links() == [NEW]

    releases.add_release_links(NEW)
    content = query.one()
    session.refresh(content)
    assert (content.content_str, content.links) == imported
    assert content.links
    assert release.parser_version == 2
    assert releases.releases_without_links() == []
