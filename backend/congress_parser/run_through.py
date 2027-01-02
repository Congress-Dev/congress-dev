"""
Bill XML parsing and ingestion pipeline.

This module is the primary entry point for parsing Congressional bill XML files
from govinfo.gov bulk data downloads. It handles:

1. Opening ZIP archives of bill XML files (one ZIP per congress/session/chamber)
2. Extracting bill metadata (title, dates, sponsors) via XPath queries
3. Recursively traversing the <legis-body> XML tree to store hierarchical
   bill content (sections, subsections, paragraphs) in the database
4. Parallelizing bill parsing across multiple processes via joblib

Bill XML structure (simplified):
    <bill>
        <dublinCore><dc:title>...</dc:title></dublinCore>
        <form><action><action-date date="...">...</action-date></action></form>
        <legis-body>
            <section id="..." >
                <enum>1.</enum>
                <header>Short title</header>
                <text>This Act may be cited as...</text>
                <subsection id="...">
                    <enum>(a)</enum>
                    <header>...</header>
                    <text>...</text>
                </subsection>
            </section>
        </legis-body>
    </bill>

Engrossed amendments (eas, eah) are different documents, in which one chamber replaces the
text of the other's bill:
    <amendment-doc>
        <engrossed-amendment-form>...</engrossed-amendment-form>
        <engrossed-amendment-body>
            <section section-type="resolved">...</section>
            <amendment>
                <amendment-instruction>...</amendment-instruction>
                <amendment-block>sections, as in a legis-body</amendment-block>
            </amendment>
        </engrossed-amendment-body>
    </amendment-doc>

ZIP filename convention: BILLS-{congress}{chamber}{number}{version}.xml
    e.g. BILLS-118hr1234ih.xml = 118th Congress, House, bill 1234, Introduced in House
"""

import os
import re
import sys
import time
import logging
import traceback
from zipfile import ZipFile
import hashlib
import datetime
import dateutil.parser as parser

# import pandas
from lxml import etree
from lxml.etree import Element
from unidecode import unidecode  # GPLV2

import sqlalchemy

from congress_parser.actions import ActionObject
from congress_parser.actions import determine_action as determine_action2
from congress_parser.actions.redesignate import redesignate

from congress_db.models import (
    Legislation,
    LegislationContent,
    LegislationSponsorship,
    LegislationVersion,
    LegislationVersionEnum,
    LegislationChamber,
    LegislationType,
    PromptBatch,
    USCContentDiff,
    USCContent,
    Version,
    USCSection,
    Congress,
)
from congress_parser.metadata.sponsors import (
    extract_sponsors_from_api,
)

from congress_parser.utils.logger import LogContext
from congress_parser.utils.cite_parser import parse_action_for_cite, ActionObject
from congress_db.releases import find_bill_date, get_latest_release, get_release_for
from congress_db.session import Session, init_session
from congress_parser.translater import translate_paragraph

from joblib import Parallel, delayed
from typing import Any, Dict, List, Optional
from functools import lru_cache

text_paths = ["legis-body/section/subsection/text", "legis-body/section/text"]

# Parses govinfo.gov bulk data filenames like "BILLS-118hr1234ih.xml" into components:
#   session=118, house=hr, bill_number=1234, bill_version=ih
filename_regex = re.compile(
    r"BILLS-(?P<session>\d\d\d)(?P<house>\D+)(?P<bill_number>\d+)(?P<bill_version>\D+)\.xml"
)
chamb = {"hr": "House", "s": "Senate"}
BASE_VERSION = 1
EXISTING_CONGRESS = {}
CURRENT_CONGRESS = None
# -1 tells joblib to use all available CPU cores
THREADS = int(os.environ.get("PARSE_THREADS", -1))


def strip_arr(arr: List[str]) -> List[str]:
    """
    Strips all the strings in the input array

    Args:
        arr (List[str]): List of strings to strip

    Returns:
        List[str]: Stripped strings
    """
    return [x.strip() for x in arr]


