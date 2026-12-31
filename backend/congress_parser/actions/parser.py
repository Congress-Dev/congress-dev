"""
Action application engine — applies parsed legislative actions to generate US Code diffs.

This module is the second stage of bill analysis (after initial XML parsing in
run_through.py). It takes the hierarchical LegislationContent stored in the
database and:

1. Classifies each content node's text into action types (via determine_action)
2. Resolves USC citations from the text (via parse_text_for_cite)
3. Applies the classified actions against the current US Code to produce
   USCContentDiff records that represent the predicted changes

The diff records are what the frontend displays as red/green change highlights.

Key concepts:
    - Citations are resolved hierarchically: a subsection's partial cite "/a/1"
      is combined with its parent section's full cite "/us/usc/t42/s1395"
    - QueryInjector ensures all USC queries target the correct base version
    - quoted-block elements in bill XML contain the new text to be inserted
"""

from congress_parser.utils.logger import LogContext
from congress_parser.actions import ActionObject, ActionType, determine_action
from congress_parser.actions.utils import expand_references, strike_emulation
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select
from sqlalchemy import Table
from congress_parser.utils.cite_parser import (
    CiteObject,
    find_default_title,
    find_last_title,
    find_reference,
    parse_text_for_cite,
)
from congress_db.session import Session, get_scoped_session

from sqlalchemy import or_, select, update
from sqlalchemy.orm import aliased
from sqlalchemy.sql import func

import logging
import re

from collections import defaultdict
from typing import Callable, Dict, List, Optional
from congress_db.models import (
    Legislation,
    LegislationContent,
    LegislationActionParse,
    LegislationVersion,
    USCChapter,
    USCContent,
    USCContentDiff,
    USCSection,
    Version,
)

PARSER_SESSION = None


class BillContext:
    """What the parser has to remember while it goes through a bill"""

    def __init__(self):
        # The title of the US Code that was mentioned last
        self.last_title: Optional[str] = None
        # Titles that parts of the bill amend unless they say otherwise, by content id
        self.default_titles: Dict[int, str] = {}


CONTEXT = BillContext()


class QueryInjector:
    """
    Context manager that monkey-patches session.execute to automatically inject
    a WHERE clause filtering by version_id on queries involving the target table.

    This ensures all USCContent/USCSection queries return data from the correct
    US Code release version, without requiring every query call-site to manually
    add the version filter. Supports nesting (e.g. one for USCContent, another
    for USCSection).

    Usage:
        with QueryInjector(session, USCContent.version_id == base_id, USCContent.__table__):
            # All session.execute() calls that SELECT from usc_content
            # will automatically have "WHERE version_id = base_id" appended
            results = session.execute(select(USCContent).where(...))
    """

    def __init__(self, session: "Session", where_clause, target_table: Table):
        self.session = session
        self.where_clause = where_clause
        self.target_table = target_table

    def __enter__(self):
        self.original_execute = self.session.execute
        self.session.execute = self._execute_with_injection
        return self.session

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.session.execute = self.original_execute

    def _execute_with_injection(self, query, *args, **kwargs):
        # Only inject the WHERE clause for SELECT queries that involve our target table
        if isinstance(query, Select) and any(
            self.target_table.name == x.name for x in query.froms if hasattr(x, "name")
        ):
            query = query.where(self.where_clause)
        return self.original_execute(query, *args, **kwargs)


def get_bill_contents(legislation_version_id: int) -> List[LegislationContent]:
    query = select(LegislationContent).where(
        LegislationContent.legislation_version_id == legislation_version_id
    )
    results = PARSER_SESSION.execute(query).all()
    # Unpack the results
    return [x[0] for x in results]


def find_default_titles(contents: List[LegislationContent]) -> Dict[int, str]:
    """
    Finds the clauses that say which title everything in the bill, or in a part of it,
    amends. Returns the title by the id of the content that this is true for.
    """
    by_id = {x.legislation_content_id: x for x in contents}
    result: Dict[int, str] = {}
    for content in contents:
        if "whenever in" not in (content.content_str or "").lower():
            continue
        default = find_default_title(content.content_str)
        if default is None:
            continue
        scope, title = default
        part = content
        while part.parent_id in by_id and part.content_type != scope:
            part = by_id[part.parent_id]
        result[part.legislation_content_id] = title
    return result


