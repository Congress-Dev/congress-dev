"""
Reads one day of the Congressional Record as published by govinfo.

The day's zip holds mods.xml, which lists every entry with its chamber, title,
pages and speakers' bioguide IDs, and one preformatted HTML file of text per
entry.

Standard library only, so that it can be run and tested on its own.
"""

import html
import re
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional

MODS = "{http://www.loc.gov/mods/v3}"

# granuleClass in mods.xml -> CRECSection name
SECTIONS = {
    "SENATE": "Senate",
    "HOUSE": "House",
    "EXTENSIONS": "Extensions",
    "DAILYDIGEST": "DailyDigest",
}

PAGE_MARKER = re.compile(r"\n*\[\[Page [A-Z]*\d+\]\]\n*")
TIME_MARKER = re.compile(r"\n*[ \t]+\{time\}[ \t]+\d+[ \t]*\n*")
EDITORIAL_NOTE = re.compile(r"\n*=+ *NOTE *=+.*?=+ *END NOTE *=+[ \t]*\n*", re.DOTALL)
RULE_LINE = re.compile(r"^[ \t]*_{5,}[ \t]*$", re.MULTILINE)

# "Mr. STEIL.", "Ms. JACKSON LEE.", "Mr. SMITH of New Jersey.", "Senator FISCHER."
MEMBER_LABEL = re.compile(
    r"^(?P<label>(?P<honorific>Mr|Mrs|Ms|Miss|Dr|Senator|Representative)\.? "
    r"(?P<name>[^\s.,():;]+(?: [^\s.,():;]+){0,2}?)"
    r"(?: of (?:[A-Z][a-z]+ ?){1,3})?)"
    r"(?: \([^)]*\))?\."
)
# "The PRESIDING OFFICER.", "The SPEAKER pro tempore (Mr. TIFFANY)."
CHAIR_LABEL = re.compile(
    r"^(?P<label>The (?:Acting |ACTING )?"
    r"(?:VICE PRESIDENT|PRESIDENT|PRESIDING OFFICER|SPEAKER|CHAIR|CHIEF JUSTICE|CLERK)"
    r"(?: pro tempore)?)"
    r"(?: \([^)]*\))?\."
)
# Narration that ends whoever was speaking
NARRATION = re.compile(
    r"^(?:There was no objection\."
    r"|A motion to reconsider was laid on the table\."
    r"|The question was taken"
    r"|The Clerk (?:read|will read)\b"
    r"|The (?:motion|resolution|bill|joint resolution|concurrent resolution|amendment)"
    r"\b[^.]*\bwas (?:agreed to|ordered|passed|rejected)\b)"
)


def parse_mods(xml_bytes: bytes) -> List[dict]:
    """The day's entries, in the order govinfo lists them"""
    entries = []
    for item in ET.fromstring(xml_bytes).findall(f"{MODS}relatedItem"):
        if item.get("type") != "constituent":
            continue

        extension = item.find(f"{MODS}extension")
        if extension is None:
            continue
        section = SECTIONS.get(extension.findtext(f"{MODS}granuleClass", "").strip())
        access_id = extension.findtext(f"{MODS}accessId", "").strip()
        # Front matter is the masthead of each section
        sub_class = extension.findtext(f"{MODS}subGranuleClass", "").strip()
        if section is None or not access_id or sub_class == "FRONTMATTER":
            continue

        members = []
        for member in item.iter(f"{MODS}congMember"):
            if member.get("role") != "SPEAKING" or not member.get("bioGuideId"):
                continue
            parsed = [
                name.text.strip()
                for name in member.findall(f"{MODS}name")
                if name.get("type") == "parsed" and name.text
            ]
            members.append(
                {
                    "bioguide_id": member.get("bioGuideId"),
                    "names": parsed,
                }
            )

        title = item.findtext(f"{MODS}titleInfo/{MODS}title", "")
        entries.append(
            {
                "access_id": access_id,
                "section": section,
                "title": " ".join(title.split()),
                "page_start": item.findtext(f".//{MODS}extent/{MODS}start"),
                "page_end": item.findtext(f".//{MODS}extent/{MODS}end"),
                "members": members,
            }
        )
    return entries


def _is_heading(line: str) -> bool:
    """
    Paragraphs are indented by two or not at all. A long heading can happen to
    be centred by two, but unlike a paragraph it has no lower case.
    """
    indent = len(line) - len(line.lstrip(" "))
    return indent > 0 and (indent != 2 or not any(c.islower() for c in line))


