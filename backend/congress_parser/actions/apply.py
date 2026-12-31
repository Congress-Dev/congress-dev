"""
Applies the edits of a bill clause to the US Code, which produces its diffs.

Every edit either changes something or raises an EditError that says why it couldn't.
Nothing is guessed: a diff in the wrong place is worse than none.
"""

import re
from collections import defaultdict
from dataclasses import replace
from enum import Enum
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from congress_db.models import (
    LegislationContent,
    USCChapter,
    USCContent,
    USCContentDiff,
    USCSection,
)
from congress_parser.actions.edits import Anchor, AnchorKind, Edit, EditKind
from congress_parser.actions.utils import Reference, find_spans, replace_span

# "/us/usc/t42/s1395" has this many parts
SECTION_DEPTH = 5
STRUCK = {"content_str": "", "heading": "", "section_display": ""}
# Text that continues the content after its children
CONTINUATION = "continuation"


class FailureReason(str, Enum):
    """Why an amendment has no diff"""

    # The clause amends something, but its wording isn't one that we know
    NO_ACTION_MATCH = "NO_ACTION_MATCH"
    # It isn't clear which part of the US Code the clause is about
    CITE_UNRESOLVED = "CITE_UNRESOLVED"
    USC_SECTION_NOT_FOUND = "USC_SECTION_NOT_FOUND"
    # The section exists, but not the part of it
    PARENT_CONTENT_NOT_FOUND = "PARENT_CONTENT_NOT_FOUND"
    TARGET_TEXT_NOT_FOUND = "TARGET_TEXT_NOT_FOUND"
    # It's there more than once, and the clause doesn't say which one
    TARGET_TEXT_AMBIGUOUS = "TARGET_TEXT_AMBIGUOUS"
    # The new text is there already, from another clause or because it has become law
    ALREADY_DONE = "ALREADY_DONE"
    # The new text isn't in the bill, or not where we expect it
    NO_QUOTED_TEXT = "NO_QUOTED_TEXT"
    # We don't store tables of contents or, in this release, statutory notes
    TABLE_OF_CONTENTS = "TABLE_OF_CONTENTS"
    STATUTORY_NOTE = "STATUTORY_NOTE"
    # We know what it means, but can't do it
    UNSUPPORTED = "UNSUPPORTED"
    UNEXPECTED = "UNEXPECTED"


class EditError(Exception):
    def __init__(self, reason: FailureReason, detail: str = ""):
        super().__init__(f"{reason.value}: {detail}")
        self.reason = reason
        self.detail = detail


def get_designation(section_display: Optional[str]) -> str:
    """Bare designation as used in idents: "(d)" -> "d", "Sec. 10A." -> "10A" """
    display = re.sub(r"^\s*sec(?:tion|\.)?\s+", "", section_display or "", flags=re.I)
    return re.sub(r"[^\w-]", "", display)


def get_section_key(number: str) -> Tuple:
    """Sorts section numbers the way the US Code does: 45, 45A, 45B, 46"""
    return tuple(
        (0, int(x), "") if x.isdigit() else (1, 0, x.lower())
        for x in re.findall(r"\d+|[A-Za-z]+", number or "")
    )


def find_content(citation: str, session: "Session") -> Optional[USCContent]:
    query = select(USCContent).where(USCContent.usc_ident == citation)
    return session.execute(query).scalars().first()


def find_content_tree(citation: str, session: "Session") -> List[USCContent]:
    """The cited content and everything below it, in the order that it is read"""
    query = select(USCContent).where(
        or_(
            USCContent.usc_ident == citation,
            USCContent.usc_ident.like(f"{citation}/%"),
        )
    )
    contents = list(session.execute(query).scalars().all())
    root = min(
        (x for x in contents if x.usc_ident == citation),
        key=lambda x: x.usc_content_id,
        default=None,
    )
    if root is None:
        return []
    children: Dict[int, List[USCContent]] = defaultdict(list)
    for content in contents:
        children[content.parent_id].append(content)
    result: List[USCContent] = []
    pending = [root]
    while pending:
        content = pending.pop()
        result.append(content)
        pending.extend(
            sorted(
                children[content.usc_content_id],
                key=lambda x: (x.order_number or 0, x.usc_content_id),
                reverse=True,
            )
        )
    return result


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
            content_type.notlike(f"%{CONTINUATION}"), content_type.notlike("%}proviso")
        )
    return session.execute(query).scalars().first()