def convert_to_text(element: Element, inside_quote: bool = False) -> str:
    """
    Converts an element to a string, if there is a quote tag it will add quotes.

    Args:
        element (Element): Input element
        inside_quote (bool, optional): Doesn't actually do anything. Defaults to False.

    Returns:
        str: Stringified version of the element's text
    """
    ret = ""
    if element.tag == "quote":
        ret = '"'

    ret += element.text or ""
    for elem in element:
        ret += convert_to_text(elem, inside_quote or (element.tag == "quote"))
    if element.tag == "quote":
        ret += '"'
    return unidecode(ret + (element.tail or "")).replace("--", "-")


# Abbreviation map for bill content hierarchy levels, used in cite construction
ll = {"subsection": "ss", "paragraph": "p", "section": "s", "subparagraph": "sb"}


@lru_cache(maxsize=20)
def get_congress_from_session_number(session_number: int, session) -> int:
    congress = (
        session.query(Congress)
        .filter(Congress.session_number == session_number)
        .first()
    )
    if congress is None:
        return None
    return congress.congress_id


def find_or_create_bill(bill_obj: dict, title: str, session: "SQLAlchemy.session"):
    new_version = Version(base_id=get_latest_release(session).version_id)
    session.add(new_version)
    session.commit()
    existing_bill = (
        session.query(Legislation)
        .join(Congress, Legislation.congress_id == Congress.congress_id)
        .filter(Legislation.number == bill_obj["bill_number"])
        .filter(Legislation.chamber == LegislationChamber(bill_obj["chamber"]))
        .filter(Congress.session_number == int(bill_obj["congress_session"]))
        .all()
    )
    if len(existing_bill) > 0:
        new_bill = existing_bill[0]
    else:
        new_bill = Legislation(
            number=bill_obj["bill_number"],
            title=title,
            chamber=LegislationChamber(bill_obj["chamber"]),
            legislation_type=LegislationType.Bill,
            version_id=new_version.version_id,
            congress_id=get_congress_from_session_number(
                int(bill_obj["congress_session"]), session
            ),  # CURRENT_CONGRESS is set by the ensure_congress function
        )
        session.add(new_bill)
        session.commit()

    new_bill_version = LegislationVersion(
        legislation_id=new_bill.legislation_id,
        legislation_version=LegislationVersionEnum(bill_obj["bill_version"].upper()),
        version_id=new_version.version_id,
        created_at=datetime.datetime.now(),
    )
    session.add(new_bill_version)
    session.commit()
    return (new_bill, new_bill_version)


# What a bill is called when its XML has no title
UNKNOWN_TITLE = "Could not find"


def find_title(root: Element) -> str:
    """Title of the bill, from the metadata or else the official title on the form"""
    # The metadata has titles like "119 HR 6644 EAH: 21st Century ROAD to Housing Act"
    for element in root.xpath("//dublinCore/*[local-name() = 'title']"):
        title = re.sub(r"^\d+ [A-Z][^:]*:", "", element.text or "").strip()
        if title:
            return title
    for element in root.xpath("//official-title"):
        title = " ".join(element_text(element).split())
        if title:
            return title
    logging.error("Couldn't parse title")
    return UNKNOWN_TITLE


def find_effective_date(root: Element) -> Optional[datetime.datetime]:
    """Date of the last action on the form of the bill, or else of the document"""
    # Certain bill versions use <action-date date="..."> while others use
    # <date>text</date>
    form = "//*[self::form or self::engrossed-amendment-form]/action"
    dates = root.xpath(f"{form}/action-date") + root.xpath(f"{form}/date")
    values = [x for date in dates[-1:] for x in [date.get("date"), date.text]]
    # Versions that passed a chamber often have no date on the form
    values += root.xpath("//attestation-date/@date")
    values += root.xpath("//dublinCore/*[local-name() = 'date']/text()")
    for value in values:
        try:
            return parser.parse(value)
        except (TypeError, ValueError, OverflowError):
            continue
    if values:
        logging.error("Unable to parse date")
    return None


