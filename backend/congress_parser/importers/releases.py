"""
Imports US Code releases from uscode.house.gov.

The US Code is republished after most Public Laws. Each release point is a zip with an
XML file for every title, named after the last law in it: 119-162not155 has everything up
to Public Law 119-162, except for 119-155.

    python3 -m congress_parser.importers.releases --list
    python3 -m congress_parser.importers.releases --download-only
    python3 -m congress_parser.importers.releases --all
    python3 -m congress_parser.importers.releases --release 119-154 [--replace]

--all imports what isn't in the database yet, oldest first, so it can be repeated to
continue after a failure and to pick up new releases. Every release is imported in full.
Sections have hashes of their text, for comparing releases and for finding what is the
same in several of them. See uscode_parser.py for how the XML is read.

The archives are kept in USC_ARCHIVE_DIR ("usc" by default), because the site has removed
older ones before. With those, a release can always be imported again.
"""

import argparse
import os
import re
import sys
import traceback
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

import requests
from joblib import Parallel, delayed
from lxml import html
from sqlalchemy import func, text

from congress_db.models import (
    USCChapter,
    USCContent,
    USCContentDiff,
    USCNote,
    USCRelease,
    USCSection,
    Version,
)
from congress_db.session import Session, engine
from congress_parser.importers.uscode_parser import (
    PARSER_VERSION,
    Content,
    Note,
    Section,
    parse_title,
    to_ascii,
)
from congress_parser.utils.citation import resolve_citations

# The parser version that started to read links
LINKS_VERSION = 2

THREADS = int(os.environ.get("PARSE_THREADS", -1))
SITE = "https://uscode.house.gov"
CURRENT_PAGE = f"{SITE}/download.html"
PRIOR_PAGE = f"{SITE}/priorreleasepoints.html"

# Releases that could still be downloaded in December 2026, though not all were listed
KNOWN_RELEASES = """
    119-73not60 119-73 119-83 119-84 119-87 119-88 119-90 119-93 119-94 119-95 119-99
    119-100 119-102not101 119-102 119-103 119-108 119-110 119-111 119-117 119-118
    119-120 119-121 119-124 119-134 119-136 119-138 119-142 119-149 119-154
    119-162not155
""".split()

# Any number that is only used for this
IMPORT_LOCK = 30119


@dataclass(frozen=True)
class ReleasePoint:
    congress: int
    law_number: int
    excluded: Tuple[str, ...] = ()

    @classmethod
    def parse(cls, name: str) -> "ReleasePoint":
        match = re.fullmatch(r"(\d+)-(\d+)((?:not\d+)*)", name)
        if match is None:
            raise ValueError(f"{name} is not a release point, such as 119-162not155")
        return cls(
            int(match[1]), int(match[2]), tuple(re.findall(r"not(\d+)", match[3]))
        )

    def __str__(self) -> str:
        excluded = "".join(f"not{x}" for x in self.excluded)
        return f"{self.congress}-{self.law_number}{excluded}"

    @property
    def order(self) -> tuple:
        # Oldest first. 119-73not60 is before 119-73, which has more in it.
        return self.congress, self.law_number, -len(str(self))

    @property
    def title(self) -> str:
        title = f"Public Law {self.congress}-{self.law_number}"
        if self.excluded:
            laws = ", ".join(f"{self.congress}-{x}" for x in self.excluded)
            title += f", except {laws}"
        return title

    @property
    def file_name(self) -> str:
        return f"xml_uscAll@{self}.zip"

    @property
    def url(self) -> str:
        folder = str(self).replace("-", "/", 1)
        return f"{SITE}/download/releasepoints/us/pl/{folder}/{self.file_name}"

    @property
    def page(self) -> str:
        return f"{SITE}/download/{self}.html"


def fetch(url: str) -> str:
    response = requests.get(url, timeout=60)
    if response.status_code != 200:
        raise RuntimeError(f"{url} returned {response.status_code}")
    return response.content.decode("utf-8", "replace")


