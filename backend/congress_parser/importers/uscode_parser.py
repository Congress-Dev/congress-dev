"""
Reads a US Code title (USLM XML) into plain objects, without a database.

A title is a tree of containers (chapters, parts, court rule collections, ...) that
end in sections. A section holds its own tree of content (subsections, paragraphs, ...)
and a flat list of notes. What an element is depends on its tag alone, because the
appendices don't follow the usual /us/usc/tXX/sYYY identifiers, or have none.

An element with an unknown tag is an error, so that content can't go missing unnoticed.
"""

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Iterator, List, Optional, Tuple

from lxml import etree
from unidecode import unidecode  # GPLV2

# Increase this when the same XML would be stored differently than before. Releases are
# only comparable when they were read by the same version.
PARSER_VERSION = 2

SECTION_TAGS = {"section", "courtRule", "reorganizationPlan"}
CONTAINER_TAGS = {
    "title",
    "subtitle",
    "chapter",
    "subchapter",
    "part",
    "subpart",
    "division",
    "subdivision",
    "article",
    "subarticle",
    "compiledAct",
    "courtRules",
    "reorganizationPlans",
}
CONTENT_TAGS = {
    "section",
    "subsection",
    "paragraph",
    "subparagraph",
    "clause",
    "subclause",
    "item",
    "subitem",
    "subsubitem",
    "level",
}
# Text that belongs to the element itself, and text that follows nested elements
TEXT_TAGS = {"content", "chapeau", "p", "table"}
FOLLOWING_TEXT_TAGS = {"continuation", "proviso"}
NOTE_TAGS = {"notes", "note", "sourceCredit"}
IGNORED_TAGS = {"num", "heading", "toc"}

BLOCK_TAGS = {"p", "note", "heading", "content", "chapeau", "continuation", "proviso"}
BLOCK_TAGS |= {"table", "tr", "br", "signature", "level"} | CONTENT_TAGS
CELL_TAGS = {"td", "th", "name", "role"}

# References to other parts of the US Code are linked. Those to public laws, the
# Statutes at Large and acts are not, there is nothing here to link them to.
LINKED_PREFIX = "/us/usc/"
# Marks a reference within text as LINK_START href LINK_TEXT text LINK_END
LINK_START, LINK_TEXT, LINK_END = "\x01", "\x02", "\x03"
LINK_MARKS = re.compile(f"{LINK_START}([^{LINK_TEXT}]*){LINK_TEXT}|{LINK_END}")

# Where a reference starts and ends in the text, and the identifier it refers to
Link = Tuple[int, int, str]


class UnknownElement(ValueError):
    pass


@dataclass
class Note:
    note_type: str
    heading: Optional[str]
    text: str
    links: List[Link] = field(default_factory=list)


@dataclass
class Content:
    tag: str
    ident: str
    guid: Optional[str]
    number: Optional[str]
    display: Optional[str]
    heading: Optional[str]
    text: str
    children: List["Content"] = field(default_factory=list)
    # Positions are in to_ascii(text), which is how content is stored
    links: List[Link] = field(default_factory=list)


@dataclass
class Section:
    """A container, or a section when it has content"""

    tag: str
    ident: str
    guid: Optional[str]
    number: str
    display: str
    heading: str
    content: Optional[Content] = None
    children: List["Section"] = field(default_factory=list)
    notes: List[Note] = field(default_factory=list)
    occurrence: int = 1

    @property
    def content_hash(self) -> str:
        parts = [self.tag, self.number, self.display, self.heading]
        if self.content:
            parts.extend(_flatten(self.content, 0))
        return _digest(parts)

    @property
    def notes_hash(self) -> Optional[str]:
        if not self.notes:
            return None
        return _digest(
            [y for x in self.notes for y in (x.note_type, x.heading, x.text)]
        )


@dataclass
class Title:
    name: str
    sections: List[Section] = field(default_factory=list)
    notes: List[Note] = field(default_factory=list)

    def walk(self) -> Iterator[Section]:
        """Everything in document order"""

        def visit(sections: List[Section]) -> Iterator[Section]:
            for section in sections:
                yield section
                yield from visit(section.children)

        return visit(self.sections)