def get_chapter_id(chapter: str) -> int:
    query = select(USCChapter).where(USCChapter.short_title == chapter.zfill(2))
    result = PARSER_SESSION.execute(query).first()[0]
    return result.usc_chapter_id


def get_cite_chapter_id(citation: str) -> int:
    """Chapter for a cite like /us/usc/t42/s1395"""
    return get_chapter_id(citation.split("/")[3].replace("t", ""))


def find_content(citation: str, session: "Session") -> Optional[USCContent]:
    query = select(USCContent).where(USCContent.usc_ident == citation)
    result = session.execute(query).first()
    if result is None:
        logging.debug("Could not find content", extra={"usc_ident": citation})
        return None
    return result[0]


def find_content_tree(citation: str, session: "Session") -> List[USCContent]:
    """The cited content and everything below it, with the cited content first"""
    query = (
        select(USCContent)
        .where(
            or_(
                USCContent.usc_ident == citation,
                USCContent.usc_ident.like(f"{citation}/%"),
            )
        )
        .order_by(func.length(USCContent.usc_ident), USCContent.usc_content_id)
    )
    return list(session.execute(query).scalars().all())


def resolve_citation(
    action: LegislationActionParse,
    parent_actions: List[LegislationActionParse],
    default_title: Optional[str] = None,
    last_title: Optional[str] = None,
) -> Optional[str]:
    """
    Combines the action's partial cite with those of its parents, stopping at the
    nearest complete cite. Returns None if there isn't enough context, or if the text
    names a section of an Act without saying where that is in the US Code.

    default_title is the one that sections belong to when nothing around them says so,
    last_title the one that was mentioned last.
    """
    partial = ""
    relative_to = None
    for current in [action, *reversed(parent_actions)]:
        if not current.citations:
            continue
        cite: CiteObject = current.citations[0]
        if cite["complete"]:
            base = cite["cite"]
            if relative_to == "context" and not cite.get("by_title"):
                # The numbers are those of the Act that the parent cites
                return None
            if relative_to:
                base = "/".join(base.split("/")[:4])
            return base + partial
        if cite.get("relative_to") == "act":
            return None
        if relative_to:
            # We already know the section, so only the title matters now
            continue
        partial = cite["cite"] + partial
        relative_to = cite.get("relative_to")
    title = {"title": last_title, "context": default_title}.get(relative_to)
    return f"/us/usc/t{title}{partial}" if title else None


def locate_reference(
    citation: str, path: List[str], session: "Session"
) -> Optional[str]:
    """
    Finds the ident for a reference like "paragraph (2)" in a clause that was resolved
    to the given citation. The citation may already include it, contain it, or point at
    one of its siblings when the clause edits several of them.
    """
    if not path:
        return None
    suffix = "/" + "/".join(path)
    if citation.endswith(suffix):
        return citation
    sibling = citation.rsplit("/", 1)[0] + suffix
    for candidate in [citation + suffix, sibling]:
        # Never climb out of the section
        if len(candidate.split("/")) > 5 and find_content(candidate, session):
            return candidate
    logging.warning("Could not find reference", extra={"usc_ident": citation + suffix})
    return None