def find_current(page: str) -> ReleasePoint:
    match = re.search(r"xml_uscAll@([\dnot-]+)\.zip", page)
    if match is None:
        raise RuntimeError(f"{CURRENT_PAGE} has no link to the current release")
    return ReleasePoint.parse(match[1])


def list_releases() -> List[ReleasePoint]:
    """Every release that is known, oldest first"""
    found = {ReleasePoint.parse(x) for x in KNOWN_RELEASES}
    found.add(find_current(fetch(CURRENT_PAGE)))
    links = html.fromstring(fetch(PRIOR_PAGE)).xpath("//a/@href")
    names = [re.search(r"download/(\d+-\d+(?:not\d+)*)\.html$", x) for x in links]
    prior = {ReleasePoint.parse(x[1]) for x in names if x}
    if not prior:
        # Otherwise new releases would be missed without anyone noticing
        raise RuntimeError(f"{PRIOR_PAGE} lists no releases, it may have changed")
    return sorted(found | prior, key=lambda x: x.order)


def get_release_date(release: ReleasePoint) -> date:
    page = fetch(CURRENT_PAGE)
    if find_current(page) != release:
        page = fetch(release.page)
    # The top of every page has the date of the current release, but not in these words
    match = re.search(
        r"All files are current through Public Law [^(<]*\((\w+ \d+, \d+)\)", page
    )
    if match is None:
        raise RuntimeError(f"Could not find the date of release {release}")
    return datetime.strptime(match[1], "%B %d, %Y").date()


def download_release(release: ReleasePoint) -> str:
    """Returns the path of the archive, which is only downloaded if it isn't there"""
    folder = os.environ.get("USC_ARCHIVE_DIR", "usc")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, release.file_name)
    if os.path.exists(path):
        return path
    print(f"Downloading {release.url}")
    # Another process may be downloading the same one
    partial = f"{path}.{os.getpid()}.part"
    with requests.get(release.url, stream=True, timeout=60) as response:
        if response.status_code != 200:
            raise RuntimeError(f"{release.url} returned {response.status_code}")
        with open(partial, "wb") as file:
            for chunk in response.iter_content(1 << 20):
                file.write(chunk)
    with zipfile.ZipFile(partial) as zip_file:
        broken = zip_file.testzip()
    if broken:
        raise RuntimeError(f"{broken} in {release.url} is damaged")
    os.replace(partial, path)
    return path


def reserve_ids(session, column, count: int) -> List[int]:
    """Takes ids from the column's sequence, to refer to rows before inserting them"""
    sequence = f"{column.table.name}_{column.name}_seq"
    query = text("SELECT nextval(:sequence) FROM generate_series(1, :count)")
    return list(session.execute(query, {"sequence": sequence, "count": count}).scalars())


def make_content_rows(
    content: Content, title_number: str, common: dict, order: int, rows: List[dict]
) -> None:
    """Adds rows in document order. Until they have ids, parent_id is an index."""
    index = len(rows)
    rows.append(
        {
            **common,
            "content_type": content.tag,
            "usc_guid": content.guid,
            "usc_ident": content.ident,
            "number": content.number,
            "section_display": content.display,
            "heading": content.heading,
            "content_str": resolve_citations(content.text, title_number),
            "links": content.links or None,
            "order_number": order,
        }
    )
    for child_order, child in enumerate(content.children):
        make_content_rows(
            child, title_number, {**common, "parent_id": index}, child_order, rows
        )


def make_note_rows(notes: List[Note], common: dict) -> List[dict]:
    return [
        {
            **common,
            "order_number": order,
            "note_type": note.note_type,
            "heading": note.heading,
            "content_str": note.text,
            "links": note.links or None,
        }
        for order, note in enumerate(notes)
    ]