def find_body(root: Element) -> Optional[Element]:
    """
    The element with the text of the bill. Some have more than one: if a committee replaced
    all of it, the text that was struck comes before the new text, which starts over. Else
    they are parts of the same text, which this puts together in the first one.
    """
    bodies = root.xpath("//legis-body") or root.xpath("//engrossed-amendment-body")
    if not bodies:
        return None
    body = bodies[0]
    for other in bodies[1:]:
        if other.findtext(".//enum") == body.findtext(".//enum"):
            body = other
        else:
            body.extend(list(other))
    return body


# Tags that hold the text of the element they are in, rather than structure
TEXT_TAG_REGEX = re.compile(r"content|chapeau|notes|text")


# Structure of engrossed amendments, which often has no id
AMENDMENT_TAGS = {"amendment", "amendment-instruction", "amendment-block"}


def is_structure(element: Element) -> bool:
    return len(element) > 0 and (
        "id" in element.attrib or element.tag in AMENDMENT_TAGS
    )


def element_text(element: Element) -> str:
    """Text of the element including nested tags, but not what follows the element"""
    text = convert_to_text(element)
    tail = unidecode(element.tail or "").replace("--", "-")
    return text[: len(text) - len(tail)] if tail else text


def recursive_bill_content(
    content_id: Optional[int],
    search_element: Element,
    order: int,
    legis_version_id: int,
    session: "SQLAlchemy.session",
) -> None:
    """
    Recursively traverses the bill XML tree starting from <legis-body>,
    creating LegislationContent records for each structural element.

    Bill XML elements consist of these children, all of them optional:
        <enum> (e.g. "(a)", "1.", "SEC. 2.")
        <header>/<heading> (section title)
        <text>/<content>/<chapeau>/<notes> (body text)
        nested structural elements
        <continuation-text> (body text that resumes after the nested elements)

    Only elements with an "id" attribute are considered structural (sections,
    subsections, paragraphs, etc.), and the parts of engrossed amendments. Text after the first body text gets a record of its
    own, so that it keeps its position. Records are flushed but not committed, so the
    caller can store a bill as a whole or not at all.
    """
    # Comments and processing instructions don't have a string as their tag
    children = [x for x in search_element if isinstance(x.tag, str)]
    content = LegislationContent(
        # The rest of the site looks for the root of a bill by this name
        content_type=(
            "legis-body"
            if search_element.tag == "engrossed-amendment-body"
            else search_element.tag
        ),
        parent_id=content_id,
        order_number=order,
        legislation_version_id=legis_version_id,
        lc_ident=search_element.attrib.get("id"),
    )
    nested = []
    for child in children:
        if child.tag == "enum":
            content.section_display = element_text(child)
        elif "head" in child.tag:
            content.heading = content.heading or element_text(child).strip() or None
        elif TEXT_TAG_REGEX.search(child.tag):
            if content.content_str is None and "continuation" not in child.tag:
                content.content_str = element_text(child)
            else:
                nested.append(child)
        elif is_structure(child):
            nested.append(child)
    session.add(content)
    session.flush()

    for index, child in enumerate(nested):
        if TEXT_TAG_REGEX.search(child.tag):
            session.add(
                LegislationContent(
                    content_type=child.tag,
                    parent_id=content.legislation_content_id,
                    order_number=index,
                    legislation_version_id=legis_version_id,
                    content_str=element_text(child),
                )
            )
            # Ids have to follow the order of the document
            session.flush()
        else:
            recursive_bill_content(
                content.legislation_content_id, child, index, legis_version_id, session
            )


def count_structure(element: Element) -> int:
    """Number of structural elements below the element that every import stores"""
    return sum(
        1 + count_structure(x) for x in element if "id" in x.attrib and len(x) > 1
    )