def edit_text(
    citation: str,
    edit: Callable[[str], str],
    session: "Session",
    *,
    multiple: bool = False,
    search_children: bool = True,
) -> List[USCContentDiff]:
    """
    Applies a text edit to the cited content.

    With multiple, everything below the citation is edited as well. Otherwise only one
    piece of text is: the content itself, then its heading, and failing that whichever
    of its descendants matches, provided there is exactly one.
    """

    def make_diff(content: USCContent) -> Optional[USCContentDiff]:
        diff = USCContentDiff(
            usc_content_id=content.usc_content_id,
            usc_section_id=content.usc_section_id,
            usc_chapter_id=get_cite_chapter_id(citation),
        )
        changed = False
        for field in ["content_str", "heading"]:
            current = getattr(content, field)
            if not current:
                continue
            result = edit(current)
            if result != current:
                setattr(diff, field, result)
                changed = True
                if not multiple:
                    break
        return diff if changed else None

    contents = find_content_tree(citation, session)
    if len(contents) == 0 or contents[0].usc_ident != citation:
        logging.debug("Could not find content", extra={"usc_ident": citation})
        return []
    if multiple:
        return [x for x in map(make_diff, contents) if x is not None]

    diff = make_diff(contents[0])
    if diff is not None:
        return [diff]
    if search_children:
        diffs = [x for x in map(make_diff, contents[1:]) if x is not None]
        if len(diffs) == 1:
            return diffs
    logging.debug("Could not find the text to edit", extra={"usc_ident": citation})
    return []


def strike_text(
    action: ActionObject,
    citation: str,
    session: "Session",
    *,
    multiple: bool = False,
    end: bool = False,
) -> List[USCContentDiff]:
    to_strike: Optional[str] = action.get("to_remove_text")
    to_replace: str = action.get("to_replace") or ""
    if end:
        to_strike = "." if action.get("remove_period") else ","
        return replace_ending(to_strike, to_replace, citation, session)
    if to_strike is None:
        logging.debug("No strike text found")
        return []
    return edit_text(
        citation,
        lambda text: strike_emulation(to_strike, to_replace, text, multiple),
        session,
        multiple=multiple,
    )


def replace_ending(
    ending: str, replacement: str, citation: str, session: "Session"
) -> List[USCContentDiff]:
    """Swaps the punctuation at the end of the cited content"""
    return edit_text(
        citation,
        lambda text: (
            text[: -len(ending)] + replacement if text.endswith(ending) else text
        ),
        session,
        search_children=False,
    )


def insert_text(
    action: ActionObject, act: ActionType, citation: str, session: "Session"
) -> List[USCContentDiff]:
    """Inserts text next to some existing text, or before the period at the end"""
    to_insert: str = action["to_insert_text"]
    if act == ActionType.INSERT_TEXT_BEFORE:
        return replace_ending(".", f"{to_insert}.", citation, session)
    if act == ActionType.INSERT_TEXT_AFTER:
        anchor = action["to_remove_text"]
        space = "" if to_insert[0] in ",.;:)" else " "
        result = f"{anchor}{space}{to_insert}"
    else:
        anchor = action["target_text"]
        space = "" if anchor[0] in ",.;:)" else " "
        result = f"{to_insert}{space}{anchor}"
    return edit_text(
        citation, lambda text: strike_emulation(anchor, result, text, False), session
    )


def insert_text_end(
    action: ActionObject, citation: str, session: "Session"
) -> List[USCContentDiff]:
    content = find_content(citation, session)
    if content is None:
        return []
    # The regexes don't agree on which group holds the new text
    to_insert_text = action.get("to_insert_text") or action.get("to_replace")
    if to_insert_text is None:
        logging.debug("No insert text")
        return []
    return [
        USCContentDiff(
            usc_content_id=content.usc_content_id,
            usc_section_id=content.usc_section_id,
            usc_chapter_id=get_cite_chapter_id(citation),
            content_str=f"{content.content_str or ''} {to_insert_text}".strip(),
        )
    ]


def redesignate(
    action: ActionObject, citation: str, session: "Session"
) -> List[USCContentDiff]:
    """Changes the displayed designation, e.g. from (b) to (c)"""
    old = expand_references(action["target"])
    new = expand_references(action["redesignation"])
    if not old or len(old) != len(new):
        logging.warning("Could not pair up redesignations", extra={"action": action})
        return []
    diffs: List[USCContentDiff] = []
    for old_name, new_name in zip(old, new):
        ident = locate_reference(citation, [old_name], session)
        content = find_content(ident, session) if ident else None
        if content is None:
            continue
        display = content.section_display or f"({old_name})"
        diffs.append(
            USCContentDiff(
                usc_content_id=content.usc_content_id,
                usc_section_id=content.usc_section_id,
                usc_chapter_id=get_cite_chapter_id(citation),
                section_display=display.replace(old_name, new_name, 1),
            )
        )
    return diffs