def import_title(xml: bytes, title_number: str, release: Dict[str, int]) -> None:
    """
    Stores a title in one transaction, unless it is already there.

    Args:
        xml: Content of the file
        title_number: As in the name of the file, such as 42 or 05A
        release: usc_release_id and version_id
    """
    session = Session()
    version = {"version_id": release["version_id"]}
    existing = session.query(USCChapter).filter_by(short_title=title_number, **version)
    if existing.first():
        print(f"Title {title_number} is already imported")
        return

    title = parse_title(xml)
    chapter = USCChapter(
        short_title=title_number,
        long_title=title.name,
        document="usc",
        usc_release_id=release["usc_release_id"],
        **version,
    )
    session.add(chapter)
    session.flush()
    common = {**version, "usc_chapter_id": chapter.usc_chapter_id}

    sections = list(title.walk())
    ids = reserve_ids(session, USCSection.__table__.c.usc_section_id, len(sections))
    id_of = {id(x): y for x, y in zip(sections, ids)}
    parent_of = {id(y): id_of[id(x)] for x in sections for y in x.children}
    section_rows = []
    content_rows: List[dict] = []
    note_rows = make_note_rows(title.notes, {**common, "usc_section_id": None})
    for section in sections:
        section_id = id_of[id(section)]
        section_rows.append(
            make_section_row(section, section_id, parent_of.get(id(section)), common)
        )
        if section.content:
            content_common = {**version, "usc_section_id": section_id, "parent_id": None}
            make_content_rows(
                section.content, title_number, content_common, 0, content_rows
            )
        note_rows += make_note_rows(
            section.notes, {**common, "usc_section_id": section_id}
        )

    ids = reserve_ids(session, USCContent.__table__.c.usc_content_id, len(content_rows))
    for row, content_id in zip(content_rows, ids):
        row["usc_content_id"] = content_id
        if row["parent_id"] is not None:
            row["parent_id"] = ids[row["parent_id"]]
        row["content_str"] = to_ascii(row["content_str"])

    session.bulk_insert_mappings(USCSection, section_rows)
    session.bulk_insert_mappings(USCContent, content_rows)
    session.bulk_insert_mappings(USCNote, note_rows)
    session.commit()


def make_section_row(
    section: Section, section_id: int, parent_id: Optional[int], common: dict
) -> dict:
    return {
        **common,
        "usc_section_id": section_id,
        "parent_id": parent_id,
        "usc_guid": section.guid,
        "usc_ident": section.ident,
        "number": section.number,
        "section_display": section.display,
        "heading": section.heading,
        "content_type": section.tag,
        "content_hash": section.content_hash,
        "notes_hash": section.notes_hash,
        "occurrence": section.occurrence,
    }


def try_import_title(path: str, name: str, release: Dict[str, int]) -> Optional[str]:
    """Runs in a worker process. Returns what went wrong, if anything."""
    try:
        with zipfile.ZipFile(path) as zip_file:
            xml = zip_file.read(name)
        import_title(xml, get_title_number(name), release)
    except Exception:
        Session().rollback()
        return f"{name}: {traceback.format_exc()}"
    return None


def get_title_number(name: str) -> str:
    return os.path.basename(name).split(".")[0].replace("usc", "")


