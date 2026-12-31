import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

# Releases imported before 2027 have references wrapped in these tags, so they appear
# in the stored text but never in the text a bill quotes
CITE_TAG_REGEX = re.compile(r"</?usccite[^>]*>")

# The parts of a section
UNIT = r"(?:sub)?(?:section|paragraph|clause|item)"


def find_spans(needle: str, target: str) -> List[Tuple[int, int]]:
    """
    Where the text is in the target, as (start, end).

    Only whole words are matched, so looking for "in" doesn't find "include". Citation
    tags in the target are ignored, as are differences in whitespace.
    """
    words = needle.split()
    if not words:
        return []

    # Build the text without tags, remembering where each character came from
    positions: List[int] = []
    last_end = 0
    for tag in CITE_TAG_REGEX.finditer(target):
        positions.extend(range(last_end, tag.start()))
        last_end = tag.end()
    positions.extend(range(last_end, len(target)))
    plain = "".join(target[x] for x in positions)

    # Next to a reference, the stored text can have a space before punctuation
    pattern = r"\s+".join(
        re.escape(x[0]) + re.sub(r"(?=\\?[,.;:)])(?<!\\)", r"\\s*", re.escape(x[1:]))
        for x in words
    )
    if re.match(r"\w", words[0]):
        pattern = r"(?<!\w)" + pattern
    if re.search(r"\w$", words[-1]):
        pattern = pattern + r"(?!\w)"
    return [
        (positions[x.start()], positions[x.end() - 1] + 1)
        for x in re.finditer(pattern, plain)
    ]


def replace_span(target: str, start: int, end: int, to_replace: str) -> str:
    """Swaps part of the text, without leaving a stray space or half a tag behind"""
    if (to_replace == "" or to_replace[0] in ",.;:)") and target[:start].endswith(" "):
        start -= 1
    result = target[:start] + to_replace + target[end:]
    if result.count("<usccite") != result.count("</usccite>"):
        # The edit removed only one half of a tag pair
        result = CITE_TAG_REGEX.sub("", result)
    return result.lstrip() if to_replace == "" else result


def strike_emulation(
    to_strike: str, to_replace: str, target: str, multiple: bool = True
) -> str:
    """
    Handles emulating the strike text behavior for a given string

    Args:
        to_strike (str): Text to search for
        to_replace (str): Text to replace with, if any
        target (str): Text to look in
        multiple (bool): Replace every occurrence, rather than only the first

    Returns:
        str: The result of the replacement
    """
    spans = find_spans(to_strike, target)
    for start, end in reversed(spans if multiple else spans[:1]):
        # A tag that lost its other half can be gone, but only after this position
        target = replace_span(target, start, end, to_replace)
    return target


@dataclass
class Reference:
    """A section, or a part of one: "paragraph (2)(A)" -> paragraph, ["2", "A"] """

    level: str
    path: List[str]


ROMAN = "i ii iii iv v vi vii viii ix x xi xii xiii xiv xv xvi xvii xviii xix xx".split()


def expand_range(level: str, start: str, end: str) -> Optional[List[str]]:
    """
    What comes after the start of a range, up to its end. The level says if "(i)" is a
    number or a letter. Returns None for ranges that can't be expanded with certainty.
    """
    if level in ("clause", "subclause"):
        names = ROMAN if level == "clause" else [x.upper() for x in ROMAN]
    elif level in ("item", "subitem"):
        names = [chr(x) * 2 for x in range(ord("a"), ord("z") + 1)]
        names = names if level == "item" else [x.upper() for x in names]
    elif level in ("subsection", "subparagraph"):
        names = [chr(x) for x in range(ord("a"), ord("z") + 1)]
        names = names if level == "subsection" else [x.upper() for x in names]
    elif start.isdigit() and end.isdigit() and int(end) - int(start) < 200:
        names = [str(x) for x in range(int(start), int(end) + 1)]
    else:
        return None
    if start not in names or end not in names[names.index(start) + 1 :]:
        return None
    return names[names.index(start) + 1 : names.index(end) + 1]


REFERENCE_REGEX = re.compile(
    rf"(?P<through>\bthrough\s+)?(?:\b(?P<level>{UNIT})s?\s+)?"
    r"(?:(?P<path>(?:\([\w-]+\))+)|\b(?P<section>\d\w*(?:-\w+)*(?:\(\w+\))*))",
    re.IGNORECASE,
)


def find_references(text: str) -> List[Reference]:
    """
    Lists the parts of the law that the text names:
        "paragraphs (2), (3), and (5)" -> 2, 3, 5
        "clauses (i) through (iv)"     -> i, ii, iii, iv

    Returns nothing if there is a range in it that can't be expanded with certainty.
    """
    result: List[Reference] = []
    level = ""
    for match in REFERENCE_REGEX.finditer(text):
        level = (match["level"] or level).lower()
        names = re.findall(r"[\w-]+", match["path"] or match["section"])
        if match["section"] and level != "section":
            continue
        if match["through"]:
            previous = result[-1].path if result else []
            if not previous or previous[:-1] != names[:-1]:
                return []
            expanded = expand_range(level, previous[-1], names[-1])
            if expanded is None:
                return []
            result.extend(Reference(level, [*names[:-1], x]) for x in expanded)
        else:
            result.append(Reference(level, names))
    return result


def expand_references(text: str) -> List[str]:
    """
    Lists the designations in a reference to several siblings:
        "paragraphs (2), (3), and (5)" -> ["2", "3", "5"]
    """
    return [x.path[-1] for x in find_references(text)]