def get_designation(section_display: Optional[str]) -> str:
    """Bare designation as used in idents: "(d)" -> "d", "Sec. 10A." -> "10A" """
    display = re.sub(r"^\s*sec(?:tion|\.)?\s+", "", section_display or "", flags=re.I)
    return re.sub(r"[^\w-]", "", display)


def _recursively_insert_content(
    parent_content: USCContent,
    order_number: int,
    content_to_insert: LegislationContent,
    content_by_parent_id: Dict[int, List[LegislationContent]],
    version_id: int,
    session: "Session",
) -> List[USCContentDiff]:
    """Creates the content, then everything below it, and returns their diffs"""
    # Some content, such as flush text, has no designation at all
    designation = (
        get_designation(content_to_insert.section_display)
        or content_to_insert.content_type
    )
    new_ident = f"{parent_content.usc_ident}/{designation}"

    # Use empty heading/content for now
    # When we create the diffs we add all the content, so the frontend will highlight it correctly
    my_content = USCContent(
        usc_ident=new_ident,
        usc_section_id=parent_content.usc_section_id,
        content_type=content_to_insert.content_type,
        parent_id=parent_content.usc_content_id,
        order_number=order_number,
        heading=None,
        content_str=None,
        version_id=version_id,
    )
    session.add(my_content)
    session.flush()
    diffs = [
        USCContentDiff(
            usc_content_id=my_content.usc_content_id,
            usc_section_id=my_content.usc_section_id,
            usc_chapter_id=get_cite_chapter_id(new_ident),
            heading=content_to_insert.heading,
            content_str=content_to_insert.content_str,
            version_id=version_id,
            section_display=content_to_insert.section_display,
        )
    ]
    children = content_by_parent_id[content_to_insert.legislation_content_id]
    for index, child in enumerate(children):
        diffs.extend(
            _recursively_insert_content(
                my_content, index, child, content_by_parent_id, version_id, session
            )
        )
    return diffs


def get_quoted_content(
    action_parse: LegislationActionParse,
    content_by_parent_id: Dict[int, List[LegislationContent]],
) -> List[LegislationContent]:
    """The top level content of the quoted-block that belongs to the action, if any"""
    for child in content_by_parent_id[action_parse.legislation_content_id]:
        if child.content_type == "quoted-block":
            return content_by_parent_id[child.legislation_content_id]
    logging.debug("Action has no quoted-block")
    return []


def insert_section_after(
    action_parse: LegislationActionParse,
    citation: str,
    content_by_parent_id: Dict[int, List[LegislationContent]],
    version_id: int,
    session: "Session",
) -> List[USCContentDiff]:
    """
    Inserts blank USCSections into the database, and then produces the diffs for them.
    """
    query = select(USCSection).where(USCSection.usc_ident == citation)
    target_section: Optional[USCSection] = session.execute(query).scalars().first()
    if target_section is None:
        logging.debug("Could not find section", extra={"usc_ident": citation})
        return []

    created_diffs: List[USCContentDiff] = []
    for root in get_quoted_content(action_parse, content_by_parent_id):
        number = get_designation(root.section_display)
        if root.content_type != "section" or not number:
            logging.warning("Expected a section", extra={"type": root.content_type})
            continue
        new_citation = f"{target_section.usc_ident.rsplit('/', 1)[0]}/s{number}"
        new_section = USCSection(
            usc_ident=new_citation,
            parent_id=target_section.parent_id,
            heading=root.heading,
            number=number,
            version_id=version_id,
            section_display=root.section_display,
            usc_chapter_id=target_section.usc_chapter_id,
            content_type="section",
        )
        session.add(new_section)
        session.flush()
        new_section_content = USCContent(
            usc_ident=new_citation,
            usc_section_id=new_section.usc_section_id,
            content_type="{http://xml.house.gov/schemas/uslm/1.0}section",
            parent_id=None,
            order_number=0,
            heading=root.heading,
            content_str=None,
            version_id=version_id,
        )
        session.add(new_section_content)
        session.flush()
        if root.content_str:
            created_diffs.append(
                USCContentDiff(
                    usc_content_id=new_section_content.usc_content_id,
                    usc_section_id=new_section.usc_section_id,
                    usc_chapter_id=target_section.usc_chapter_id,
                    content_str=root.content_str,
                )
            )
        for index, child in enumerate(
            content_by_parent_id[root.legislation_content_id]
        ):
            created_diffs.extend(
                _recursively_insert_content(
                    new_section_content,
                    index,
                    child,
                    content_by_parent_id,
                    version_id,
                    session,
                )
            )
    return created_diffs


