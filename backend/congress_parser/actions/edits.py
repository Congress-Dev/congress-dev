"""
Reads the edits that a bill clause makes to existing law.

A clause can make several edits, each of which says what to do, to what, and where:

    in paragraph (2), by striking "and" at the end; by striking the period at the end of
    paragraph (3) and inserting "; and"; and by adding at the end the following:

parse_edits() returns these in order. Working out which part of the US Code they are
about, and changing it, is up to apply.py.
"""

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional

from unidecode import unidecode

from congress_parser.actions.utils import UNIT, Reference, find_references
from congress_parser.utils.quotes import split_quotes


class EditKind(str, Enum):
    STRIKE = "STRIKE"  # Text, with or without a replacement
    INSERT = "INSERT"  # Text or content, next to something else
    APPEND = "APPEND"  # Text or content, at the end
    REPLACE = "REPLACE"  # Whole parts, by new content
    REPEAL = "REPEAL"  # Whole parts
    REDESIGNATE = "REDESIGNATE"
    UNKNOWN = "UNKNOWN"  # An edit for sure, but not one we can read


class AnchorKind(str, Enum):
    TEXT = "TEXT"  # Quoted text
    ENDING = "ENDING"  # The punctuation mark at the end
    PUNCTUATION = "PUNCTUATION"  # A punctuation mark somewhere
    SENTENCE = "SENTENCE"
    HEADING = "HEADING"
    PARTS = "PARTS"  # Paragraphs, sections, ...
    TABLE_ITEM = "TABLE_ITEM"  # An entry in a table of sections
    END = "END"


@dataclass
class Anchor:
    """Something in the law that an edit refers to"""

    kind: AnchorKind
    texts: List[str] = field(default_factory=list)
    parts: List[Reference] = field(default_factory=list)
    # Which one if there are several: 0 is the first and -1 the last
    index: Optional[int] = None
    at_end: bool = False
    everywhere: bool = False


@dataclass
class NewText:
    """What an edit puts in the law. Without texts, it is in the quoted-block."""

    texts: List[str] = field(default_factory=list)


@dataclass
class Edit:
    kind: EditKind
    target: Optional[Anchor] = None
    # The end of "striking X and all that follows through Y"
    through: Optional[Anchor] = None
    new: Optional[NewText] = None
    before: bool = False
    names: List[Reference] = field(default_factory=list)
    # Where in the law, when the clause says so again after its first edit
    location: List[str] = field(default_factory=list)
    # The part that the target itself is in: "at the end of paragraph (2)"
    within: List[str] = field(default_factory=list)
    # "in each of paragraphs (1) and (2)": the edit is made in all of these
    each: List[List[str]] = field(default_factory=list)
    in_heading: bool = False
    sentence: Optional[int] = None
    # "in the matter preceding paragraph (1)"
    only_own_text: bool = False


MARKS = {
    "period": ".",
    "comma": ",",
    "semicolon": ";",
    "colon": ":",
    "dash": "-",
    "em dash": "-",
}
ORDINALS = {
    "first": 0,
    "second": 1,
    "third": 2,
    "fourth": 3,
    "fifth": 4,
    "last": -1,
    "final": -1,
}

QUOTE = "\u00ab\\d+\u00bb"
MARK = r"(?:em dash|period|comma|semicolon|colon|dash)"
ORDINAL = rf"(?:{'|'.join(ORDINALS)})"
JOIN = r"(?:\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or|through)\s+)"
PATH = r"(?:\([\w-]+\))+"
PARTS = rf"(?:{UNIT})s?\s+{PATH}(?:{JOIN}(?:(?:{UNIT})s?\s+)?{PATH})*"
NUMBER = r"\d\w*(?:-\w+)*(?:\(\w+\))*"
SECTIONS = rf"sections?\s+{NUMBER}(?:{JOIN}(?:sections?\s+)?{NUMBER})*"
ASIDE = r"(?:\s*,?\s*\(?as\s+(?:\w+\s+){0,3}?(?:redesignated|added|amended|inserted)(?:[^,;:()]|\(\w+\))*\)?,?)?"
OF_PART = rf"(?:\s+(?:of|in)\s+(?:such\s+)?(?P<{{0}}>(?:{UNIT})\s+{PATH}(?:\s+of\s+(?:{UNIT})\s+{PATH})*))?"
# "section 5 of such title", when the rest of the sentence goes on after it
OF_LAW = (
    r"(?:\s+of\s+(?:such\s+(?:title|code|act)|title\s+\d+\w?,\s+United\s+States\s+Code"
    r"|(?:the|that)\s+[^:;\u00ab]*?))?"
)
# "(42 U.S.C. 1395(b))", unlike "(b)"
CITE_REGEX = re.compile(r"\s*\((?=[^()]*\s)[^()]*(?:\([^()]*\)[^()]*)*\)")
PLACES = (
    r"(?:\s*,?\s*(?:in\s+)?(?:(?P<{0}_all>(?:each|every)\s+(?:place|time|instance)|wherever|"
    r"both\s+places)(?:\s+(?:that\s+)?(?:it|(?:such|the|that|those)\s+\w+|they))?"
    r"(?:\s+(?:appears?|occurs?))?"
    rf"|the\s+(?P<{{0}}_nth>{ORDINAL})\s+(?:place|time)(?:\s+(?:that\s+)?(?:it|(?:such|"
    r"the|that)\s+\w+))?(?:\s+(?:appears?|occurs?))?))?"
)