def is_import_complete(
    bill_version: LegislationVersion, root: Element, session: "SQLAlchemy.session"
) -> bool:
    """
    Whether everything in the bill was stored. completed_at alone doesn't say, because
    older imports didn't set it, or set it without storing anything.
    """
    stored = (
        session.query(LegislationContent)
        .filter(
            LegislationContent.legislation_version_id
            == bill_version.legislation_version_id
        )
        .count()
    )
    body = find_body(root)
    if body is None:
        return True
    if bill_version.completed_at is not None:
        # Engrossed amendments used to be completed without their text
        return stored > 0
    # The body has a record of its own
    return stored >= 1 + count_structure(body)


def clear_incomplete_bill(
    bill_version: LegislationVersion, session: "SQLAlchemy.session"
) -> None:
    """
    Removes what an interrupted import left behind, so it can be imported again.
    Anything that refers to the content, such as parsed actions, goes with it.
    So do the records of the prompts it went through, for them to run on all of it.
    """
    for model in [USCContentDiff, USCContent, USCSection]:
        session.query(model).filter(model.version_id == bill_version.version_id).delete(
            synchronize_session=False
        )
    session.query(LegislationContent).filter(
        LegislationContent.legislation_version_id == bill_version.legislation_version_id
    ).delete(synchronize_session=False)
    session.query(PromptBatch).filter(
        PromptBatch.legislation_version_id == bill_version.legislation_version_id
    ).delete(synchronize_session=False)
    # The amendments have to be parsed again too
    bill_version.parser_version = None
    bill_version.parsed_at = None
    bill_version.parse_error = None
    bill_version.matcher_version = None


def check_for_existing_legislation_version(bill_obj: object) -> Optional[LegislationVersion]:
    session = Session()
    # Check to see if we've already ingested this bill
    existing_legis = (
        session.query(Legislation)
        .join(Congress, Legislation.congress_id == Congress.congress_id)
        .filter(
            Legislation.number == bill_obj["bill_number"],
            Legislation.chamber == LegislationChamber(bill_obj["chamber"]),
            Congress.session_number == int(bill_obj["congress_session"]),
        )
        .all()
    )
    if len(existing_legis) == 0:
        return False

    result = (
        session.query(LegislationVersion)
        .filter(
            LegislationVersion.legislation_version
            == LegislationVersionEnum(bill_obj["bill_version"].upper()),
            LegislationVersion.legislation_id == existing_legis[0].legislation_id,
        )
        .all()
    )
    return result[0] if len(result) > 0 else None