def _digest(parts: list) -> str:
    return hashlib.md5("\x1f".join(x or "" for x in parts).encode()).hexdigest()


def _flatten(content: Content, depth: int) -> Iterator[str]:
    yield str(depth)
    yield from (content.tag, content.number, content.display)
    yield from (content.heading, content.text)
    for child in content.children:
        yield from _flatten(child, depth + 1)


def local_tag(elem: etree._Element) -> str:
    """The tag without its namespace. Comments and such have none."""
    return elem.tag.split("}")[-1] if isinstance(elem.tag, str) else ""


def to_ascii(text: Optional[str]) -> str:
    return unidecode(text or "").replace("--", "-")


def is_footnote(elem: etree._Element) -> bool:
    return (local_tag(elem) == "note" and elem.get("type") == "footnote") or (
        local_tag(elem) == "ref" and elem.get("class") == "footnoteRef"
    )


def get_text(
    elem: Optional[etree._Element], separator: str = " ", links: bool = False
) -> str:
    """
    The element's text, with the separator between paragraphs and other blocks.
    Footnotes are left out, find_footnotes returns those. With links, references are
    marked for split_links to take out.
    """
    if elem is None:
        return ""
    parts: List[str] = []

    def visit(current: etree._Element) -> None:
        parts.append(re.sub(r"\s+", " ", current.text or ""))
        for child in current:
            tag = local_tag(child)
            if tag and not is_footnote(child):
                around = (
                    "\x00" if tag in BLOCK_TAGS else " " if tag in CELL_TAGS else ""
                )
                parts.append(around)
                href = child.get("href", "") if links and tag == "ref" else ""
                marked = href.startswith(LINKED_PREFIX) and "".join(child.itertext())
                if marked and marked.strip():
                    parts.append(f"{LINK_START}{to_ascii(href)}{LINK_TEXT}")
                    visit(child)
                    parts.append(LINK_END)
                else:
                    visit(child)
                parts.append(around)
            parts.append(re.sub(r"\s+", " ", child.tail or ""))

    visit(elem)
    blocks = [re.sub(" +", " ", x).strip() for x in "".join(parts).split("\x00")]
    return separator.join(x for x in blocks if x)


def split_links(
    marked: str, stored_as: Callable[[str], str] = str
) -> Tuple[str, List[Link]]:
    """
    Takes the references out of text from get_text. Returns the text as it would have
    been without them, and where they are in stored_as(text).
    """
    if LINK_END not in marked:
        return marked, []
    text = ""
    spans = []
    start, href, position = 0, "", 0
    for match in [*LINK_MARKS.finditer(marked), None]:
        piece = marked[position : match.start() if match else len(marked)]
        # A mark can separate two spaces, which would otherwise have been one
        if position and (not text or text[-1] in " \n"):
            piece = piece.lstrip(" ")
        text += piece
        if match is None:
            break
        position = match.end()
        if match[1] is not None:
            start, href = len(text), match[1]
        else:
            spans.append((start, len(text), href))
    if marked.endswith(LINK_END):
        text = text.rstrip(" ")

    links = []
    for start, end, href in spans:
        covered = text[start:end]
        start += len(covered) - len(covered.lstrip())
        covered = covered.strip()
        if covered:
            begin = len(stored_as(text[:start]))
            links.append((begin, begin + len(stored_as(covered)), href))
    return text, links


def find_child(elem: etree._Element, *tags: str) -> Optional[etree._Element]:
    return next((x for x in elem if local_tag(x) in tags), None)


