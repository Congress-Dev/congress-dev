"""
US Code citation extractor.

Parses bill text to extract references to specific locations in the US Code.
Bills reference existing law using several citation formats:

    Full citations (complete=True):
        "(42 U.S.C. 1395(b)(2)(A))"          → /us/usc/t42/s1395/b/2/A
        "Section 101 of title 42, United..."  → /us/usc/t42/s101
        "title 42, United States Code, section 101" → /us/usc/t42/s101

    Partial citations (complete=False, need parent context):
        "Section 101 of such title"           → /s101
        "subsection (a)(1)"                   → /a/1
        "paragraph (2)(A)"                    → /2/A

Partial citations are resolved by combining them with the nearest ancestor's
full citation during recursive tree traversal in actions/parser.py.
"""

from typing import Dict, List, Optional, TypedDict, Any
import re
import logging

from congress_parser.actions import Action, ActionType
from unidecode import unidecode

# Tracks the most recently seen title for resolving "such title" references
cite_contexts = {"last_title": None}

# A section number with its optional subsections, like "101", "1396r-8" or "101(a)(1)"
SECTION_NUMBER = r"(?P<section>\d[\w-]*(?:\([^()]*\))*)"

# "Section 101(a) of title 42, United States Code" → full cite
SEC_TITLE_REGEX = re.compile(
    rf"\bSection {SECTION_NUMBER} of title (?P<title>\d+[Aa]?), United States Code",
    re.IGNORECASE,
)
# Alternate word order: "title 42, United States Code, section 101"
TITLE_SEC_REGEX = re.compile(
    rf"title (?P<title>\d+[Aa]?), United States Code, .*?\bsection {SECTION_NUMBER}",
    re.IGNORECASE,
)

# Matches relative subsection references like "subsection (a)(1)(B)"
# Captures the full parenthesized chain for splitting into path segments
SUB_SEC_REGEX = re.compile(
    r"(?:section|subsection|paragraph|clause)\s(\d?(?:\([^()]*\))+)", re.IGNORECASE
)

# "Section 101(a)(1) of such title" — references the previously mentioned title
SUCH_TITLE_REGEX = re.compile(
    r"Section (?P<section>\d*)(?:\((?P<sub1>.*?)\)(?:\((?P<sub2>.*?)\)(?:\((?P<sub3>.*?)\))?)?)? of such (title|act)",
    re.IGNORECASE,
)

# Inline USC citations like "(42 U.S.C. 1395(b)(2))"
USC_CITE_REGEX = re.compile(
    r"\((?P<title>\d+?[aA]?) U\.S\.C\. (?P<section>.*?)\)(?=[\s,.;:\-\"]|$)",
    re.IGNORECASE,
)
SUB_OF_REGEX = re.compile(r"sub(?:section)?\s\((.)\)", re.IGNORECASE)

# Congressional bill reference patterns for detecting citations in debate text
# Matches: H.R. 1234, S. 567, H.J.Res. 12, S.Con.Res. 5, H.Res. 89, etc.
BILL_REF_REGEX = re.compile(
    r"(?<![A-Za-z.])(?P<prefix>"
    r"H\.?\s*R\.?"
    r"|S\.?\s*J\.?\s*Res\.?"
    r"|H\.?\s*J\.?\s*Res\.?"
    r"|S\.?\s*Con\.?\s*Res\.?"
    r"|H\.?\s*Con\.?\s*Res\.?"
    r"|H\.?\s*Res\.?"
    r"|S\.?\s*Res\.?"
    r"|S\.?"
    r")\s*(?P<number>\d+)",
    re.IGNORECASE,
)

# Map from citation prefix patterns to (chamber, legislation_type) tuples
BILL_PREFIX_MAP = {
    "hr": ("House", "Bill"),
    "s": ("Senate", "Bill"),
    "hjres": ("House", "Joint Resolution"),
    "sjres": ("Senate", "Joint Resolution"),
    "hconres": ("House", "Continuing Resolution"),
    "sconres": ("Senate", "Continuing Resolution"),
    "hres": ("House", "Resolution"),
    "sres": ("Senate", "Resolution"),
}