def _anchor(name: str) -> str:
    """The pattern for an anchor, with its groups named after it"""
    return (
        rf"(?:(?P<{name}_text>{QUOTE}(?:{JOIN}{QUOTE})*)"
        rf"(?P<{name}_text_end>\s+(?:at\s+the\s+end|after\s+the\s+(?:semicolon|comma)))?"
        rf"|(?:the|a)\s+(?P<{name}_mark>{MARK})"
        rf"(?P<{name}_mark_end>\s+at\s+the\s+end)?"
        rf"|the\s+(?P<{name}_sentence>{ORDINAL})\s+sentence"
        rf"|(?:the\s+)?(?:(?:sub)?(?:section|paragraph|clause)\s+)?"
        rf"(?P<{name}_heading>heading)"
        rf"|(?P<{name}_table>the\s+items?\s+(?:relating|related)\s+to\s+[^:;.]*?"
        rf"(?=\s+(?:and\s+inserting|the\s+following)|[:;.,]|$))"
        rf"|(?P<{name}_parts>{PARTS}|{SECTIONS}){ASIDE}{OF_LAW}"
        rf"|(?P<{name}_end>the\s+end))"
        + PLACES.format(name)
        + OF_PART.format(f"{name}_of")
    )


def _new(name: str) -> str:
    """The pattern for new text, which is either quoted or in the quoted-block"""
    return (
        rf"(?:(?:the\s+following|(?:a|the)\s+new)\b[^:;\u00ab]*(?::\s*|\s*$)"
        rf"(?P<{name}_long>{QUOTE})?"
        rf"|a\s+(?P<{name}_mark>{MARK})"
        rf"|(?P<{name}_text>{QUOTE}(?:{JOIN}{QUOTE})*)"
        rf"|(?P<{name}_block>\s*$))"
    )