def find_last_child(
    content: USCContent, session: "Session", *, skip_text: bool = False
) -> Optional[USCContent]:
    """With skip_text, ignores text that continues the content after its children"""
    query = (
        select(USCContent)
        .where(USCContent.parent_id == content.usc_content_id)
        .order_by(USCContent.order_number.desc())
        .limit(1)
    )
    if skip_text:
        # Rows that bills inserted don't always have a type
        content_type = func.coalesce(USCContent.content_type, "")
        query = query.where(
            content_type.notlike("%}continuation"), content_type.notlike("%}proviso")
        )
    return session.execute(query).scalars().first()


def insert_contents(
    contents_to_insert: List[LegislationContent],
    parent_content: USCContent,
    sibling: Optional[USCContent],
    content_by_parent_id: Dict[int, List[LegislationContent]],
    version_id: int,
    session: "Session",
) -> List[USCContentDiff]:
    """
    Inserts bill content below the parent, after the sibling or else at the end.
    """
    last_child = find_last_child(parent_content, session)
    # A new paragraph goes before the text that follows the list
    sibling = sibling or find_last_child(parent_content, session, skip_text=True)
    order_number = sibling.order_number + 1 if sibling else 0
    # In the middle, everything shares the order of the next existing child, because
    # counting up would move the new content past it. The views put changed content
    # first in a tie, and new content is otherwise in order of its id.
    is_last = last_child is None or (
        sibling is not None and sibling.usc_content_id == last_child.usc_content_id
    )
    created_diffs: List[USCContentDiff] = []
    for index, child in enumerate(contents_to_insert):
        created_diffs.extend(
            _recursively_insert_content(
                parent_content,
                order_number + (index if is_last else 0),
                child,
                content_by_parent_id,
                version_id,
                session,
            )
        )
    return created_diffs


def insert_subsection_after(
    action_parse: LegislationActionParse,
    citation: str,
    content_by_parent_id: Dict[int, List[LegislationContent]],
    version_id: int,
    session: "Session",
) -> List[USCContentDiff]:
    """
    Inserts the quoted content after the cited content, with the same parent
    """
    # TODO: Manage multiple versions
    sibling = find_content(citation, session)
    parent_content = find_content(citation.rsplit("/", 1)[0], session)
    if sibling is None or parent_content is None:
        logging.warning("Could not find parent content", extra={"usc_ident": citation})
        return []
    return insert_contents(
        get_quoted_content(action_parse, content_by_parent_id),
        parent_content,
        sibling,
        content_by_parent_id,
        version_id,
        session,
    )


def insert_subsection_end(
    action_parse: LegislationActionParse,
    citation: str,
    content_by_parent_id: Dict[int, List[LegislationContent]],
    version_id: int,
    session: "Session",
) -> List[USCContentDiff]:
    """
    Inserts the quoted content as the last children of the cited content
    """
    target = find_content(citation, session)
    if target is None:
        logging.warning("No target section found", extra={"usc_ident": citation})
        return []
    return insert_contents(
        get_quoted_content(action_parse, content_by_parent_id),
        target,
        None,
        content_by_parent_id,
        version_id,
        session,
    )