class BillRefObject(TypedDict):
    cite_text: str
    chamber: str
    legislation_type: str
    number: int
    cite_type: str
    start: int
    end: int


def _normalize_prefix(prefix: str) -> str:
    """Normalize a bill prefix like 'H. R.' or 'H.J. Res.' to a lookup key."""
    return re.sub(r"[\s.]", "", prefix).lower()


def extract_bill_references(text: str) -> List[BillRefObject]:
    """
    Extract Congressional bill references from text (e.g. debate transcripts).

    Returns a list of BillRefObject dicts with cite_text, chamber, legislation_type,
    number, start/end character offsets, and cite_type="bill".
    """
    results: List[BillRefObject] = []
    for match in BILL_REF_REGEX.finditer(text):
        prefix = _normalize_prefix(match.group("prefix"))
        number = int(match.group("number"))

        mapping = BILL_PREFIX_MAP.get(prefix)
        if mapping is None:
            continue

        chamber, leg_type = mapping
        results.append({
            "cite_text": match.group(0),
            "chamber": chamber,
            "legislation_type": leg_type,
            "number": number,
            "cite_type": "bill",
            "start": match.start(),
            "end": match.end(),
        })
    return results


# "Section 101(a) of such title", or "... of such Act"
SUCH_SECTION_REGEX = re.compile(
    rf"\bSection {SECTION_NUMBER} of such (?P<kind>title|act)\b", re.IGNORECASE
)
# A section given only by its number in an Act, which is not its US Code number:
# "in section 5(a), by striking" or "by inserting after section 5 the following"
ACT_SECTION_REGEX = re.compile(
    rf"(?:^\s*(?:in\s+)?(?:[\w()\s,]*?\bof\s+)?"
    rf"|\b(?:after|before|striking|amending|redesignating|repealing)\s+)"
    rf"section\s+{SECTION_NUMBER}",
    re.IGNORECASE,
)

# Text the bill quotes, which can mention sections without targeting them
QUOTED_REGEX = re.compile(r'"[^"]*(?:"|$)')
# ", as added by subsection (a) of this section," names another amendment, not a target
AS_AMENDED_REGEX = re.compile(
    r",?\s*\bas\s+(?:\w+\s+){0,3}?"
    r"(?:amended|added|inserted|redesignated|designated|transferred)\b"
    r"(?:\s+by\s+[^,;]*?(?=,|;|\s+is\b|\s+are\b|$))?",
    re.IGNORECASE,
)

# Levels below a section, outermost first
REFERENCE_LEVELS = [
    "subsection",
    "paragraph",
    "subparagraph",
    "clause",
    "subclause",
    "item",
    "subitem",
]
REFERENCE_REGEX = re.compile(
    rf"\b(?P<level>{'|'.join(REFERENCE_LEVELS)})\s+(?P<path>(?:\(\w+\))+)",
    re.IGNORECASE,
)
EDIT_VERB_REGEX = re.compile(
    r"\b(?:striking|inserting|redesignating|adding|amending|repealing)\b",
    re.IGNORECASE,
)


def find_extra_clause_references(snippet):
    """
    Capture outside references like "Clause (i)" -> returns ["i"].
    This example looks for 'clause|subclause|paragraph|subparagraph|part|item'.
    Add more if needed.
    """
    pattern = r"(?:clause|subclause|paragraph|subparagraph|part|item)\s*\(([^)]+)\)"
    matches = re.findall(pattern, snippet, flags=re.IGNORECASE)
    return matches


def find_reference(text: str) -> List[str]:
    """
    Path of the first subsection-level reference in the text:
        "striking subsection (b)(2) and" -> ["b", "2"]
    """
    match = REFERENCE_REGEX.search(text)
    return re.findall(r"\((\w+)\)", match["path"]) if match else []