def parse_bill(
    f: str, path: str, bill_obj: object, archive_obj: object
) -> Optional[int]:
    """
    Parses a single bill's XML content and stores it in the database.

    Steps:
    1. Parse the raw XML string into an lxml Element tree
    2. Skip if this bill version was already ingested completely (idempotency check)
    3. Extract the bill title from <dublinCore> metadata
    4. Extract the effective date from <form><action><action-date>
    5. Extract sponsor information via the congress.gov API
    6. Recursively traverse <legis-body> to store all content in LegislationContent

    Returns the legislation_version_id if the bill was imported, otherwise None.
    """
    init_session()
    with LogContext(
        {
            "bill_number": bill_obj["bill_number"],
            "bill_version": bill_obj["bill_version"],
            "bill_chamber": bill_obj["chamber"],
        }
    ):
        start_time = time.time()
        session = Session()
        congress_id = get_congress_from_session_number(
            int(bill_obj["congress_session"]), session
        )
        try:
            # Parse the raw XML string into an element tree
            root: Element = etree.fromstring(f)
            found = check_for_existing_legislation_version(bill_obj)
            if found and is_import_complete(found, root, session):
                logging.info(f"Skipping {archive_obj.get('file')}")
                stored = session.get(LegislationVersion, found.legislation_version_id)
                if stored.effective_date is None:
                    stored.effective_date = find_effective_date(root)
                bill = session.get(Legislation, stored.legislation_id)
                if bill.title == UNKNOWN_TITLE:
                    bill.title = find_title(root)
                session.commit()
                return None

            title = find_title(root)
            logging.info(title)
            if found:
                logging.warning("Previous import did not finish, importing again")
                new_bill_version = session.get(
                    LegislationVersion, found.legislation_version_id
                )
                new_bill = session.get(Legislation, new_bill_version.legislation_id)
                clear_incomplete_bill(new_bill_version, session)
            else:
                try:
                    new_bill, new_bill_version = find_or_create_bill(
                        bill_obj, title, session
                    )
                except sqlalchemy.exc.IntegrityError as e:
                    logging.error("Caught IntegrityError, retrying")
                    session.rollback()
                    time.sleep(1)
                    new_bill, new_bill_version = find_or_create_bill(
                        bill_obj, title, session
                    )

            session.commit()

            new_vers_id = new_bill_version.version_id
            logging.debug(f"New bill has id {new_vers_id}")
            new_bill_version.effective_date = find_effective_date(root)
            # Bills can be imported long after their date, when later laws have changed
            # what they amend
            release = get_release_for(
                session, find_bill_date(session, new_bill_version)
            )
            session.get(Version, new_vers_id).base_id = release.version_id
            if new_bill.title == UNKNOWN_TITLE:
                new_bill.title = title
            # Fetching the sponsors can roll back, which must not undo the above
            session.commit()
            # Versions of a bill are imported at the same time. Only one of them should
            # add the sponsor, so the others wait here until it commits
            session.query(Legislation.legislation_id).filter(
                Legislation.legislation_id == new_bill.legislation_id
            ).with_for_update().one()
            has_sponsor = (
                session.query(LegislationSponsorship)
                .filter(
                    LegislationSponsorship.legislation_id == new_bill.legislation_id
                )
                .first()
            )
            if not has_sponsor:
                extract_sponsors_from_api(
                    congress_id,
                    bill_obj,
                    new_bill.legislation_id,
                    session,
                )
            session.commit()
            body = find_body(root)
            if body is not None:
                recursive_bill_content(
                    None,
                    body,
                    0,
                    new_bill_version.legislation_version_id,
                    session,
                )
            else:
                logging.warning("Bill has no text")
            new_bill_version.completed_at = datetime.datetime.now()
            session.commit()
            end_time = time.time()
            logging.info(
                "Finished parsing bill",
                extra={"bill_parse_duration": end_time - start_time},
            )
            return new_bill_version.legislation_version_id
        except Exception as e:
            # completed_at is still empty, so the next run tries this bill again
            logging.error("Uncaught exception", exc_info=e)
            session.rollback()
            return None
        finally:
            try:
                session.close()
            except:
                pass


def open_usc(title):
    """
    Opens a US Code XML file for the given title number and builds a lookup
    dictionary mapping USC identifiers (e.g. "/us/usc/t42/s1395") to their
    corresponding lxml Elements. This enables O(1) lookups when resolving
    cross-references from bill amendment actions.
    """
    lookup = {}
    with open("usc/usc{}.xml".format(title), "rb") as file:
        usc_root = etree.fromstring(file.read())
        lookup["root"] = usc_root
        ids = usc_root.xpath("//*[@identifier]")
        for id in ids:
            lookup[id.attrib["identifier"]] = id
    return lookup


parent_cites = {}


def recursive_get_context(enb):
    # Go up the parent chain till we get a parsed cite
    parent = parent_cites.get(enb, None)
    if parent is None:
        return None
    if parent.get("parsed_cite", "") != "":
        return parent.get("parsed_cite", None)
    if (
        parent.get("parent", "") in parent_cites
        and parent_cites.get(parent.get("parent", "")) != enb
    ):
        return recursive_get_context(parent.get("parent", None))
    return None