def strike_section(citation: str, session: "Session") -> List[USCContentDiff]:
    # Create USCContentDiffs with the content_str and heading set to ""
    query = select(USCContent).where(USCContent.usc_ident == citation)
    target_section = session.execute(query).first()
    if target_section is None:
        logging.warning("Could not find target section", extra={"usc_ident": citation})
        return []
    target_section = target_section[0]
    parent = aliased(USCContent)
    child = aliased(USCContent)

    # Recursive CTE to get all descendants
    cte = (
        select(parent.usc_content_id)
        .where(
            parent.usc_content_id == target_section.usc_content_id
        )  # Replace target_id with the starting USCContent ID
        .cte(name="descendants", recursive=True)
    )

    cte = cte.union_all(
        select(child.usc_content_id).where(child.parent_id == cte.c.usc_content_id)
    )

    # Query to get all descendant IDs
    query = select(cte.c.usc_content_id)
    results = session.execute(query).scalars().all()

    query = select(USCContent).where(USCContent.usc_content_id.in_(results))
    contents = session.execute(query).all()

    return [
        USCContentDiff(
            usc_content_id=x[0].usc_content_id,
            usc_section_id=x[0].usc_section_id,
            usc_chapter_id=get_cite_chapter_id(citation),
            content_str="",
            heading="",
            section_display="",
        )
        for x in contents
    ]


def replace_section(
    action_parse: LegislationActionParse,
    citation: str,
    content_by_parent_id: Dict[int, List[LegislationContent]],
    version_id: int,
    session: "Session",
) -> List[USCContentDiff]:
    """
    Replaces the cited content with the quoted content.

    The first quoted item takes the place of the cited content, so it keeps its ident.
    The old children are struck and the new ones inserted after them.
    """
    quoted = get_quoted_content(action_parse, content_by_parent_id)
    target = find_content(citation, session)
    if not quoted or target is None:
        # Striking without having the replacement would look like a repeal
        logging.warning("Could not replace content", extra={"usc_ident": citation})
        return []
    replacement, *extra = quoted
    diffs: List[USCContentDiff] = []
    for diff in strike_section(citation, session):
        if diff.usc_content_id == target.usc_content_id:
            diff.section_display = target.section_display
            diff.heading = replacement.heading or ("" if target.heading else None)
            diff.content_str = replacement.content_str or ""
        diffs.append(diff)

    children = content_by_parent_id[replacement.legislation_content_id]
    diffs.extend(
        insert_contents(
            children,
            target,
            None,
            content_by_parent_id,
            version_id,
            session,
        )
    )
    parent = find_content(citation.rsplit("/", 1)[0], session)
    if extra and parent is not None:
        diffs.extend(
            insert_contents(
                extra,
                parent,
                target,
                content_by_parent_id,
                version_id,
                session,
            )
        )
    return diffs


def update_title(action: ActionObject, legislation_version_id: int) -> None:
    """Uses the bill's own short title as its title"""
    # Titles and subtitles of large bills have short titles too
    if action.get("short_title") is None or action.get("context_type") != "Act":
        return
    get_legislation = (
        select(Legislation)
        .join(
            LegislationVersion,
            LegislationVersion.legislation_id == Legislation.legislation_id,
        )
        .where(LegislationVersion.legislation_version_id == legislation_version_id)
    )
    legislation = PARSER_SESSION.execute(get_legislation).first()[0]
    query = (
        update(Legislation)
        .where(Legislation.legislation_id == legislation.legislation_id)
        .values(title=f"{action['title']} ({action['short_title']})")
    )
    PARSER_SESSION.execute(query)


# Some text matches both a specific action and a more general one. Applying both would
# produce conflicting diffs, so the general one (key) gives way to the specific ones.
SUPERSEDED_BY = {
    ActionType.STRIKE_TEXT: [ActionType.STRIKE_TEXT_MULTIPLE],
    ActionType.INSERT_END: [ActionType.INSERT_TEXT_END],
    ActionType.STRIKE_SUBSECTION: [ActionType.STRIKE_SECTION_INSERT],
    ActionType.STRIKE_PARAGRAPHS_MULTIPLE: [ActionType.STRIKE_SECTION_INSERT],
}