def find_target_path(text: str) -> List[str]:
    """
    Works out which part of a section a clause edits, from outermost to innermost.

    References before the verb say where the edit happens, in either order ("clause
    (i) of paragraph (2)" or "in paragraph (2), clause (i)"). The first one after the
    verb is what gets edited ("by striking subparagraph (B)"). Expects quoted text to
    have been removed already.
    """
    verb = EDIT_VERB_REGEX.search(text)
    location = text[: verb.start()] if verb else text
    location = re.split(r"\b(?:is|are)\s+(?:hereby\s+)?repealed", location)[0]

    by_level: Dict[int, List[str]] = {}
    for match in REFERENCE_REGEX.finditer(location):
        level = REFERENCE_LEVELS.index(match["level"].lower())
        by_level.setdefault(level, re.findall(r"\((\w+)\)", match["path"]))
    path = [part for level in sorted(by_level) for part in by_level[level]]
    if verb:
        path += find_reference(text[verb.end() :])
    return path


def append_path(cite: str, path: List[str]) -> str:
    """Adds the path to the cite, unless the cite already ends with it"""
    suffix = "".join(f"/{x}" for x in path)
    return cite if cite.endswith(suffix) else cite + suffix


def section_to_path(section: str) -> str:
    """Converts "101(a)(1)" to "/s101/a/1" """
    number, *rest = section.split("(", 1)
    return append_path(f"/s{number}", split_section_text(rest[0]) if rest else [])


def split_section_text(text: str) -> List[str]:
    # Takes strings like "b)(2)(A)(ii)" and returns ["b", "2", "A", "ii"]
    return [x.replace(")", "") for x in text.split(")(")]


def extract_usc_cite(text: str) -> Optional[str]:
    """
    Extracts an inline USC citation like "(42 U.S.C. 1395(b)(2))" and converts
    it to an identifier path like "/us/usc/t42/s1395/b/2".

    Returns None if no citation is found in the text.
    """
    matches = list(USC_CITE_REGEX.finditer(text))
    if matches:
        # "(42 U.S.C. 501 et seq.)" covers a whole Act, so prefer an exact section
        exact = [x for x in matches if "et seq" not in x["section"]]
        regex_match = (exact or matches)[0]
        # We found a USC cite
        #  - (22 U.S.C. 2671(b)(2)(A)(ii))
        #  - (52 U.S.C. 20504)
        cite = "/us/usc/t{}".format(regex_match["title"])

        cite += "/s{}".format(
            regex_match["section"].replace("note", "").strip().split("(")[0]
        )
        if "(" in regex_match["section"]:
            possibles = split_section_text(regex_match["section"].split("(", 1)[1])

            if len(possibles) > 0:
                cite += "/" + "/".join(possibles)
        if "note" in regex_match["section"]:
            cite += "/note"
        return cite
    return None


class ActionObject(TypedDict):
    parent: str
    enum: str
    text: str
    text_element: Any
    amended: bool
    next: str


class CiteObject(TypedDict):
    """
    Represents a parsed US Code citation extracted from bill text.

    complete=True means the cite is fully resolved to an absolute path:
        /us/usc/t42/s18071     (fully resolved to a section)
        /us/usc/t42            (fully resolved to a title)

    complete=False means it's a relative/partial cite that must be combined
    with an ancestor's cite during tree traversal:
        /s18071                (section only, needs title prefix)
        /a/1                   (subsection only, needs section+title prefix)

    The consumer (actions/parser.py) resolves partial cites by walking up the
    parent chain and prepending the first complete cite it finds.
    """
    text: str
    cite: str
    complete: bool


class SectionCiteObject(CiteObject):
    """
    A partial cite that names its own section, so it can't simply extend the parent's.

    relative_to is "title" for a section of the title that the parent cites, or "act"
    for a section number of an Act, which can't be mapped to the US Code.
    """
    relative_to: str