def add_title_links(xml: bytes, title_number: str, version_id: int) -> None:
    """
    Sets the links of a title that was imported by the parser before it read them, and
    restores the letters that section numbers lost then, such as the b of 254b.
    """
    session = Session()
    chapter = (
        session.query(USCChapter)
        .filter_by(short_title=title_number, version_id=version_id)
        .one()
    )
    title = parse_title(xml)
    sections = (
        session.query(USCSection.usc_section_id, USCSection.usc_ident)
        .filter_by(usc_chapter_id=chapter.usc_chapter_id, version_id=version_id)
        .order_by(USCSection.usc_section_id)
        .all()
    )
    parsed = list(title.walk())
    if [x.usc_ident for x in sections] != [x.ident for x in parsed]:
        raise ValueError("The sections don't match those that were imported")

    content_ids = defaultdict(list)
    query = (
        session.query(
            USCContent.usc_content_id, USCContent.usc_section_id, USCContent.usc_ident
        )
        .join(USCSection, USCSection.usc_section_id == USCContent.usc_section_id)
        .filter(
            USCSection.usc_chapter_id == chapter.usc_chapter_id,
            USCContent.version_id == version_id,
        )
        .order_by(USCContent.usc_content_id)
    )
    for row in query:
        content_ids[row.usc_section_id].append((row.usc_content_id, row.usc_ident))
    # A bill's changes were worked out from this text, so it has to stay as it was
    changed_by_bills = {
        x
        for x, in session.query(USCContentDiff.usc_content_id).filter_by(
            usc_chapter_id=chapter.usc_chapter_id
        )
    }
    note_ids = defaultdict(list)
    query = (
        session.query(USCNote.usc_note_id, USCNote.usc_section_id)
        .filter_by(usc_chapter_id=chapter.usc_chapter_id, version_id=version_id)
        .order_by(USCNote.order_number)
    )
    for row in query:
        note_ids[row.usc_section_id].append(row.usc_note_id)

    content_updates = []
    note_updates = []

    def add_notes(notes: List[Note], section_id: Optional[int]) -> None:
        stored = note_ids[section_id]
        if len(stored) != len(notes):
            raise ValueError("The notes don't match those that were imported")
        note_updates.extend(
            {"usc_note_id": x, "links": y.links}
            for x, y in zip(stored, notes)
            if y.links
        )

    add_notes(title.notes, None)
    for row, section in zip(sections, parsed):
        add_notes(section.notes, row.usc_section_id)
        rows: List[dict] = []
        if section.content:
            make_content_rows(section.content, title_number, {}, 0, rows)
        stored = content_ids[row.usc_section_id]
        if [x[1] for x in stored] != [x["usc_ident"] for x in rows]:
            raise ValueError(f"The content of {section.ident} doesn't match")
        content_updates.extend(
            {
                "usc_content_id": x[0],
                "content_str": to_ascii(y["content_str"]),
                "links": y["links"],
            }
            for x, y in zip(stored, rows)
            if x[0] not in changed_by_bills
        )
    session.bulk_update_mappings(USCContent, content_updates)
    session.bulk_update_mappings(USCNote, note_updates)
    session.commit()


def try_add_title_links(path: str, name: str, version_id: int) -> Optional[str]:
    """Runs in a worker process. Returns what went wrong, if anything."""
    try:
        with zipfile.ZipFile(path) as zip_file:
            xml = zip_file.read(name)
        add_title_links(xml, get_title_number(name), version_id)
    except Exception:
        Session().rollback()
        return f"{name}: {traceback.format_exc()}"
    return None


def get_xml_files(path: str) -> List[str]:
    with zipfile.ZipFile(path) as zip_file:
        files = [x for x in zip_file.infolist() if x.filename.endswith(".xml")]
    if not files:
        raise RuntimeError(f"{path} has no XML files")
    # The largest first, so that they aren't what is left at the end
    files.sort(key=lambda x: x.file_size, reverse=True)
    return [x.filename for x in files]


def add_release_links(point: ReleasePoint) -> None:
    """
    Upgrades a release that parser version 1 imported, without removing anything, so
    that it also works for releases that bills are compared with.
    """
    session = Session()
    release = session.query(USCRelease).filter_by(release_point=str(point)).one()
    path = download_release(point)
    version_id = release.version_id
    results = Parallel(n_jobs=THREADS, verbose=5, backend="loky")(
        delayed(try_add_title_links)(path, x, version_id) for x in get_xml_files(path)
    )
    errors = [x for x in results if x]
    if errors:
        raise RuntimeError(f"{len(errors)} titles failed\n" + "\n".join(errors))
    release.parser_version = LINKS_VERSION
    session.commit()
    print(f"Added the links of {point}")


def clear_release(session, release: USCRelease) -> None:
    """Removes the content of a release, so that it can be imported again"""
    bills = (
        session.query(func.count(Version.version_id))
        .filter(Version.base_id == release.version_id)
        .scalar()
    )
    if bills:
        raise RuntimeError(
            f"{release.short_title} can't be replaced, {bills} bill versions are "
            "compared with it and their changes would be lost"
        )
    release.completed_at = None
    for model in [USCNote, USCContent, USCSection, USCChapter]:
        session.query(model).filter(model.version_id == release.version_id).delete(
            synchronize_session=False
        )