def create_diffs(
    act: ActionType,
    act_obj: ActionObject,
    action: LegislationActionParse,
    citation: str,
    content_by_parent_id: Dict[int, List[LegislationContent]],
    version_id: int,
) -> List[USCContentDiff]:
    """Produces the diffs for a single classified action at a resolved citation"""
    session = PARSER_SESSION
    if act == ActionType.STRIKE_TEXT:
        return strike_text(act_obj, citation, session)
    if act == ActionType.STRIKE_TEXT_MULTIPLE:
        return strike_text(act_obj, citation, session, multiple=True)
    if act == ActionType.STRIKE_END:
        return strike_text(act_obj, citation, session, end=True)
    if act in (
        ActionType.INSERT_TEXT,
        ActionType.INSERT_TEXT_AFTER,
        ActionType.INSERT_TEXT_BEFORE,
    ):
        return insert_text(act_obj, act, citation, session)
    if act == ActionType.INSERT_TEXT_END:
        return insert_text_end(act_obj, citation, session)
    if act == ActionType.REDESIGNATE:
        return redesignate(act_obj, citation, session)
    if act == ActionType.INSERT_END:
        return insert_subsection_end(
            action, citation, content_by_parent_id, version_id, session
        )
    if act == ActionType.INSERT_SECTION_AFTER:
        # A cite of 5 parts is a whole section: /us/usc/t42/s1395
        if len(citation.split("/")) > 5:
            return insert_subsection_after(
                action, citation, content_by_parent_id, version_id, session
            )
        return insert_section_after(
            action, citation, content_by_parent_id, version_id, session
        )
    if act == ActionType.STRIKE_SUBSECTION:
        # Without a confirmed target this would strike everything around it
        target = locate_reference(
            citation, find_reference(act_obj["to_remove_section"]), session
        )
        return strike_section(target, session) if target else []
    if act == ActionType.STRIKE_PARAGRAPHS_MULTIPLE:
        diffs: List[USCContentDiff] = []
        for name in expand_references(act_obj["to_remove_sections"]):
            target = locate_reference(citation, [name], session)
            if target:
                diffs.extend(strike_section(target, session))
        return diffs
    if act == ActionType.STRIKE_SECTION_INSERT:
        target = locate_reference(citation, find_reference(act_obj["target"]), session)
        if target is None:
            return []
        return replace_section(
            action, target, content_by_parent_id, version_id, session
        )
    if act == ActionType.REPEAL:
        # Only what the clause itself cites, never what surrounds it
        return strike_section(citation, session) if action.citations else []
    if act == ActionType.REPLACE_SECTION:
        return replace_section(
            action, citation, content_by_parent_id, version_id, session
        )
    return []


def apply_action(
    content_by_parent_id: Dict[int, List[LegislationContent]],
    action: LegislationActionParse,
    parent_actions: List[LegislationActionParse],
    version_id: int,
    default_title: Optional[str] = None,
):
    """
    Applies the action to the database, we pass in the parent actions so that we can use them for the citations
    that may indicate where the changes need to go.
    """
    actions = action.actions[0]
    citation = resolve_citation(
        action, parent_actions, default_title, CONTEXT.last_title
    )
    logging.debug(f"Applying action to {citation=}", extra={"action": actions})

    diffs: List[USCContentDiff] = []
    for act, act_obj in actions.items():
        try:
            if act == ActionType.SHORT_TITLE:
                update_title(act_obj, action.legislation_version_id)
            if citation is None:
                continue
            if any(x in actions for x in SUPERSEDED_BY.get(act, [])):
                continue
            diffs.extend(
                create_diffs(
                    act, act_obj, action, citation, content_by_parent_id, version_id
                )
            )
        except Exception:
            logging.exception(f"Unexpected failure while parsing action {act_obj}")
    for diff in diffs:
        diff.legislation_content_id = action.legislation_content_id
        diff.version_id = version_id
        PARSER_SESSION.add(diff)