THROUGH = (
    r"(?:\s*,?\s*and\s+all\s+that\s+follows"
    rf"(?P<rest>)(?:\s*,?\s*(?:through|to|up\s+to)\s+(?:and\s+including\s+)?{_anchor('to')})?)?"
)
ALSO_INSERTING = (
    r"(?:\s*,?\s*and\s+(?:by\s+)?(?:inserting|substituting)\s*,?\s*"
    rf"(?:in\s+(?:lieu\s+thereof|its\s+place)\s*,?\s*)?{_new('new')}"
    + PLACES.format("new")
    + ")?"
)
PATTERNS = [
    (kind, re.compile(pattern, re.IGNORECASE))
    for kind, pattern in [
        (EditKind.STRIKE, rf"striking\s+{_anchor('old')}{THROUGH}{ALSO_INSERTING}"),
        (
            EditKind.INSERT,
            rf"(?:inserting|adding)\s+{_new('new')}\s*,?\s*(?:immediately\s+)?"
            rf"(?P<side>after|before)\s+{_anchor('old')}",
        ),
        (
            EditKind.INSERT,
            rf"(?:inserting|adding)\s*,?\s*(?:immediately\s+)?(?P<side>after|before)\s+"
            rf"{_anchor('old')}\s*,?\s*{_new('new')}",
        ),
        (
            EditKind.APPEND,
            r"(?:inserting|adding)\s*,?\s*(?:at|on|after\s+and\s+below)\s+the\s+end"
            r"(?:\s+thereof)?"
            rf"{OF_PART.format('old_of')}\s*,?\s*(?:{_new('new')}|following:)",
        ),
        (
            EditKind.APPEND,
            rf"(?:inserting|adding)\s+{_new('new')}\s*,?\s*at\s+the\s+end"
            rf"{OF_PART.format('old_of')}",
        ),
        # "by adding the following new paragraph:"
        (EditKind.APPEND, rf"adding\s+{_new('new')}\s*$"),
        (
            EditKind.REDESIGNATE,
            rf"redesignating\s+(?P<old_parts>{PARTS}|{SECTIONS}){ASIDE}"
            rf"{OF_PART.format('old_of')}\s*,?\s*(?:respectively\s*,?\s*)?"
            rf"as\s+(?:new\s+)?(?P<names>{PARTS}|{SECTIONS})",
        ),
        (
            EditKind.REPLACE,
            rf"amending\s+{_anchor('old')}\s*,?\s*to\s+read\s+(?:as\s+follows\s*:?\s*)?"
            rf"(?P<new_text>{QUOTE})?",
        ),
        (
            EditKind.REPLACE,
            rf"to\s+read\s+(?:as\s+follows\s*:?\s*(?P<new_long>{QUOTE})?"
            rf"|(?P<new_text>{QUOTE}))",
        ),
        (EditKind.REPEAL, r"(?:is|are)\s+(?:hereby\s+)?repealed\b"),
        (EditKind.REPEAL, rf"repealing\s+{_anchor('old')}"),
    ]
]
VERB_REGEX = re.compile(
    r"\b(?:striking|inserting|adding|redesignating|amending|repealing|moving|"
    r"transferring|to\s+read\s+(?:as\s+follows|\u00ab)|(?:is|are)\s+(?:hereby\s+)?repealed)",
    re.IGNORECASE,
)
# A verb we can't read only matters when the clause really is an amendment
AMENDMENT_REGEX = re.compile(
    r"\b(?:is|are)\s+(?:\w+\s+)?(?:amended|repealed)\b"
    r"|\bby\s+(?:striking|redesignating|repealing)\b"
    r"|\bby\s+(?:moving|transferring)\b.*(?:\bems?\b|\bparagraph|\bsection)"
    r"|\bby\s+(?:inserting|adding|amending)\b.*(?:\u00ab|\bfollowing\b|\((?:\w{1,5})\)|\bheading|\bsentence)"
    r"|^\s*(?:striking|inserting|redesignating)\b",
    re.IGNORECASE | re.DOTALL,
)
IN_HEADING_REGEX = re.compile(
    r"\bin\s+the\s+(?:(?:sub)?(?:section|paragraph|clause)\s+)?headings?\b"
    r"|\bin\s+the\s+heading\s+of\b",
    re.IGNORECASE,
)
IN_SENTENCE_REGEX = re.compile(
    rf"\bin\s+the\s+(?P<index>{ORDINAL})\s+sentence", re.IGNORECASE
)
IN_EACH_REGEX = re.compile(
    rf"\bin\s+(?:each\s+of\s+|both\s+)?(?P<parts>(?:{UNIT})s\s+{PATH}"
    rf"(?:{JOIN}(?:(?:{UNIT})s?\s+)?{PATH})+)",
    re.IGNORECASE,
)
OWN_TEXT_REGEX = re.compile(
    r"\bin\s+the\s+(?:matter|text|language)\s+(?:that\s+)?(?:immediately\s+)?"
    r"(?:preceding|precedes|before)\b",
    re.IGNORECASE,
)
TABLE_REGEX = re.compile(
    r"\btables?\s+of\s+(?:sections|contents|chapters|subchapters|parts|subtitles)\b"
    r"|\banalysis\s+(?:for|of)\s+(?:sub)?chapter\b",
    re.IGNORECASE,
)


def amends_table(text: str) -> bool:
    """Whether the clause is about a table of contents, which we don't store"""
    plain, _ = split_quotes(unidecode(text))
    verb = VERB_REGEX.search(plain)
    return bool(TABLE_REGEX.search(plain[: verb.start()] if verb else plain))


def _get_quotes(text: Optional[str], quotes: List[str]) -> List[str]:
    return [quotes[int(x)] for x in re.findall("\u00ab(\\d+)\u00bb", text or "")]


def _get_path(text: Optional[str]) -> List[str]:
    """Outermost first, from "clause (i) of paragraph (2)" """
    if not text:
        return []
    return [
        name for reference in reversed(find_references(text)) for name in reference.path
    ]