def make_ident(elem: etree._Element, parent_ident: str, title_ident: str) -> str:
    """
    The element's identifier, or else one based on its number or heading. Its position
    is not used, because that can differ between releases.
    """
    ident = elem.get("identifier")
    if ident:
        # Entries like "§§ 3, 4" have one for each
        ident = to_ascii(ident.split()[0])
        # The bankruptcy rules leave out the title, such as /us/usc/ptI/rule1002
        if not re.match(r"/us/usc/t\d", ident):
            ident = title_ident + ident.removeprefix("/us/usc")
        return ident
    num = find_child(elem, "num")
    name = (num.get("value") if num is not None else None) or get_text(
        find_child(elem, "heading")
    )
    slug = re.sub(r"[^0-9A-Za-z]+", "-", to_ascii(name)).strip("-")
    prefix = {"section": "s", "title": "t"}.get(local_tag(elem), "")
    return f"{parent_ident}/{prefix}{slug or local_tag(elem)}"


def parse_notes(elem: etree._Element) -> List[Note]:
    """Reads a <notes>, <note> or <sourceCredit>"""
    tag = local_tag(elem)
    if tag == "notes":
        result = []
        for child in elem:
            if local_tag(child) in NOTE_TAGS:
                result.extend(parse_notes(child))
            elif local_tag(child):
                raise UnknownElement(f"<{local_tag(child)}> in <notes>")
        return result
    heading = find_child(elem, "heading") if tag == "note" else None
    text, links = split_links(get_text(elem, "\n", links=True))
    heading_text = get_text(heading) or None
    if heading_text:
        rest = text.removeprefix(heading_text).strip()
        cut = text.find(rest)
        links = [(x - cut, y - cut, href) for x, y, href in links if x >= cut]
        text = rest
    # This one is different in every release, without anything having changed
    if text.startswith("Current through "):
        return []
    note_type = "sourceCredit" if tag == "sourceCredit" else elem.get("topic")
    footnotes = find_footnotes(elem)
    return [Note(note_type or "note", heading_text, text, links), *footnotes]


def find_footnotes(elem: Optional[etree._Element]) -> List[Note]:
    if elem is None:
        return []
    result = []
    for child in elem.iter("{*}note"):
        if is_footnote(child):
            text, links = split_links(get_text(child, links=True))
            result.append(Note("footnote", None, text, links))
    return result


def parse_content(
    elem: etree._Element, ident: str, title_ident: str, notes: List[Note]
) -> Content:
    """Reads a section or something within it. Any notes are added to the list."""
    num = find_child(elem, "num")
    heading = find_child(elem, "heading")
    notes.extend(find_footnotes(num) + find_footnotes(heading))
    texts = []
    children: List[Content] = []
    following = Counter()
    for child in elem:
        tag = local_tag(child)
        if tag in TEXT_TAGS and not children:
            texts.append(get_text(child, links=True))
            notes.extend(find_footnotes(child))
        elif tag in TEXT_TAGS | FOLLOWING_TEXT_TAGS:
            following[tag] += 1
            suffix = f"-{following[tag]}" if following[tag] > 1 else ""
            text, links = split_links(get_text(child, links=True), to_ascii)
            children.append(
                Content(
                    tag=child.tag,
                    ident=f"{ident}/{tag}{suffix}",
                    guid=child.get("id"),
                    number=None,
                    display=None,
                    heading=None,
                    text=text,
                    links=links,
                )
            )
            notes.extend(find_footnotes(child))
        elif tag in CONTENT_TAGS:
            child_ident = make_ident(child, ident, title_ident)
            children.append(parse_content(child, child_ident, title_ident, notes))
        elif tag in NOTE_TAGS:
            notes.extend(parse_notes(child))
        elif tag and tag not in IGNORED_TAGS:
            raise UnknownElement(f"<{tag}> in {ident}")
    text, links = split_links(to_ascii(" ".join(x for x in texts if x)))
    return Content(
        tag=elem.tag,
        ident=ident,
        guid=elem.get("id"),
        number=to_ascii(num.get("value")) if num is not None else None,
        display=get_text(num) or None,
        heading=to_ascii(get_text(heading)) if heading is not None else None,
        text=text,
        children=children,
        links=links,
    )


