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

from typing import Dict, List, Optional, Tuple, TypedDict, Any
import re
import logging

from congress_parser.actions import Action, ActionType
from congress_parser.utils.quotes import strip_quotes
from unidecode import unidecode

# Tracks the most recently seen title for resolving "such title" references
cite_contexts = {"last_title": None}

# A section number with its optional subsections, like "101", "1396r-8" or "101(a)(1)"
SECTION_NUMBER = r"(?P<section>\d\w*(?:-\w+)*(?:\([^()]*\))*)"

# "Section 101(a) of title 42, United States Code" → full cite
SEC_TITLE_REGEX = re.compile(
    rf"\bSection {SECTION_NUMBER} of title (?P<title>\d+[Aa]?), United States Code",
    re.IGNORECASE,
)
# Alternate word order: "title 42, United States Code, section 101"
TITLE_SEC_REGEX = re.compile(
    rf"title (?P<title>\d+[Aa]?), United States Code,? .*?\bsection {SECTION_NUMBER}",
    re.IGNORECASE,
)
# The tax code is title 26, with the same section numbers
TAX_CODE_REGEX = re.compile(
    r"\b(?:the )?(?:Internal Revenue Code(?: of (?:1986|1954))?|1986 Code)\b",
    re.IGNORECASE,
)
TITLE_REGEX = re.compile(r"title (?P<title>\d+[Aa]?), United States Code", re.IGNORECASE)
# "Chapter 5 of title 10, United States Code, is amended", or "of such Code"
TITLE_ONLY_REGEX = re.compile(
    r"^\W*(?:in\s+)?(?:the\s+)?(?:table of \w+ (?:\w+ ){0,4}?(?:of|for)\s+)?"
    r"(?:(?:(?:sub)?(?:chapter|part|title)|division)\s+[\w-]+\s+of\s+)*"
    r"(?:title (?P<title>\d+[Aa]?), United States Code|such (?:title|code)\b)",
    re.IGNORECASE,
)
# "Whenever in this title an amendment is expressed in terms of an amendment to a section,
# the reference shall be considered to be made to a section of ..."
DEFAULT_TITLE_REGEX = re.compile(
    r"whenever in (?:this )?(?P<scope>\w+)\b.*?\breference\b.*?"
    r"\b(?:considered|construed|deemed|treated)\b.*?\bof "
    r"title (?P<title>\d+[Aa]?), United States Code",
    re.IGNORECASE | re.DOTALL,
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
    r"\((?P<title>\d+?[aA]?) U\.S\.C\. (?P<section>[^()]*(?:\([^()]*\)[^()]*)*)\)",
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
    rf"\bSection {SECTION_NUMBER} of such (?P<kind>title|code|act)\b", re.IGNORECASE
)
# What follows a section number when it names the law: "of the Social Security Act"
NAMED_LAW_REGEX = re.compile(r"\b(?:Act|Law|Amendments|Resolution|Code|Constitution)\b")
# A section given only by its number in an Act, which is not its US Code number:
# "in section 5(a), by striking" or "by inserting after section 5 the following"
ACT_SECTION_REGEX = re.compile(
    rf"(?:^\s*(?:in\s+)?(?:[\w()\s,]*?\bof\s+)?"
    rf"|\b(?:after|before|striking|amending|redesignating|repealing)\s+)"
    rf"section\s+{SECTION_NUMBER}",
    re.IGNORECASE,
)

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
# "in the matter preceding paragraph (1)" is about what contains the paragraph
MATTER_REGEX = re.compile(
    r"\b(?:matter|text|language|sentence|provision)s?\s+(?:that\s+)?(?:immediately\s+)?"
    r"(?:preceding|precedes|before|following|follows|after)\s+(?:the\s+)?(?:first\s+)?"
    rf"(?:{'|'.join(REFERENCE_LEVELS)})\s+(?:\(\w+\))+",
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


def find_target_path(text: str, *, include_edited: bool = True) -> List[str]:
    """
    Works out which part of a section a clause edits, from outermost to innermost.

    References before the verb say where the edit happens, in either order ("clause
    (i) of paragraph (2)" or "in paragraph (2), clause (i)"). The first one after the
    verb is what gets edited ("by striking subparagraph (B)"), which can be left out.
    Expects quoted text to have been removed already.
    """
    text = MATTER_REGEX.sub("matter", text)
    verb = EDIT_VERB_REGEX.search(text)
    location = text[: verb.start()] if verb else text
    location = re.split(r"\b(?:is|are)\s+(?:hereby\s+)?repealed", location)[0]

    by_level: Dict[int, List[str]] = {}
    for match in REFERENCE_REGEX.finditer(location):
        level = REFERENCE_LEVELS.index(match["level"].lower())
        by_level.setdefault(level, re.findall(r"\((\w+)\)", match["path"]))
    path = [part for level in sorted(by_level) for part in by_level[level]]
    if verb and include_edited:
        path += find_reference(text[verb.end() :])
    return path


def starts_at_subsection(text: str) -> bool:
    """Whether the path that find_target_path() returns starts with a subsection"""
    text = MATTER_REGEX.sub("matter", text)
    verb = EDIT_VERB_REGEX.search(text)
    location = text[: verb.start()] if verb else text
    levels = [x["level"].lower() for x in REFERENCE_REGEX.finditer(location)]
    if not levels and verb:
        edited = REFERENCE_REGEX.search(text[verb.end() :])
        levels = [edited["level"].lower()] if edited else []
    return "subsection" in levels


def append_path(cite: str, path: List[str], from_section: bool = False) -> str:
    """
    Adds the path to the cite, unless the cite already ends with it. With from_section,
    the path starts directly below the section.
    """
    suffix = "".join(f"/{x}" for x in path)
    if cite.endswith(suffix):
        return cite
    if from_section and cite.startswith("/us/usc/") and "/note" not in cite:
        cite = "/".join(cite.split("/")[:5])
    return cite + suffix


def section_to_path(section: str) -> str:
    """Converts "101(a)(1)" to "/s101/a/1" """
    number, *rest = section.split("(", 1)
    return append_path(f"/s{number}", split_section_text(rest[0]) if rest else [])


def split_section_text(text: str) -> List[str]:
    # Takes strings like "b)(2)(A)(ii)" and returns ["b", "2", "A", "ii"]
    return [x.replace(")", "") for x in text.split(")(")]


# The section in "(42 U.S.C. 1395(b)(2) note; Public Law 101-1)", without the rest
CITED_SECTION_REGEX = re.compile(
    r"\s*(?P<number>\d\w*(?:-\w+)*)(?P<path>(?:\s?\([^()]*\))*)\s*(?P<rest>et seq|note)?",
    re.IGNORECASE,
)


def extract_usc_cite(text: str) -> Optional[str]:
    """
    Extracts an inline USC citation like "(42 U.S.C. 1395(b)(2))" and converts
    it to an identifier path like "/us/usc/t42/s1395/b/2".

    "(42 U.S.C. 501 et seq.)" covers a whole Act, so that only gives "/us/usc/t42".

    Returns None if no citation is found in the text.
    """
    whole_act = None
    for match in USC_CITE_REGEX.finditer(text):
        title = f"/us/usc/t{match['title']}"
        section = CITED_SECTION_REGEX.match(match["section"])
        rest = (section["rest"] or "").lower() if section else "et seq"
        if rest == "et seq":
            # Prefer an exact section, if there is one
            whole_act = whole_act or title
            continue
        path = re.findall(r"\(([^()]*)\)", section["path"])
        return "/".join([title, f"s{section['number']}", *path, *([rest] if rest else [])])
    return whole_act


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
    # The cite without the first part that gets edited: "in subsection (a), by striking
    # paragraph (1)" has "/a/1" as its cite and "/a" as its location
    location: str
    # Whether a partial cite starts with a subsection
    from_section: bool


class SectionCiteObject(CiteObject, total=False):
    """
    by_title says that a complete cite was given as a section of a title. The sections of
    such a title have the same numbers in the bill as in the US Code.

    relative_to is for a partial cite that names its own section, so it can't simply
    extend the parent's:
        "title"    a section of the title that was mentioned last
        "act"      a section number of an Act, which can't be mapped to the US Code
        "context"  a section of whatever the clauses around it are about
    """
    by_title: bool
    relative_to: str


def normalize_text(text: str) -> str:
    """The text without what it quotes, and with the tax code by its title"""
    return TAX_CODE_REGEX.sub("title 26, United States Code", strip_quotes(text))


def find_last_title(text: str) -> Optional[str]:
    """The title that "such title" or "such Code" refers to after this text"""
    titles = [x["title"] for x in TITLE_REGEX.finditer(normalize_text(text))]
    return titles[-1] if titles else None


def find_default_title(text: str) -> Optional[Tuple[str, str]]:
    """
    Bills can say once which law they amend, and then only give the section numbers.
    Returns in which part of the bill that applies ("act", "title", ...) and the title.
    """
    match = DEFAULT_TITLE_REGEX.search(normalize_text(text))
    return (match["scope"].lower(), match["title"]) if match else None


def parse_text_for_cite(
    text: str, action_dict: Dict[ActionType, Action] = None
) -> List[CiteObject]:
    """
    Extracts the USC citation that a bill clause targets, trying multiple regex
    patterns in priority order:
    1. Inline USC cite: "(42 U.S.C. 1395)" -> complete
    2. Section-of-title: "Section 101 of title 42..." -> complete
    3. Such-title: "Section 101 of such title" -> partial (needs title from context)
    4. Title without a section: "Chapter 5 of title 10..." -> complete, as a context
    5. Only a section: "in section 5(a)" -> partial (depends on the context)
    6. Subsection ref: "subsection (a)(1)" -> partial (needs section from parent)

    Quoted text is ignored, as is any "as amended by ..." aside.
    """
    unquoted = normalize_text(text)
    target_text = AS_AMENDED_REGEX.sub("", unquoted)
    path = find_target_path(target_text)
    location = find_target_path(target_text, include_edited=False)
    from_section = starts_at_subsection(target_text)

    def make_cite(cite: str, **values) -> List[CiteObject]:
        complete = cite.startswith("/us/usc/")
        return [
            {
                "text": text,
                "cite": append_path(cite, path, from_section),
                "location": append_path(cite, location, from_section),
                "from_section": from_section,
                "complete": complete,
                **values,
            }
        ]

    cite = extract_usc_cite(target_text) or extract_usc_cite(unquoted)
    if cite:
        titles = [x["title"].lower() for x in TITLE_REGEX.finditer(target_text)]
        return make_cite(cite, by_title=cite.split("/")[3][1:].lower() in titles)

    match = SEC_TITLE_REGEX.search(target_text) or TITLE_SEC_REGEX.search(target_text)
    if match:
        section = section_to_path(match["section"])
        return make_cite(f"/us/usc/t{match['title']}{section}", by_title=True)

    match = SUCH_SECTION_REGEX.search(target_text)
    if match:
        kind = "act" if match["kind"].lower() == "act" else "title"
        return make_cite(section_to_path(match["section"]), relative_to=kind)

    only_title = TITLE_ONLY_REGEX.search(target_text)
    match = ACT_SECTION_REGEX.search(target_text)
    section = section_to_path(match["section"]) if match else ""
    if only_title and only_title["title"]:
        return make_cite(f"/us/usc/t{only_title['title']}{section}", by_title=True)
    if only_title:
        return make_cite(section, relative_to="title")
    if match:
        # Up to where the edit is described
        rest = re.split(r"[,;]| is | are | by ", target_text[match.end() :])[0]
        kind = "act" if NAMED_LAW_REGEX.search(rest) else "context"
        return make_cite(section, relative_to=kind)

    return make_cite("") if path else []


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