def _get_anchor(groups: dict, name: str, quotes: List[str]) -> Optional[Anchor]:
    def get(suffix: str) -> Optional[str]:
        return groups.get(f"{name}_{suffix}")

    if get("text"):
        anchor = Anchor(AnchorKind.TEXT, texts=_get_quotes(get("text"), quotes))
        anchor.at_end = bool(get("text_end"))
    elif get("mark"):
        mark = MARKS[re.sub(r"\s+", " ", get("mark").lower())]
        kind = AnchorKind.ENDING if get("mark_end") else AnchorKind.PUNCTUATION
        anchor = Anchor(kind, texts=[mark], at_end=bool(get("mark_end")))
    elif get("sentence"):
        anchor = Anchor(AnchorKind.SENTENCE, index=ORDINALS[get("sentence").lower()])
    elif get("heading"):
        anchor = Anchor(AnchorKind.HEADING)
    elif get("table"):
        anchor = Anchor(AnchorKind.TABLE_ITEM)
    elif get("parts"):
        anchor = Anchor(AnchorKind.PARTS, parts=find_references(get("parts")))
    elif get("end"):
        anchor = Anchor(AnchorKind.END)
    else:
        return None
    if get("nth"):
        anchor.index = ORDINALS[get("nth").lower()]
    anchor.everywhere = bool(get("all"))
    return anchor


def _get_new(groups: dict, quotes: List[str]) -> NewText:
    if groups.get("new_mark"):
        return NewText([MARKS[re.sub(r"\s+", " ", groups["new_mark"].lower())]])
    return NewText(
        _get_quotes(groups.get("new_long") or groups.get("new_text"), quotes)
    )


def _make_edit(kind: EditKind, match: re.Match, quotes: List[str]) -> Edit:
    groups = match.groupdict()
    edit = Edit(kind, target=_get_anchor(groups, "old", quotes))
    edit.within = _get_path(groups.get("old_of"))
    if kind == EditKind.STRIKE:
        if groups["rest"] is not None:
            edit.through = _get_anchor(groups, "to", quotes) or Anchor(AnchorKind.END)
        if any(groups[f"new_{x}"] is not None for x in ["mark", "long", "text", "block"]):
            edit.new = _get_new(groups, quotes)
        elif re.search(r"\b(?:inserting|substituting)\b", match[0], re.IGNORECASE):
            edit.new = NewText()
        if groups["new_all"]:
            edit.target.everywhere = True
        if edit.target.kind == AnchorKind.PARTS and edit.through is None:
            edit.kind = EditKind.REPLACE if edit.new else EditKind.REPEAL
    elif kind in (EditKind.INSERT, EditKind.APPEND, EditKind.REPLACE):
        edit.new = _get_new(groups, quotes)
        edit.before = (groups.get("side") or "").lower() == "before"
    elif kind == EditKind.REDESIGNATE:
        edit.names = find_references(groups["names"])
    return edit


def parse_edits(text: str) -> List[Edit]:
    """The edits that the clause makes, in order"""
    from congress_parser.utils.cite_parser import find_target_path

    plain, quotes = split_quotes(unidecode(text).replace("--", "-"))
    if not AMENDMENT_REGEX.search(plain) and not re.search(
        r"\bto\s+read\s+(?:as\s+follows|\u00ab)", plain, re.IGNORECASE
    ):
        return []

    plain = CITE_REGEX.sub("", plain)
    edits: List[Edit] = []
    position = 0
    # What applies until the clause says otherwise
    scope = {}
    while True:
        verb = VERB_REGEX.search(plain, position)
        if verb is None:
            return edits
        where = plain[position : verb.start()]
        for kind, pattern in PATTERNS:
            match = pattern.match(plain, verb.start())
            if match:
                edit = _make_edit(kind, match, quotes)
                break
        else:
            match = verb
            edit = Edit(EditKind.UNKNOWN)

        each = IN_EACH_REGEX.search(where)
        location = find_target_path(where)
        if location or each or not edits:
            scope = {}
        if each:
            scope["each"] = [x.path for x in find_references(each["parts"])]
        if edits and location:
            scope["location"] = location
        if IN_HEADING_REGEX.search(where):
            scope["in_heading"] = True
        sentence = IN_SENTENCE_REGEX.search(where)
        if sentence:
            scope["sentence"] = ORDINALS[sentence["index"].lower()]
        if OWN_TEXT_REGEX.search(where):
            scope["only_own_text"] = True
        for name, value in scope.items():
            setattr(edit, name, value)
        edits.append(edit)
        position = max(match.end(), verb.end())