class Changes:
    """
    The diffs of a whole bill.

    Several clauses can edit the same content, while the views show one diff for it. So
    each edit starts from the result of the earlier ones, and all diffs of the same
    content get that same result.
    """

    def __init__(self):
        self.by_content: Dict[int, List[USCContentDiff]] = defaultdict(list)
        # Idents of content by the designation that the bill gave it, and None for the
        # ones that nothing has anymore
        self.redesignated: Dict[str, Optional[str]] = {}
        self.chapter_ids: Dict[str, int] = {}

    def get_ident(self, citation: str) -> Optional[str]:
        """What the cite is in the US Code, before the bill redesignated anything"""
        parts = citation.split("/")
        for length in range(len(parts), SECTION_DEPTH - 1, -1):
            prefix = "/".join(parts[:length])
            if prefix in self.redesignated:
                ident = self.redesignated[prefix]
                return ident and "/".join([ident, *parts[length:]])
        return citation

    def redesignate(self, renamed: Dict[str, str]) -> None:
        """Takes the ident of everything that got a new name, by that new cite"""
        vacated = {self.cite_of(x) for x in renamed.values()}
        self.redesignated.update({x: None for x in vacated})
        self.redesignated.update(renamed)

    def cite_of(self, ident: str) -> str:
        names = [x for x, y in self.redesignated.items() if y == ident]
        return names[0] if names else ident

    def get(self, content: USCContent, name: str) -> str:
        """The value as it is after the edits so far"""
        for diff in self.by_content[content.usc_content_id][-1:]:
            value = getattr(diff, name)
            if value is not None:
                return value
        return getattr(content, name) or ""