def recursively_extract_actions(
    content_by_parent_id: Dict[int, List[LegislationContent]],
    content: LegislationContent,
    parent_actions: List[LegislationActionParse] = [],
    version_id: int = 0,
    default_title: Optional[str] = None,
):
    """
    Depth-first traversal of bill content that extracts actions and applies them.

    For each content node with text, it:
    1. Runs determine_action() to classify the text into action types
    2. Runs parse_text_for_cite() to extract USC citations
    3. Creates a LegislationActionParse record
    4. Calls apply_action() to generate USCContentDiff records
    5. Passes the accumulated parent_actions down to children so they can
       resolve partial citations against their ancestors' full citations

    quoted-block nodes are skipped — their content is consumed by the parent
    action that references them (e.g. INSERT_END reads its quote-block child).
    """
    with LogContext(
        {
            "legislation_version": {
                "legislation_content_id": content.legislation_content_id
            }
        }
    ):
        # Check if the content is a quote block
        if content.content_type == "quoted-block":
            # Quotes are separate entities than the action that they come from
            # For our purposes, the quote insertion happens on the tag that the quote is attached to
            return
        default_title = CONTEXT.default_titles.get(
            content.legislation_content_id, default_title
        )
        new_action = None
        # Children always inherit the context, even when this text means nothing to us
        new_parents = parent_actions
        if content.content_str is not None and content.content_str.strip() != "":
            # If it has content, then we can extract actions from it
            action_dict = determine_action(content.content_str)
            cite_list = parse_text_for_cite(content.content_str, action_dict)
            if action_dict != {} or cite_list != []:
                new_action = LegislationActionParse(
                    legislation_content_id=content.legislation_content_id,
                    legislation_version_id=content.legislation_version_id,
                    actions=[action_dict],
                    citations=cite_list,
                )
                PARSER_SESSION.add(new_action)
                PARSER_SESSION.flush()
                apply_action(
                    content_by_parent_id,
                    new_action,
                    parent_actions,
                    version_id,
                    default_title,
                )
                new_parents = [*parent_actions, new_action]
            CONTEXT.last_title = (
                find_last_title(content.content_str) or CONTEXT.last_title
            )

        # Continue to recurse
        for child in content_by_parent_id[content.legislation_content_id]:
            recursively_extract_actions(
                content_by_parent_id, child, new_parents, version_id, default_title
            )


def parse_bill_for_actions(legislation_version: LegislationVersion):
    """
    Main entry point for action parsing. Given a legislation version, retrieves
    all its content from the database, builds a parent→children lookup, and
    kicks off recursive action extraction with version-filtered queries.
    """
    global PARSER_SESSION, CONTEXT
    CONTEXT = BillContext()
    if PARSER_SESSION is None:
        PARSER_SESSION = get_scoped_session()
    PARSER_SESSION.rollback()
    with LogContext(
        {
            "legislation_version": {
                "legislation_version_id": legislation_version.version_id
            }
        }
    ):
        # with PARSER_SESSION.begin():
        base_version = select(Version).where(
            Version.version_id == legislation_version.version_id
        )
        result = PARSER_SESSION.execute(base_version).first()[0]

        # These make sure we always select the correct version
        # it works by injecting this additional where clause for queries
        # involving the given table
        with QueryInjector(
            PARSER_SESSION,
            USCContent.version_id == result.base_id,
            USCContent.__table__,
        ):
            with QueryInjector(
                PARSER_SESSION,
                USCSection.version_id == result.base_id,
                USCSection.__table__,
            ), QueryInjector(
                PARSER_SESSION,
                USCChapter.version_id == result.base_id,
                USCChapter.__table__,
            ):
                # Retrieve all the content for the legislation version
                contents = get_bill_contents(legislation_version.legislation_version_id)

                contents.sort(key=lambda x: x.legislation_content_id)
                CONTEXT.default_titles = find_default_titles(contents)

                # Put into a dict by parent
                # This will constitute our traversal of the tree
                content_by_parent_id: Dict[int, List[LegislationContent]] = defaultdict(
                    list
                )
                for content in contents:
                    content_by_parent_id[content.parent_id].append(content)

                # Sort the lists now so we can proceed in a depth first manner
                for parent_id, content_list in content_by_parent_id.items():
                    content_list.sort(key=lambda x: x.legislation_content_id)

                root_content = content_by_parent_id[None]

                # Iterate over the root children
                for content in root_content:
                    recursively_extract_actions(
                        content_by_parent_id, content, [], legislation_version.version_id
                    )
                PARSER_SESSION.flush()
                PARSER_SESSION.commit()
