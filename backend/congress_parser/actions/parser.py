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
from congress_parser.actions.apply import (
    Changes,
    ClauseEditor,
    EditError,
    FailureReason,
)
from congress_parser.actions.edits import Edit, EditKind, amends_table, parse_edits
from sqlalchemy.sql import Select
from sqlalchemy import Table
from congress_parser.utils.cite_parser import (
    CiteObject,
    find_default_title,
    find_last_title,
    parse_text_for_cite,
)
from congress_db.releases import find_bill_date, get_release_for
from congress_db.session import Session, get_scoped_session

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError

import logging

from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Dict, List, Optional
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

# Increase this when the same bill would get other diffs, and parse the bills again with
# python3 -m congress_parser.importers.actions --outdated
PARSER_VERSION = 2


class BillContext:
    """What the parser has to remember while it goes through a bill"""

    def __init__(self):
        # The title of the US Code that was mentioned last
        self.last_title: Optional[str] = None
        # Titles that parts of the bill amend unless they say otherwise, by content id
        self.default_titles: Dict[int, str] = {}
        self.changes = Changes()


@dataclass(frozen=True)
class Scope:
    """What the clauses around a clause say about it, other than their citations"""

    default_title: Optional[str] = None
    # The clauses amend a table of contents
    in_table: bool = False

    def numbers_match(
        self,
        action: LegislationActionParse,
        parent_actions: List[LegislationActionParse],
    ) -> bool:
        """Whether sections have the same number in the text as in the US Code"""
        for current in [action, *reversed(parent_actions)]:
            for cite in current.citations or []:
                if cite["complete"]:
                    return bool(cite.get("by_title"))
        return True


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


def resolve_citation(
    action: LegislationActionParse,
    parent_actions: List[LegislationActionParse],
    default_title: Optional[str] = None,
    last_title: Optional[str] = None,
    location: bool = False,
) -> Optional[str]:
    """
    Combines the action's partial cite with those of its parents, stopping at the
    nearest complete cite. Returns None if there isn't enough context, or if the text
    names a section of an Act without saying where that is in the US Code.

    default_title is the one that sections belong to when nothing around them says so,
    last_title the one that was mentioned last. With location, the result is only where
    the action makes its edits, without the first part that it edits.
    """
    partial = ""
    relative_to = None
    # Whether the partial cite starts with a subsection, which is always directly below
    # the section, whatever part of it the parents are about
    from_section = False
    for current in [action, *reversed(parent_actions)]:
        if not current.citations:
            continue
        cite: CiteObject = current.citations[0]
        own = cite["cite"]
        if location and current is action:
            own = cite.get("location", own)
        if cite["complete"]:
            if relative_to == "context" and not cite.get("by_title"):
                # The numbers are those of the Act that the parent cites
                return None
            depth = 4 if relative_to else 5 if from_section else None
            return "/".join(own.split("/")[:depth]) + partial
        if cite.get("relative_to") == "act":
            return None
        if relative_to:
            # We already know the section, so only the title matters now
            continue
        relative_to = cite.get("relative_to")
        if from_section:
            own = "/".join(own.split("/")[:2]) if relative_to else ""
        partial = own + partial
        from_section = from_section or bool(own and cite.get("from_section"))
    title = {"title": last_title, "context": default_title}.get(relative_to)
    return f"/us/usc/t{title}{partial}" if title else None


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


