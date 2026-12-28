import re
from typing import List

# The US Code importer wraps references in these tags (see utils/citation.py), so
# they appear in the stored text but never in the text a bill quotes
CITE_TAG_REGEX = re.compile(r"</?usccite[^>]*>")


def strike_emulation(
    to_strike: str, to_replace: str, target: str, multiple: bool = True
) -> str:
    """
    Handles emulating the strike text behavior for a given string

    Only whole words are matched, so striking "in" leaves "include" alone. Citation
    tags in the target are ignored while matching.

    Args:
        to_strike (str): Text to search for
        to_replace (str): Text to replace with, if any
        target (str): Text to look in
        multiple (bool): Replace every occurrence, rather than only the first

    Returns:
        str: The result of the replacement
    """
    words = to_strike.split()
    if not words:
        return target

    # Build the text without tags, remembering where each character came from
    positions: List[int] = []
    last_end = 0
    for tag in CITE_TAG_REGEX.finditer(target):
        positions.extend(range(last_end, tag.start()))
        last_end = tag.end()
    positions.extend(range(last_end, len(target)))
    plain = "".join(target[x] for x in positions)

    pattern = r"\s+".join(re.escape(x) for x in words)
    if re.match(r"\w", words[0]):
        pattern = r"(?<!\w)" + pattern
    if re.search(r"\w$", words[-1]):
        pattern = pattern + r"(?!\w)"
    if to_replace == "" or to_replace[0] in ",.;:)":
        # Don't leave a stray space behind
        pattern = r"\s?" + pattern

    matches = list(re.finditer(pattern, plain))
    if not multiple:
        matches = matches[:1]
    if not matches:
        return target

    result = target
    for match in reversed(matches):
        start = positions[match.start()]
        end = positions[match.end() - 1] + 1
        result = result[:start] + to_replace + result[end:]
    if result.count("<usccite") != result.count("</usccite>"):
        # The edit removed only one half of a tag pair
        result = CITE_TAG_REGEX.sub("", result)
    return result.lstrip() if to_replace == "" else result


def expand_references(text: str) -> List[str]:
    """
    Lists the designations in a reference to several siblings:
        "paragraphs (2), (3), and (5)" -> ["2", "3", "5"]
        "paragraphs (2) through (4)"   -> ["2", "3", "4"]

    Ranges that can't be expanded with certainty (e.g. roman numerals) return [].
    """
    result: List[str] = []
    for match in re.finditer(r"(through\s+)?\((\w+)\)", text):
        through, value = match.groups()
        if through:
            if not result:
                return []
            start = result[-1]
            if start.isdigit() and value.isdigit():
                result.extend(str(x) for x in range(int(start) + 1, int(value) + 1))
            elif (
                len(start) == len(value) == 1
                and start.isalpha()
                and value.isalpha()
                and start.islower() == value.islower()
                and start.lower() not in "ivx"
            ):
                result.extend(chr(x) for x in range(ord(start) + 1, ord(value) + 1))
            else:
                return []
        else:
            result.append(value)
    return result