def parse_section(elem: etree._Element, ident: str, title_ident: str) -> Section:
    notes: List[Note] = []
    content = parse_content(elem, ident, title_ident, notes)
    # Reorganization plans have no number, their identifier ends in 1939/I
    number = content.number or "-".join(ident.split("/")[5:])
    return Section(
        # All of these are sections to the rest of the code. The content has the tag.
        tag="section",
        ident=ident,
        guid=content.guid,
        number=number or ident.split("/")[-1],
        display=to_ascii(content.display),
        heading=content.heading or "",
        content=content,
        notes=notes,
    )


def has_sections(elem: etree._Element) -> bool:
    return any(local_tag(x) in SECTION_TAGS for x in elem.iterdescendants())


def parse_children(
    elem: etree._Element, ident: str, title_ident: str, notes: List[Note]
) -> List[Section]:
    """Reads what is in a container. Its own notes are added to the list."""
    result: List[Section] = []
    for child in elem:
        tag = local_tag(child)
        if tag in NOTE_TAGS:
            notes.extend(parse_notes(child))
        elif tag in SECTION_TAGS:
            child_ident = make_ident(child, ident, title_ident)
            result.append(parse_section(child, child_ident, title_ident))
        elif tag in CONTAINER_TAGS:
            result.append(
                parse_container(child, make_ident(child, ident, title_ident), title_ident)
            )
        elif tag == "level" and (
            find_child(child, "level") is not None or has_sections(child)
        ):
            # A heading between the sections, these aren't a level of their own
            result.extend(parse_children(child, ident, title_ident, notes))
        elif tag == "level":
            child_ident = make_ident(child, ident, title_ident)
            result.append(parse_section(child, child_ident, title_ident))
        elif tag and tag not in IGNORED_TAGS:
            raise UnknownElement(f"<{tag}> in {ident}")
    return result


def parse_container(elem: etree._Element, ident: str, title_ident: str) -> Section:
    num = find_child(elem, "num")
    heading = find_child(elem, "heading")
    notes = find_footnotes(num) + find_footnotes(heading)
    children = parse_children(elem, ident, title_ident, notes)
    return Section(
        tag=local_tag(elem),
        ident=ident,
        guid=elem.get("id"),
        number=to_ascii(num.get("value")) if num is not None else "",
        display=to_ascii(get_text(num)),
        heading=to_ascii(get_text(heading)),
        children=children,
        notes=notes,
    )


def count_sections(root: etree._Element) -> int:
    """
    How many sections there should be, counted without the parser. Sections that a note
    or another section quotes are not the title's own.
    """
    tags = "|".join(f"self::*[local-name()='{x}']" for x in sorted(SECTION_TAGS))
    outer = f"ancestor::*[{tags} or self::*[local-name()='note']]"
    quoted = "ancestor::*[local-name()='quotedContent']"
    return int(root.xpath(f"count(//*[{tags}][not({outer})][not({quoted})])"))


def parse_title(xml: bytes) -> Title:
    root = etree.fromstring(xml)
    # Not just any <title>, because the metadata has one as well
    main = find_child(root, "main")
    top = find_child(root if main is None else main, "title", "appendix")
    if top is None:
        raise UnknownElement("The file has no title")
    title_ident = top.get("identifier") or root.get("identifier") or ""
    name = to_ascii(get_text(find_child(top, "heading")))
    if local_tag(top) == "appendix":
        # The heading is only that of the first act in it
        name = to_ascii(get_text(find_child(top, "num"))).upper()
    title = Title(name=name)
    title.sections = parse_children(top, title_ident, title_ident, title.notes)

    seen = Counter()
    found = 0
    for section in title.walk():
        seen[section.ident] += 1
        section.occurrence = seen[section.ident]
        found += section.content is not None and local_tag_name(section) != "level"
    expected = count_sections(root)
    if found != expected:
        raise ValueError(f"Read {found} sections, but there are {expected}")
    return title


def local_tag_name(section: Section) -> str:
    return section.content.tag.split("}")[-1] if section.content else section.tag