def apply_action(
    content_by_parent_id: Dict[int, List[LegislationContent]],
    action: LegislationActionParse,
    parent_actions: List[LegislationActionParse],
    version_id: int,
    edits: List[Edit],
    scope: Scope,
) -> List[EditError]:
    """
    Applies the edits that the clause makes to the database. We pass in the parent actions
    so that we can use them for the citations that may indicate where the changes need to
    go. Returns why edits could not be made, if any.
    """
    titles = {"default_title": scope.default_title, "last_title": CONTEXT.last_title}
    base = resolve_citation(action, parent_actions, location=True, **titles)
    cited = resolve_citation(action, parent_actions, **titles)
    if scope.in_table:
        return [EditError(FailureReason.TABLE_OF_CONTENTS)]
    if base is None or cited is None:
        return [EditError(FailureReason.CITE_UNRESOLVED)]
    if len(base.split("/")) < 5 and not scope.numbers_match(action, parent_actions):
        # The sections of an Act don't have the numbers of the title that it is in
        return [EditError(FailureReason.CITE_UNRESOLVED, base)]

    editor = ClauseEditor(
        PARSER_SESSION,
        CONTEXT.changes,
        content_by_parent_id,
        action.legislation_content_id,
        version_id,
    )
    failures: List[EditError] = []
    for edit in edits:
        logging.debug(f"Applying {edit=} to {base=}")
        if edit.kind == EditKind.REPEAL and not (action.citations or edit.target):
            # Only what the clause itself cites, never what surrounds it
            failures.append(EditError(FailureReason.CITE_UNRESOLVED))
            continue
        try:
            editor.apply(edit, base, cited)
        except EditError as error:
            failures.append(error)
        except SQLAlchemyError:
            # The transaction is lost, so there is no point in going on
            raise
        except Exception as error:
            logging.exception(f"Unexpected failure while applying {edit}")
            failures.append(EditError(FailureReason.UNEXPECTED, repr(error)[:200]))
    PARSER_SESSION.add_all(editor.diffs.values())
    return failures