last_title = None


def ensure_congress(congress_number: int) -> None:
    """
    Ensures that a congress for the given session exists.

    If we ever want to differentiate between which session of a particular
    congress a bill is in, we'll need to update this schema.

    https://www.senate.gov/legislative/DatesofSessionsofCongress.htm

    Args:
        congress_number (int): [description]
    """
    global EXISTING_CONGRESS, CURRENT_CONGRESS

    # First time it is called, there won't be anything, so we need to ask the DB
    # for the current set of congress sessions we've loaded previously
    if EXISTING_CONGRESS == {}:
        session = Session()
        existings = session.query(Congress).all()
        EXISTING_CONGRESS = {x.session_number: x.congress_id for x in existings}
        session.close()

    if congress_number not in EXISTING_CONGRESS:
        session = Session()
        offset = congress_number - 116
        start_year = 2019 + (offset * 2)
        end_year = start_year + 2
        new_congress = Congress(
            session_number=congress_number, start_year=start_year, end_year=end_year
        )
        session.add(new_congress)
        session.flush()
        session.commit()
        EXISTING_CONGRESS[congress_number] = new_congress.congress_id

    CURRENT_CONGRESS = EXISTING_CONGRESS[congress_number]


def parse_archive(
    path: str,
    chamber_filter: str = None,
    version_filter: str = None,
    number_filter: str = None,
) -> List[LegislationVersion]:
    """
    Opens a ZipFile that is the dump of all bills.
    It will parse each one and return a list of the parsed out objects

    Args:
        path (str):Path to the zip file

    Returns:
        List[Legislation]: List of the parsed objects
    """
    global BASE_VERSION
    session = Session()
    # Get latest release version for the base
    # TODO: Move these around to select the correct release point given the bill
    BASE_VERSION = get_latest_release(session).version_id
    print("Base version is", BASE_VERSION)
    print("reee")
    archive = ZipFile(path)
    names = []
    rec = []
    for file in archive.namelist():
        try:
            parsed = filename_regex.search(file)
            house = parsed.group("house")
            session = parsed.group("session")
            bill_number = int(parsed.group("bill_number"))
            bill_version = parsed.group("bill_version")
            file_title = f"{session} - {house}{bill_number} - {bill_version}"
            names.append(
                {
                    "title": file_title,
                    "path": file,
                    "bill_number": bill_number,
                    "bill_version": bill_version,
                    "chamber": chamb[house],
                }
            )
        except Exception as e:
            raise e
            pass

    names = sorted(names, key=lambda x: x["bill_number"])
    print(names)
    # names = names[50:55]
    # names = [x for x in names if (x.get('bill_version') == 'enr')]

    def filter_logic(x):
        if chamber_filter is not None and x["chamber"] != chamber_filter:
            return False

        if version_filter is not None and x["bill_version"] != version_filter:
            return False

        if number_filter is not None and str(x["bill_number"]) != str(number_filter):
            return False

        return True

    names = [x for x in names if filter_logic(x)]
    frec = Parallel(n_jobs=THREADS, backend="multiprocessing", verbose=5)(
        delayed(load_bill)(
            archive.open(name["path"], "r").read().decode(),
            str(name["bill_number"]),
            name,
            {"archive": path.split("/")[-1], "file": name["path"].split("/")[-1]},
        )
        for name in names
    )
    for r in frec:
        rec.extend(r)

    return rec