def import_release(point: ReleasePoint, *, replace: bool = False) -> None:
    session = Session()
    release = session.query(USCRelease).filter_by(release_point=str(point)).first()
    if release is not None and release.completed_at and not replace:
        print(f"{point} is already imported")
        return

    path = download_release(point)
    if release is None:
        version = Version(base_id=None)
        session.add(version)
        session.flush()
        release = USCRelease(
            short_title=point.title,
            long_title="",
            release_point=str(point),
            congress=point.congress,
            law_number=point.law_number,
            effective_date=get_release_date(point),
            version_id=version.version_id,
        )
        session.add(release)
    else:
        print(f"Removing what was already imported of {point}")
        clear_release(session, release)
    release.parser_version = PARSER_VERSION
    session.commit()
    release_ids = release.to_dict()

    files = get_xml_files(path)
    results = Parallel(n_jobs=THREADS, verbose=5, backend="loky")(
        delayed(try_import_title)(path, x, release_ids) for x in files
    )
    errors = [x for x in results if x]
    if errors:
        raise RuntimeError(
            f"{len(errors)} of {len(files)} titles failed\n" + "\n".join(errors)
        )
    release.completed_at = func.now()
    session.commit()
    print(f"Imported {point}")


def releases_without_links() -> List[ReleasePoint]:
    query = Session().query(USCRelease.release_point)
    query = query.filter(
        USCRelease.completed_at.isnot(None),
        USCRelease.parser_version == LINKS_VERSION - 1,
    )
    return sorted((ReleasePoint.parse(x) for x, in query), key=lambda x: x.order)


def run(
    points: List[ReleasePoint], *, replace: bool = False, links_only: bool = False
) -> bool:
    """Imports the releases, and returns whether all of them succeeded"""
    with engine.connect() as connection:
        # Another import would take the release in progress for an interrupted one
        lock = connection.execute(
            text("SELECT pg_try_advisory_lock(:key)"), {"key": IMPORT_LOCK}
        )
        if not lock.scalar():
            print("Another import of releases is still running")
            return False
        failed = []
        for point in points:
            try:
                if links_only:
                    add_release_links(point)
                else:
                    import_release(point, replace=replace)
            except Exception as error:
                Session().rollback()
                print(f"{point} failed: {error}", file=sys.stderr)
                failed.append(str(point))
        connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": IMPORT_LOCK})
    if failed:
        print(f"Not imported: {', '.join(failed)}", file=sys.stderr)
    return not failed


def print_releases() -> None:
    session = Session()
    stored = {x.release_point: x for x in session.query(USCRelease)}
    for point in list_releases():
        release = stored.get(str(point))
        state = "not imported"
        if release is not None:
            state = "imported" if release.completed_at else "incomplete"
        print(f"{str(point):16} {state}")


def download_all(points: List[ReleasePoint]) -> bool:
    success = True
    for point in points:
        try:
            download_release(point)
        except Exception as error:
            print(f"{point} failed: {error}", file=sys.stderr)
            success = False
    return success


def main() -> None:
    parser = argparse.ArgumentParser(description="Imports releases of the US Code")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--list", action="store_true", help="show the releases and which are imported"
    )
    action.add_argument(
        "--download-only", action="store_true", help="only download every archive"
    )
    action.add_argument(
        "--all", action="store_true", help="import every release that isn't yet"
    )
    action.add_argument(
        "--add-links",
        action="store_true",
        help="add links to releases that were imported without them",
    )
    action.add_argument(
        "--release", nargs="+", type=ReleasePoint.parse, help="such as 119-162not155"
    )
    parser.add_argument(
        "--replace", action="store_true", help="import the --release again"
    )
    args = parser.parse_args()
    if args.replace and not args.release:
        parser.error("--replace needs --release")

    if args.list:
        print_releases()
    elif args.download_only:
        sys.exit(not download_all(list_releases()))
    elif args.add_links:
        sys.exit(not run(releases_without_links(), links_only=True))
    else:
        points = args.release or list_releases()
        sys.exit(not run(points, replace=args.replace))


if __name__ == "__main__":
    # Workers can only load try_import_title from an importable module, not __main__
    from congress_parser.importers import releases

    releases.main()