def recursively_extract_actions(
    content_by_parent_id: Dict[int, List[LegislationContent]],
    content: LegislationContent,
    parent_actions: List[LegislationActionParse] = [],
    version_id: int = 0,
    scope: Scope = Scope(),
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
        if content.legislation_content_id in CONTEXT.default_titles:
            title = CONTEXT.default_titles[content.legislation_content_id]
            scope = replace(scope, default_title=title)
        new_action = None
        # Children always inherit the context, even when this text means nothing to us
        new_parents = parent_actions
        if content.content_str is not None and content.content_str.strip() != "":
            # If it has content, then we can extract actions from it
            action_dict = determine_action(content.content_str)
            cite_list = parse_text_for_cite(content.content_str, action_dict)
            edits = parse_edits(content.content_str)
            if amends_table(content.content_str):
                scope = replace(scope, in_table=True)
            elif cite_list and cite_list[0]["complete"]:
                scope = replace(scope, in_table=False)
            if action_dict != {} or cite_list != [] or edits:
                new_action = LegislationActionParse(
                    legislation_content_id=content.legislation_content_id,
                    legislation_version_id=content.legislation_version_id,
                    actions=[action_dict],
                    citations=cite_list,
                )
                PARSER_SESSION.add(new_action)
                PARSER_SESSION.flush()
                if ActionType.SHORT_TITLE in action_dict:
                    update_title(
                        action_dict[ActionType.SHORT_TITLE],
                        content.legislation_version_id,
                    )
                failures = apply_action(
                    content_by_parent_id,
                    new_action,
                    parent_actions,
                    version_id,
                    edits,
                    scope,
                )
                if failures:
                    new_action.failures = [
                        {"reason": x.reason.value, "detail": x.detail} for x in failures
                    ]
                new_parents = [*parent_actions, new_action]
            CONTEXT.last_title = (
                find_last_title(content.content_str) or CONTEXT.last_title
            )

        # Continue to recurse
        for child in content_by_parent_id[content.legislation_content_id]:
            recursively_extract_actions(
                content_by_parent_id, child, new_parents, version_id, scope
            )


def clear_parsed_bill(legislation_version: LegislationVersion, session) -> None:
    """Removes what the parser stored for the bill, including what it adds to the US Code"""
    for model in [USCContentDiff, USCContent, USCSection]:
        session.execute(
            delete(model)
            .where(model.version_id == legislation_version.version_id)
            .execution_options(synchronize_session=False)
        )
    session.execute(
        delete(LegislationActionParse)
        .where(
            LegislationActionParse.legislation_version_id
            == legislation_version.legislation_version_id
        )
        .execution_options(synchronize_session=False)
    )


def set_parse_result(
    legislation_version: LegislationVersion, session, error: Optional[str] = None
) -> None:
    session.execute(
        update(LegislationVersion)
        .where(
            LegislationVersion.legislation_version_id
            == legislation_version.legislation_version_id
        )
        .values(parser_version=PARSER_VERSION, parsed_at=func.now(), parse_error=error)
        .execution_options(synchronize_session=False)
    )


def parse_bill_for_actions(
    legislation_version: LegislationVersion, *, update_release: bool = False
) -> bool:
    """
    Main entry point for action parsing. Given a legislation version, retrieves
    all its content from the database, builds a parent→children lookup, and
    kicks off recursive action extraction with version-filtered queries.

    Replaces what an earlier run stored. That is one transaction, so if this fails the
    earlier result stays. Returns whether it succeeded: one bad bill should not stop the
    others.

    With update_release, the bill is compared with the US Code of its own date, instead
    of the release that was the latest one when it was imported.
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
        try:
            # Two runs at the same time would store everything twice
            query = (
                select(LegislationVersion.legislation_version_id)
                .where(
                    LegislationVersion.legislation_version_id
                    == legislation_version.legislation_version_id
                )
                .with_for_update(skip_locked=True)
            )
            row = PARSER_SESSION.execute(query).first()
            if row is None:
                logging.warning("Bill is already being parsed")
                PARSER_SESSION.rollback()
                return False
            version = PARSER_SESSION.get(Version, legislation_version.version_id)
            if version.base_id is None:
                raise ValueError("The version of the bill is a US Code release")
            if update_release:
                bill_date = find_bill_date(PARSER_SESSION, legislation_version)
                release = get_release_for(PARSER_SESSION, bill_date)
                version.base_id = release.version_id
            clear_parsed_bill(legislation_version, PARSER_SESSION)
            _parse_contents(legislation_version, version.base_id)
            set_parse_result(legislation_version, PARSER_SESSION)
            PARSER_SESSION.commit()
            return True
        except Exception as error:
            logging.exception("Could not parse the actions of the bill")
            PARSER_SESSION.rollback()
            set_parse_result(
                legislation_version, PARSER_SESSION, f"{type(error).__name__}: {error}"[:1000]
            )
            PARSER_SESSION.commit()
            return False


def parse_version(legislation_version_id: int, update_release: bool) -> bool:
    """For use in other processes, which can only be given functions of a module"""
    session = Session()
    try:
        version = session.get(LegislationVersion, legislation_version_id)
        if version is None:
            return False
        session.expunge(version)
    finally:
        session.close()
    return parse_bill_for_actions(version, update_release=update_release)


def _parse_contents(legislation_version: LegislationVersion, base_id: int) -> None:
    # These make sure we always select the correct version
    # it works by injecting this additional where clause for queries
    # involving the given table
    with QueryInjector(
        PARSER_SESSION, USCContent.version_id == base_id, USCContent.__table__
    ), QueryInjector(
        PARSER_SESSION, USCSection.version_id == base_id, USCSection.__table__
    ), QueryInjector(
        PARSER_SESSION, USCChapter.version_id == base_id, USCChapter.__table__
    ):
        # Retrieve all the content for the legislation version
        contents = get_bill_contents(legislation_version.legislation_version_id)

        contents.sort(key=lambda x: x.legislation_content_id)
        CONTEXT.default_titles = find_default_titles(contents)

        # Put into a dict by parent
        # This will constitute our traversal of the tree
        content_by_parent_id: Dict[int, List[LegislationContent]] = defaultdict(list)
        for content in contents:
            content_by_parent_id[content.parent_id].append(content)

        # Iterate over the root children, depth first
        for content in list(content_by_parent_id[None]):
            recursively_extract_actions(
                content_by_parent_id, content, [], legislation_version.version_id
            )
        PARSER_SESSION.flush()