def parse_text_for_cite(
    text: str, action_dict: Dict[ActionType, Action] = None
) -> List[CiteObject]:
    """
    Extracts all USC citations from bill clause text, trying multiple regex
    patterns in priority order:
    1. Inline USC cite: "(42 U.S.C. 1395)" → complete
    2. Section-of-title: "Section 101 of title 42..." → complete
    3. Such-title: "Section 101 of such title" → partial (needs title from parent)
    4. Act section: "in section 5(a)" with no US Code cite → can't be resolved
    5. Subsection ref: "subsection (a)(1)" → partial (needs section from parent)

    Quoted text is ignored, as is any "as amended by ..." aside.
    """
    unquoted = QUOTED_REGEX.sub('""', text)
    target_text = AS_AMENDED_REGEX.sub("", unquoted)
    path = find_target_path(target_text)

    cite = extract_usc_cite(target_text) or extract_usc_cite(unquoted)
    if cite:
        return [{"text": text, "cite": append_path(cite, path), "complete": True}]

    match = SEC_TITLE_REGEX.search(target_text) or TITLE_SEC_REGEX.search(target_text)
    if match:
        cite = f"/us/usc/t{match['title']}{section_to_path(match['section'])}"
        return [{"text": text, "cite": append_path(cite, path), "complete": True}]

    match = SUCH_SECTION_REGEX.search(target_text)
    kind = match["kind"].lower() if match else "act"
    match = match or ACT_SECTION_REGEX.search(target_text)
    if match:
        cite = append_path(section_to_path(match["section"]), path)
        return [{"text": text, "cite": cite, "complete": False, "relative_to": kind}]

    if path:
        return [{"text": text, "cite": append_path("", path), "complete": False}]
    return []


def parse_action_for_cite(action_object: ActionObject, parent_cite: str = "") -> str:
    """
    Looks at a given action object to determine what citation it is trying to edit.
    A citation represents a location in the USCode

    # TODO: Split function apart

    Args:
        action_object (dict): An object represented an extract action

    Returns:
        str: A USCode citation str
    """
    # print(action_object)
    try:
        cite = None
        if action_object["text_element"] is not None:
            # print(
            #     etree.tostring(
            #         action_object["text_element"], pretty_print=True, encoding="unicode"
            #     )
            # )
            xref = action_object["text_element"].find("external-xref[@legal-doc='usc']")
            if not isinstance(action_object["text_element"].text, str):
                return ""
            if xref is not None:
                cite_text = unidecode(xref.attrib["parsable-cite"])
            else:
                cite_text = None
            elem_text = unidecode(action_object["text_element"].text)
            if cite_text:
                cite = extract_usc_cite(xref.text)
            else:
                cite = extract_usc_cite(elem_text)

            # If we have a full cite, lets just check for "Clause (i) of" type references
            extra_cite = find_extra_clause_references(elem_text)
            print(f"{extra_cite=}")
            print(f"{cite=}")
            if len(extra_cite) > 0:
                if cite:
                    cite += "/" + "/".join(extra_cite)
                    return cite

            # Assume that the usc_cite has the full path
            # Otherwise we may need to parse the of such title stuff

            regex_match = SUCH_TITLE_REGEX.search(elem_text)
            if regex_match:
                if parent_cite:
                    # This is a bit wrong, parent_cite will currently already have a section
                    # But I need to do something earlier in the parser to enable a better solution
                    cite = (
                        "/".join(parent_cite.split("/")[:5])
                        + "/"
                        + regex_match["section"]
                    )
                else:
                    cite = "/us/usc/t{}/s{}".format(
                        cite_contexts["last_title"], regex_match["section"]
                    )
                possibles = [
                    regex_match[f"sub{x}"]
                    for x in range(1, 3)
                    if regex_match[f"sub{x}"]
                ]
                if len(possibles) > 0:
                    cite += "/" + "/".join(possibles)
                cite_contexts[action_object["enum"]] = cite
                return cite
            if action_object["parent"] in cite_contexts:
                parent_cite = cite_contexts[action_object["parent"]]
            else:
                parent_cite = ""
            regex_match = SUB_SEC_REGEX.search(elem_text)
            if regex_match:
                cite = parent_cite + "/" + regex_match[1]
                cite_contexts[action_object["enum"]] = cite
                cite_split = cite.split("/")
                if len(cite_split) > 3:
                    cite_contexts["last_title"] = cite_split[3][1:]
                return cite
            if cite:
                return cite
    except Exception as e:
        logging.error("Uncaught exception", exc_info=e)

    return parent_cite