def clean_text(document: str) -> str:
    """The entry's text, without the page furniture around and inside it"""
    body = re.search(r"<pre>(.*)</pre>", document, re.DOTALL)
    text = body.group(1) if body else document
    text = re.sub(r"</?a\b[^>]*>", "", text)
    text = html.unescape(text).replace("\r\n", "\n").replace("\x00", "")
    # The header ends with the line saying where the text came from
    text = re.sub(
        r"\A.*?From the Congressional Record Online[^\n]*\n", "", text, flags=re.DOTALL
    )
    for marker in (EDITORIAL_NOTE, PAGE_MARKER, TIME_MARKER):
        text = marker.sub("\n", text)
    text = RULE_LINE.sub("", text)

    lines = [line.rstrip() for line in text.split("\n")]
    # The centred heading repeats the title
    start = 0
    while start < len(lines) and (not lines[start] or _is_heading(lines[start])):
        start += 1
    if start < len(lines):
        lines = lines[start:]

    return "\n".join(lines).strip("\n")


def split_paragraphs(text: str, reflow: bool = True) -> List[str]:
    """
    Undoes the fixed width line wrapping: a paragraph starts with exactly two
    spaces and carries on in unindented lines. Anything indented differently,
    such as a table or a signature, keeps its own lines.
    """
    paragraphs = []
    block: List[str] = []
    prose = False

    def flush():
        if block:
            paragraphs.append("\n".join(block))
            block.clear()

    for line in text.split("\n"):
        if not line.strip():
            flush()
            continue
        indent = len(line) - len(line.lstrip(" "))
        if not reflow:
            block.append(line)
        elif indent == 2:
            flush()
            block.append(line.strip())
            prose = True
        elif indent == 0 and block and prose:
            joiner = "" if block[-1].endswith("-") else " "
            block[-1] += joiner + line
        elif indent == 0:
            flush()
            block.append(line)
            prose = True
        else:
            if prose:
                flush()
            block.append(line)
            prose = False
    flush()
    return paragraphs


def _is_surname(name: str) -> bool:
    """The Record prints a speaker's surname in capitals: STEIL, McCLAIN, DeLAURO"""
    return all(
        sum(c.isupper() for c in word) >= 2
        and sum(c.islower() for c in word) <= 2
        for word in name.split()
    )


def speaker_label(paragraph: str) -> Optional[str]:
    """The speaker a paragraph opens with, if it opens with one"""
    chair = CHAIR_LABEL.match(paragraph)
    if chair:
        return chair.group("label")
    member = MEMBER_LABEL.match(paragraph)
    if member and _is_surname(member.group("name")):
        return member.group("label").strip()
    return None


def split_speeches(text: str, section: str) -> List[dict]:
    """Splits an entry where the speaker changes"""
    # The Daily Digest is a summary with its own layout and no speakers
    digest = section == "DailyDigest"
    speeches: List[dict] = []
    speaker = None
    paragraphs: List[str] = []

    def flush():
        if paragraphs:
            speeches.append(
                {"speaker_raw": speaker, "content_text": "\n\n".join(paragraphs)}
            )
            paragraphs.clear()

    for paragraph in split_paragraphs(text, reflow=not digest):
        label = None if digest else speaker_label(paragraph)
        if label and label != speaker:
            flush()
            speaker = label
        elif speaker and NARRATION.match(paragraph):
            flush()
            speaker = None
        paragraphs.append(paragraph)
    flush()
    return speeches


def surname(label: str) -> str:
    match = MEMBER_LABEL.match(label + ".")
    return match.group("name").upper() if match else ""


def match_member(
    label: Optional[str], members: List[dict], others: List[dict]
) -> Optional[str]:
    """
    The bioguide ID of the member a label names: from the entry's own speakers,
    or failing that the rest of the day's when exactly one of them fits.
    """
    if not label or not surname(label):
        return None

    for candidates in (members, others):
        for same in (
            lambda name: name.upper() == label.upper(),
            lambda name: surname(name) == surname(label),
        ):
            found: Dict[str, None] = {
                m["bioguide_id"]: None
                for m in candidates
                if any(same(name) for name in m["names"])
            }
            if len(found) == 1:
                return next(iter(found))
            if found:
                return None
    return None