class ClauseEditor:
    """Applies the edits of one clause and collects their diffs"""

    def __init__(
        self,
        session: "Session",
        changes: Changes,
        content_by_parent_id: Dict[int, List[LegislationContent]],
        legislation_content_id: int,
        version_id: int,
    ):
        self.session = session
        self.changes = changes
        self.content_by_parent_id = content_by_parent_id
        self.version_id = version_id
        self.legislation_content_id = legislation_content_id
        self.diffs: Dict[int, USCContentDiff] = {}
        # A clause has a quoted-block for each edit that needs one, in the same order
        self.blocks = [
            x
            for x in content_by_parent_id.get(legislation_content_id, [])
            if x.content_type == "quoted-block"
        ]

    # Reading and changing the US Code

    def get_chapter_id(self, citation: str) -> int:
        """The title that a cite like /us/usc/t42/s1395 is in"""
        title = citation.split("/")[3][1:]
        if title not in self.changes.chapter_ids:
            query = select(USCChapter).where(
                func.lower(USCChapter.short_title) == title.lower().zfill(2)
            )
            chapter = self.session.execute(query).scalars().first()
            if chapter is None:
                raise EditError(FailureReason.USC_SECTION_NOT_FOUND, f"title {title}")
            self.changes.chapter_ids[title] = chapter.usc_chapter_id
        return self.changes.chapter_ids[title]

    def change(self, content: USCContent, **values: str) -> None:
        """Records new values for some fields of the content"""
        diffs = self.changes.by_content[content.usc_content_id]
        diff = self.diffs.get(content.usc_content_id)
        if diff is None:
            diff = USCContentDiff(
                usc_content_id=content.usc_content_id,
                usc_section_id=content.usc_section_id,
                usc_chapter_id=self.get_chapter_id(content.usc_ident),
                version_id=self.version_id,
                legislation_content_id=self.legislation_content_id,
            )
            for name in STRUCK:
                setattr(diff, name, getattr(diffs[-1], name) if diffs else None)
            self.diffs[content.usc_content_id] = diff
            diffs.append(diff)
        for name, value in values.items():
            for other in diffs:
                setattr(other, name, value)

    def strike(self, contents: List[USCContent]) -> None:
        for content in contents:
            self.change(content, **STRUCK)

    def get_tree(self, citation: str) -> List[USCContent]:
        """The cited content and everything below it. Fails if it doesn't exist."""
        ident = self.changes.get_ident(citation)
        contents = find_content_tree(ident, self.session) if ident else []
        if contents:
            return contents
        parts = citation.split("/")
        if "note" in parts:
            raise EditError(FailureReason.STATUTORY_NOTE, citation)
        if len(parts) < SECTION_DEPTH:
            raise EditError(FailureReason.CITE_UNRESOLVED, citation)
        section = "/".join(parts[:SECTION_DEPTH])
        if len(parts) == SECTION_DEPTH or find_content(section, self.session) is None:
            raise EditError(FailureReason.USC_SECTION_NOT_FOUND, section)
        raise EditError(FailureReason.PARENT_CONTENT_NOT_FOUND, citation)

    def locate(self, citation: str, path: List[str], *, climb: bool = False) -> str:
        """
        Finds the ident for a reference like "paragraph (2)" in a clause that was
        resolved to the given citation. The citation may already include it, contain it,
        or point at one of its siblings when the clause edits several of them. With
        climb, it can be in anything around the citation, up to the section.
        """
        if not path:
            return citation
        suffix = "/" + "/".join(path)
        parts = citation.split("/")
        candidates = [citation + suffix]
        if citation.endswith(suffix) and len(parts) > SECTION_DEPTH:
            candidates.insert(0, citation)
        shortest = SECTION_DEPTH if climb else max(SECTION_DEPTH, len(parts) - 1)
        for length in range(len(parts) - 1, shortest - 1, -1):
            candidates.append("/".join(parts[:length]) + suffix)
        for candidate in candidates:
            ident = self.changes.get_ident(candidate)
            if ident and find_content(ident, self.session):
                return candidate
        self.get_tree("/".join(parts[:SECTION_DEPTH]))
        raise EditError(FailureReason.PARENT_CONTENT_NOT_FOUND, citation + suffix)

    def locate_parts(self, edit: Edit, base: str, cited: str) -> List[str]:
        """The idents of everything that the target of the edit names"""
        assert edit.target is not None
        if not edit.target.parts:
            raise EditError(FailureReason.NO_ACTION_MATCH, "unclear range")
        base = self.locate(base, edit.within, climb=True)
        result = []
        for part in edit.target.parts:
            if part.level == "section":
                result.append(self.locate_section(part, edit.target.parts[0], cited))
            else:
                result.append(self.locate(base, part.path))
        return result

    def locate_section(self, part: Reference, first: Reference, cited: str) -> str:
        """
        The cite has the US Code number of the first section. The others are only known
        if that is also its number in the bill.
        """
        parts = cited.split("/")
        if len(parts) < SECTION_DEPTH:
            raise EditError(FailureReason.CITE_UNRESOLVED, cited)
        if part is not first:
            if parts[4] != f"s{first.path[0]}":
                raise EditError(FailureReason.CITE_UNRESOLVED, f"section {part.path[0]}")
            parts = [*parts[:4], f"s{part.path[0]}", *part.path[1:]]
        elif len(part.path) == 1:
            parts = parts[:SECTION_DEPTH]
        citation = "/".join(parts)
        self.get_tree(citation)
        return citation

    # New text and content

    def take_block(self) -> LegislationContent:
        if not self.blocks:
            raise EditError(FailureReason.NO_QUOTED_TEXT)
        return self.blocks.pop(0)

    def get_children(self, content: LegislationContent) -> List[LegislationContent]:
        return self.content_by_parent_id.get(content.legislation_content_id, [])

    def render(self, content: LegislationContent) -> str:
        """The content and everything below it as running text"""
        heading = f"{content.heading.strip()}.-" if content.heading else ""
        own = f"{heading}{(content.content_str or '').strip()}"
        display = content.section_display if content.content_type != "quoted-block" else ""
        parts = [display, own, *map(self.render, self.get_children(content))]
        return " ".join(x.strip() for x in parts if x and x.strip())

    def insert_tree(
        self,
        parent: USCContent,
        order_number: int,
        content: LegislationContent,
        designation: Optional[str] = None,
    ) -> None:
        """Creates the content, then everything below it"""
        # Some content, such as flush text, has no designation at all
        designation = (
            designation
            or get_designation(content.section_display)
            or content.content_type
        )
        # Use empty heading/content for now
        # When we create the diffs we add all the content, so the frontend will highlight it correctly
        new_content = USCContent(
            usc_ident=f"{parent.usc_ident}/{designation}",
            usc_section_id=parent.usc_section_id,
            content_type=content.content_type,
            parent_id=parent.usc_content_id,
            order_number=order_number,
            heading=None,
            content_str=None,
            version_id=self.version_id,
        )
        self.session.add(new_content)
        self.session.flush()
        self.change(
            new_content,
            heading=content.heading,
            content_str=content.content_str,
            section_display=content.section_display,
        )
        for index, child in enumerate(self.get_children(content)):
            self.insert_tree(new_content, index, child)

    def insert_contents(
        self,
        contents: List[LegislationContent],
        parent: USCContent,
        sibling: Optional[USCContent] = None,
        *,
        before: bool = False,
    ) -> None:
        """Inserts bill content below the parent, next to the sibling or else at the end"""
        last_child = find_last_child(parent, self.session)
        # A new paragraph goes before the text that follows the list
        sibling = sibling or find_last_child(parent, self.session, skip_text=True)
        # In the middle, everything shares the order of the next existing child, because
        # counting up would move the new content past it. The views put changed content
        # first in a tie, and new content is otherwise in order of its id.
        is_last = not before and (
            last_child is None
            or (
                sibling is not None
                and sibling.usc_content_id == last_child.usc_content_id
            )
        )
        order_number = (sibling.order_number or 0) + (not before) if sibling else 0
        for index, content in enumerate(contents):
            self.insert_tree(parent, order_number + (index if is_last else 0), content)

    def insert_section(self, content: LegislationContent, sibling: USCSection) -> None:
        """Creates a section next to another one"""
        number = get_designation(content.section_display)
        if content.content_type != "section" or not number:
            raise EditError(FailureReason.UNSUPPORTED, f"new {content.content_type}")
        ident = f"{sibling.usc_ident.rsplit('/', 1)[0]}/s{number}"
        section = USCSection(
            usc_ident=ident,
            parent_id=sibling.parent_id,
            heading=content.heading,
            number=number,
            version_id=self.version_id,
            section_display=content.section_display,
            usc_chapter_id=sibling.usc_chapter_id,
            content_type="section",
        )
        self.session.add(section)
        self.session.flush()
        root = USCContent(
            usc_ident=ident,
            usc_section_id=section.usc_section_id,
            content_type="{http://xml.house.gov/schemas/uslm/1.0}section",
            parent_id=None,
            order_number=0,
            heading=content.heading,
            content_str=None,
            version_id=self.version_id,
        )
        self.session.add(root)
        self.session.flush()
        if content.content_str:
            self.change(root, content_str=content.content_str)
        for index, child in enumerate(self.get_children(content)):
            self.insert_tree(root, index, child)

    def insert_sections(
        self, contents: List[LegislationContent], citation: str
    ) -> None:
        """
        Inserts sections next to the cited one. With only a title, each goes after the
        section with the closest lower number.
        """
        if not contents:
            raise EditError(FailureReason.NO_QUOTED_TEXT)
        for content in contents:
            if content.content_type != "section":
                raise EditError(FailureReason.UNSUPPORTED, f"new {content.content_type}")
        if len(citation.split("/")) >= SECTION_DEPTH:
            query = select(USCSection).where(USCSection.usc_ident == citation)
            sibling = self.session.execute(query).scalars().first()
            if sibling is None:
                raise EditError(FailureReason.USC_SECTION_NOT_FOUND, citation)
            for content in contents:
                self.insert_section(content, sibling)
            return
        query = select(USCSection).where(USCSection.usc_ident.like(f"{citation}/s%"))
        sections = [
            x
            for x in self.session.execute(query).scalars().all()
            # Subtitles start with an "s" too
            if re.fullmatch(r"s\d[^/]*", x.usc_ident.split("/", 4)[4])
        ]
        for content in contents:
            key = get_section_key(get_designation(content.section_display))
            keys = [(get_section_key(x.number), x.usc_section_id, x) for x in sections]
            if any(x[0] == key for x in keys):
                raise EditError(FailureReason.UNSUPPORTED, "section already exists")
            lower = [x for x in keys if x[0] < key]
            if not lower:
                raise EditError(FailureReason.USC_SECTION_NOT_FOUND, citation)
            self.insert_section(content, max(lower)[2])

    # Finding text

    def get_scope(self, edit: Edit, value: str) -> Tuple[int, int]:
        """The part of the text that the edit is limited to"""
        if edit.sentence is None:
            return 0, len(value)
        sentences = find_sentences(value)
        try:
            return sentences[edit.sentence]
        except IndexError:
            return 0, 0

    def find_text(
        self, edit: Edit, contents: List[USCContent], anchor: Anchor, text: str
    ) -> List[Tuple[USCContent, str, int, int]]:
        """
        Where the text is: the content, which of its fields, and the span in that.

        Unless the edit is for all of them that is one place: in the content itself, then
        in its heading, and failing that in whichever of its descendants has the text,
        provided there is exactly one.
        """
        places = []
        fields = ["heading"] if edit.in_heading else ["content_str", "heading"]
        for content in contents[:1] if edit.only_own_text else contents:
            for name in fields:
                value = self.changes.get(content, name)
                start, end = self.get_scope(edit, value)
                if name == "heading":
                    # Bills write headings in capitals
                    spans = find_spans(text.lower(), value.lower())
                else:
                    spans = find_spans(text, value[start:end])
                    spans = [(x + start, y + start) for x, y in spans]
                if anchor.at_end:
                    spans = [x for x in spans if not value[x[1] :].strip()]
                if spans:
                    places.append((content, name, spans))
                    if not anchor.everywhere:
                        break
        if anchor.everywhere and places:
            return [
                (content, name, *span)
                for content, name, spans in places
                for span in spans
            ]
        if anchor.index is not None:
            # Counted over everything that is cited
            spans = [
                (content, name, *span)
                for content, name, found in places
                for span in found
            ]
            if -len(spans) <= anchor.index < len(spans):
                return [spans[anchor.index]]
        elif places and (
            len(places) == 1
            or places[0][0].usc_content_id == contents[0].usc_content_id
        ):
            content, name, spans = places[0]
            return [(content, name, *spans[-1 if anchor.at_end else 0])]
        elif places and anchor.at_end:
            # Only what the whole thing ends with
            content, name, spans = places[-1]
            if content.usc_content_id == contents[-1].usc_content_id:
                return [(content, name, *spans[-1])]
        reason = (
            FailureReason.TARGET_TEXT_AMBIGUOUS
            if places
            else FailureReason.TARGET_TEXT_NOT_FOUND
        )
        raise EditError(reason, f"{contents[0].usc_ident}: {text[:100]}")

    def find_ending(
        self, contents: List[USCContent], marks: str
    ) -> Tuple[USCContent, str, int, int]:
        """The punctuation at the end of the content, or else of its last descendant"""
        for content in [contents[0], contents[-1]]:
            value = self.changes.get(content, "content_str").rstrip()
            if value and value.endswith(marks):
                return content, "content_str", len(value) - len(marks), len(value)
        raise EditError(
            FailureReason.TARGET_TEXT_NOT_FOUND, f"{contents[0].usc_ident}: {marks}"
        )

    def find_anchor(
        self, edit: Edit, contents: List[USCContent], anchor: Anchor
    ) -> List[Tuple[USCContent, str, int, int]]:
        """Where the anchor is, for the kinds that are a piece of text"""
        if anchor.kind == AnchorKind.TEXT:
            return self.find_text(edit, contents, anchor, anchor.texts[0])
        if anchor.kind == AnchorKind.ENDING:
            return [self.find_ending(contents, anchor.texts[0])]
        if anchor.kind == AnchorKind.PUNCTUATION:
            # "the period" is the one at the end, or else the only one
            mark = anchor.texts[0]
            try:
                return [self.find_ending(contents, mark)]
            except EditError:
                value = self.changes.get(contents[0], "content_str")
                if value.count(mark) != 1:
                    raise
                start = value.index(mark)
                return [(contents[0], "content_str", start, start + len(mark))]
        if anchor.kind == AnchorKind.SENTENCE:
            value = self.changes.get(contents[0], "content_str")
            sentences = find_sentences(value)
            assert anchor.index is not None
            if -len(sentences) <= anchor.index < len(sentences):
                return [(contents[0], "content_str", *sentences[anchor.index])]
            raise EditError(
                FailureReason.TARGET_TEXT_NOT_FOUND,
                f"{contents[0].usc_ident}: sentence {anchor.index}",
            )
        raise EditError(FailureReason.UNSUPPORTED, anchor.kind.value)

    # The edits

    def replace_places(
        self, places: List[Tuple[USCContent, str, int, int]], new_text: str
    ) -> None:
        # From the back, so that the other positions stay valid
        for content, name, start, end in reversed(places):
            value = self.changes.get(content, name)
            self.change(content, **{name: replace_span(value, start, end, new_text)})

    def strike_text(self, edit: Edit, contents: List[USCContent]) -> None:
        target = edit.target
        assert target is not None
        if edit.new is None:
            new_texts, children = [""], []
        elif edit.new.texts:
            new_texts, children = edit.new.texts, []
        else:
            block = self.take_block()
            new_texts, children = [self.render(block)], self.get_children(block)

        if target.kind == AnchorKind.HEADING:
            self.change(contents[0], heading=new_texts[0])
            return
        if edit.through is not None:
            self.strike_through(edit, contents, new_texts[0])
            return
        if target.kind != AnchorKind.TEXT:
            self.replace_places(self.find_anchor(edit, contents, target), new_texts[0])
            return
        if len(new_texts) == 1:
            new_texts = new_texts * len(target.texts)
        if len(new_texts) != len(target.texts):
            raise EditError(FailureReason.NO_ACTION_MATCH, "texts don't pair up")
        found = [
            (self.find_text(edit, contents, target, old), new)
            for old, new in zip(target.texts, new_texts)
        ]
        if children and len(found) == 1 and len(found[0][0]) == 1:
            # When nothing follows the struck text, the new parts can be real ones
            [(content, name, _, end)] = found[0][0]
            is_last = not self.changes.get(content, name)[end:].strip()
            block = self.content_by_id(children[0].parent_id)
            if is_last and name == "content_str" and (block.content_str or "").strip():
                self.replace_places(found[0][0], block.content_str.strip())
                self.insert_contents(children, content)
                return
        for index, (places, new) in enumerate(found):
            if index:
                # The texts before this one can have moved it
                places = self.find_text(edit, contents, target, target.texts[index])
            self.replace_places(places, new)

    def content_by_id(self, legislation_content_id: int) -> LegislationContent:
        siblings = self.content_by_parent_id.get(self.legislation_content_id, [])
        return next(
            x for x in siblings if x.legislation_content_id == legislation_content_id
        )

    def strike_through(
        self, edit: Edit, contents: List[USCContent], new_text: str
    ) -> None:
        """Strikes from one text up to and including another, across content if needed"""
        assert edit.target is not None and edit.through is not None
        if edit.target.kind == AnchorKind.PARTS:
            raise EditError(FailureReason.UNSUPPORTED, "parts and all that follows")
        [(first, name, start, _), *_] = self.find_anchor(edit, contents, edit.target)
        value = self.changes.get(first, name)
        _, limit = self.get_scope(edit, value)
        ids = [x.usc_content_id for x in contents]
        position = ids.index(first.usc_content_id)
        through = edit.through

        if name == "heading" or edit.sentence is not None:
            # Doesn't leave the heading or the sentence
            end = limit
            if through.kind == AnchorKind.TEXT:
                spans = find_spans(through.texts[0].lower(), value[start:].lower())
                if not spans:
                    raise EditError(
                        FailureReason.TARGET_TEXT_NOT_FOUND, through.texts[0][:100]
                    )
                end = start + spans[0][1]
            self.replace_places([(first, name, start, end)], new_text)
            return

        last, last_end = contents[-1], None
        if through.kind == AnchorKind.TEXT:
            for content in contents[position:]:
                offset = start if content is first else 0
                text = self.changes.get(content, "content_str")
                spans = find_spans(through.texts[0], text[offset:])
                if spans:
                    index = through.index or 0
                    span = spans[index] if index < len(spans) else spans[-1]
                    last, last_end = content, offset + span[1]
                    break
            else:
                raise EditError(
                    FailureReason.TARGET_TEXT_NOT_FOUND,
                    f"{contents[0].usc_ident}: {through.texts[0][:100]}",
                )
        elif through.kind in (AnchorKind.ENDING, AnchorKind.PUNCTUATION):
            mark = through.texts[0]
            rest = value[start:].rstrip()
            if rest.endswith(mark):
                last, last_end = first, start + len(rest)
            elif through.kind == AnchorKind.PUNCTUATION and mark in rest:
                last, last_end = first, start + rest.index(mark) + 1
            else:
                last, _, _, last_end = self.find_ending(contents[-1:], mark)
        elif through.kind != AnchorKind.END:
            raise EditError(FailureReason.UNSUPPORTED, "all that follows through a part")

        if last is first:
            end = len(value) if last_end is None else last_end
            self.replace_places([(first, name, start, end)], new_text)
            return
        remaining = ""
        if last_end is not None:
            remaining = self.changes.get(last, "content_str")[last_end:]
        self.replace_places([(first, name, start, len(value))], new_text)
        self.strike(contents[position + 1 : ids.index(last.usc_content_id) + 1])
        if remaining.strip():
            self.change(last, content_str=remaining.lstrip())

    def is_next_to(
        self, text: str, place: Tuple[USCContent, str, int, int], before: bool
    ) -> bool:
        """Whether the text is already before or after the place"""
        content, name, start, end = place
        value = self.changes.get(content, name)
        for found_start, found_end in find_spans(text, value):
            between = value[found_end:start] if before else value[end:found_start]
            in_order = found_end <= start if before else found_start >= end
            if in_order and not between.strip():
                return True
        return False

    def insert_text(self, edit: Edit, contents: List[USCContent], text: str) -> None:
        """Inserts text next to some existing text"""
        assert edit.target is not None
        places = [
            x
            for x in self.find_anchor(edit, contents, edit.target)
            if not self.is_next_to(text, x, edit.before)
        ]
        if not places:
            raise EditError(FailureReason.ALREADY_DONE, contents[0].usc_ident)
        for content, name, start, end in reversed(places):
            value = self.changes.get(content, name)
            if edit.before:
                space = "" if value[start] in ",.;:)" else " "
                before = value[:start]
                if before and not before[-1].isspace() and text[0] not in ",.;:)":
                    # Before a mark that is attached to the last word
                    before += " " if before[-1] not in "(-" else ""
                result = f"{before}{text}{space}{value[start:]}"
            else:
                space = "" if text[0] in ",.;:)" else " "
                result = f"{value[:end]}{space}{text}{value[end:]}"
            self.change(content, **{name: result})

    def append(self, edit: Edit, base: str) -> None:
        assert edit.new is not None
        if edit.new.texts:
            contents = self.get_tree(base)
            root = contents[0]
            text = edit.new.texts[0]
            if len(contents) == 1:
                current = self.changes.get(root, "content_str")
                self.change(root, content_str=f"{current} {text}".strip())
                return
            last = find_last_child(root, self.session)
            if (last.content_type or "").endswith(CONTINUATION):
                current = self.changes.get(last, "content_str")
                self.change(last, content_str=f"{current} {text}".strip())
                return
            # Text after a list doesn't belong to the last item
            order_number = (last.order_number or 0) + 1
            self.insert_tree(
                root,
                order_number,
                LegislationContent(
                    legislation_content_id=-1,
                    content_type=CONTINUATION,
                    content_str=text,
                ),
            )
            return
        block = self.take_block()
        contents = self.get_children(block)
        if contents and contents[0].content_type == "section":
            if len(base.split("/")) >= SECTION_DEPTH:
                raise EditError(FailureReason.UNSUPPORTED, "section in a section")
            self.insert_sections(contents, base)
            return
        tree = self.get_tree(base)
        if contents:
            self.insert_contents(contents, tree[0])
        elif (block.content_str or "").strip():
            self.append(Edit(edit.kind, new=type(edit.new)([block.content_str])), base)
        else:
            raise EditError(FailureReason.NO_QUOTED_TEXT)

    def insert(self, edit: Edit, base: str, cited: str) -> None:
        assert edit.target is not None and edit.new is not None
        if edit.target.kind == AnchorKind.PARTS:
            if edit.new.texts:
                raise EditError(FailureReason.UNSUPPORTED, "text next to a part")
            target = self.locate_parts(edit, base, cited)[-1]
            contents = self.get_children(self.take_block())
            if not contents:
                raise EditError(FailureReason.NO_QUOTED_TEXT)
            if len(target.split("/")) == SECTION_DEPTH:
                self.insert_sections(contents, target)
                return
            sibling = self.get_tree(target)[0]
            parent = self.session.get(USCContent, sibling.parent_id)
            self.insert_contents(contents, parent, sibling, before=edit.before)
            return
        contents = self.get_tree(self.locate(base, edit.within, climb=True))
        text = edit.new.texts[0] if edit.new.texts else self.render(self.take_block())
        if not text.strip():
            raise EditError(FailureReason.NO_QUOTED_TEXT)
        self.insert_text(edit, contents, text)

    def replace(self, edit: Edit, base: str, cited: str) -> None:
        """
        Replaces parts of the law with the quoted content.

        The first quoted item takes the place of the first part, so it keeps its ident.
        The old children are struck and the new ones inserted after them.
        """
        assert edit.new is not None
        if edit.target is None:
            targets = [base]
        elif edit.target.kind == AnchorKind.PARTS:
            targets = self.locate_parts(edit, base, cited)
        elif edit.target.kind == AnchorKind.HEADING:
            targets = [self.locate(base, edit.within, climb=True)]
        else:
            self.strike_text(edit, self.get_tree(self.locate(base, edit.within)))
            return
        trees = [self.get_tree(x) for x in targets]
        root = trees[0][0]
        if edit.in_heading or (edit.target and edit.target.kind == AnchorKind.HEADING):
            text = edit.new.texts[0] if edit.new.texts else None
            if text is None:
                block = self.take_block()
                items = [block, *self.get_children(block)]
                text = next((x.heading or x.content_str for x in items if x), None)
            if not text:
                raise EditError(FailureReason.NO_QUOTED_TEXT)
            self.change(root, heading=text)
            return
        if edit.new.texts:
            for tree in trees:
                self.strike(tree)
            display = root.section_display
            self.change(root, content_str=edit.new.texts[0], section_display=display)
            return

        block = self.take_block()
        quoted = self.get_children(block)
        if not quoted:
            # Striking without having the replacement would look like a repeal
            raise EditError(FailureReason.NO_QUOTED_TEXT)
        parent = (
            self.session.get(USCContent, root.parent_id) if root.parent_id else None
        )
        replacement, *extra = quoted
        if extra and parent is None:
            if any(x.content_type != "section" for x in quoted):
                raise EditError(FailureReason.UNSUPPORTED, "several for one section")
            self.insert_sections(extra, root.usc_ident)
            extra = []
        for tree in trees:
            self.strike(tree)
        heading = replacement.heading or ("" if root.heading else None)
        self.change(
            root,
            section_display=root.section_display,
            heading=heading,
            content_str=replacement.content_str or "",
        )
        self.insert_contents(self.get_children(replacement), root)
        if extra:
            last = trees[-1][0] if len(trees) > 1 else root
            self.insert_contents(extra, parent, last)

    def redesignate(self, edit: Edit, base: str, cited: str) -> None:
        """Changes the displayed designation, e.g. from (b) to (c)"""
        assert edit.target is not None
        if not edit.names or len(edit.names) != len(edit.target.parts):
            raise EditError(FailureReason.NO_ACTION_MATCH, "can't pair up designations")
        idents = self.locate_parts(edit, base, cited)
        renamed = {}
        for ident, part, name in zip(idents, edit.target.parts, edit.names):
            old, new = part.path[-1], name.path[-1]
            content = self.get_tree(ident)[0]
            display = self.changes.get(content, "section_display") or f"({old})"
            if old not in display:
                display = f"({old})"
            self.change(content, section_display=display.replace(old, new, 1))
            prefix = "s" if part.level == "section" and len(part.path) == 1 else ""
            renamed[f"{ident.rsplit('/', 1)[0]}/{prefix}{new}"] = content.usc_ident
        self.changes.redesignate(renamed)

    def apply(self, edit: Edit, base: str, cited: str) -> None:
        """
        Applies a single edit.

        Args:
            edit: What to do
            base: Cite of the part of the law where the clause makes its edits
            cited: The same with the first part that the clause edits, if any
        """
        if edit.kind == EditKind.UNKNOWN:
            raise EditError(FailureReason.NO_ACTION_MATCH)
        for anchor in [edit.target, edit.through]:
            if anchor and anchor.kind == AnchorKind.TABLE_ITEM:
                raise EditError(FailureReason.TABLE_OF_CONTENTS)
        if edit.location:
            base = self.locate(base, edit.location, climb=True)
        if edit.each:
            if edit.new and not edit.new.texts:
                raise EditError(FailureReason.UNSUPPORTED, "content in several parts")
            bases = [self.locate(base, x, climb=True) for x in edit.each]
            for each_base in bases:
                self.apply(replace(edit, each=[], location=[]), each_base, each_base)
            return

        if edit.kind == EditKind.APPEND:
            self.append(edit, self.locate(base, edit.within, climb=True))
        elif edit.kind == EditKind.INSERT:
            self.insert(edit, base, cited)
        elif edit.kind == EditKind.REPLACE:
            self.replace(edit, base, cited)
        elif edit.kind == EditKind.REDESIGNATE:
            self.redesignate(edit, base, cited)
        elif edit.kind == EditKind.REPEAL:
            targets = self.locate_parts(edit, base, cited) if edit.target else [base]
            for tree in [self.get_tree(x) for x in targets]:
                self.strike(tree)
        else:
            self.strike_text(
                edit, self.get_tree(self.locate(base, edit.within, climb=True))
            )


ABBREVIATION_REGEX = re.compile(r"\b(?:No|Nos|Sec|Stat|U\.S|U\.S\.C|Pub|L|Dr|Mr|Jr|[A-Z])\.$")


def find_sentences(text: str) -> List[Tuple[int, int]]:
    """Where each sentence is in the text"""
    result = []
    start = 0
    for match in re.finditer(r"[.?!][\")]*\s+(?=[\"(<]*[A-Z])", text):
        sentence = text[start : match.start() + 1]
        if ABBREVIATION_REGEX.search(sentence):
            continue
        result.append((start, start + len(text[start : match.end()].rstrip())))
        start = match.end()
    if text[start:].strip():
        result.append((start, len(text.rstrip())))
    return result