def parse_archives(
    paths: List[str],
    chamber_filter: str = None,
    version_filter: str = None,
    number_filter: str = None,
) -> List[int]:
    """
    Opens a series of Zipfiles that is the dump of all bills.
    It will parse each one and return the legislation_version_ids of the bills it imported

    Args:
        path (str):Path to the zip file

    Returns:
        List[int]: legislation_version_ids of the newly imported bills
    """
    global BASE_VERSION
    session = Session()
    # Get latest release version for the base
    # TODO: Move these around to select the correct release point given the bill
    names: List[Dict[str, Any]] = []
    open_archives = []
    arch_ind = 0
    for path in paths:
        archive = ZipFile(path)
        open_archives.append(archive)
        for file in archive.namelist():
            try:
                parsed = filename_regex.search(file)
                if parsed is None:
                    print(file, "bad")
                    continue
                house = parsed.group("house")
                congress_session = parsed.group("session")
                bill_number = int(parsed.group("bill_number"))
                bill_version = parsed.group("bill_version")
                file_title = (
                    f"{congress_session} - {house}{bill_number} - {bill_version}"
                )
                names.append(
                    {
                        "title": file_title,
                        "path": file,
                        "bill_number": bill_number,
                        "bill_version": LegislationVersionEnum.from_string(
                            bill_version
                        ),
                        "chamber": LegislationChamber.from_string(chamb[house]),
                        "archive_index": arch_ind,
                        "congress_session": congress_session,
                    }
                )
            except Exception as e:
                print("Error parsing", file)
                print(e)
        arch_ind += 1

    names = sorted(names, key=lambda x: x["bill_number"])
    # names = names[50:55]
    # names = [x for x in names if (x.get('bill_version') == 'enr')]
    print("Names", len(names))
    def filter_logic(x):
        if chamber_filter is not None and x["chamber"] != chamber_filter:
            return False

        if version_filter is not None and x["bill_version"] != version_filter:
            return False

        if number_filter is not None and str(x["bill_number"]) != str(number_filter):
            return False

        return True

    # parse_bill skips the versions that were already imported completely
    names = [x for x in names if filter_logic(x)]
    print("Bills to check", len(names))

    frec = Parallel(n_jobs=THREADS, backend="loky", verbose=5)(
        delayed(parse_bill)(
            open_archives[name["archive_index"]]
            .open(name["path"], "r")
            .read()
            .decode(),
            str(name["bill_number"]),
            name,
            {"archive": path.split("/")[-1], "file": name["path"].split("/")[-1]},
        )
        for name in names
    )
    return [x for x in frec if x is not None]


def run_archives():
    global BASE_VERSION
    session = Session()
    # Get latest release version for the base
    # TODO: Move these around to select the correct release point given the bill
    BASE_VERSION = get_latest_release(session).version_id
    print("Base version is", BASE_VERSION)
    rec = parse_archive("bills/116/hr_1.zip")
    rec = rec + parse_archive("bills/116/s_1.zip")
    # df = pandas.DataFrame.from_records(rec)
    # # df.drop('text_element', inplace=True)
    # df.replace({"\u8211": "-", "\u8212": "-"}, inplace=True)
    # os.makedirs("reports", exist_ok=True)
    # df.to_csv("reports/out_{}.csv".format(time.strftime("%d-%m-%Y_%H-%M")), index=False)


if __name__ == "__main__":
    run_archives()

# files = os.listdir('bills')
# #files = ['hr41.xml', 'hr64.xml']
# files = ['hr33.xml']
# rec = []
# for file in files:
#     uscs = {}
#     try:
#         frec = parse_bill(f'bills/{file}')
#         for rr in frec:
#             rr['file'] = file
#         rec.extend(frec)
#     except Exception as e:
#         exc_type, exc_obj, exc_tb = sys.exc_info()
#         fname = os.path.split(exc_tb.tb_frame.f_code.co_filename)[1]
#         print(exc_type, fname, exc_tb.tb_lineno)
#     session = Session()
#     version = Version(
#         base_id=1,
#         title=file
#     )
#     session.add(version)
#     session.flush()
#     session.commit()
#     for action in frec:
#         if(len(action['action']) == 1):
#             run_action(action, version)
#     session.close()

# df = pandas.DataFrame.from_records(rec)
# #df.drop('text_element', inplace=True)
# df.to_csv('out.csv', index=False)
