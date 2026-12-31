"""Telling apart what a bill says itself from the text that it quotes"""

import re
from typing import List, Tuple

QUOTE_REGEX = re.compile("\u00ab(\\d+)\u00bb")


def split_quotes(text: str) -> Tuple[str, List[str]]:
    """
    Replaces every quoted text with its number: 'striking "a" and' -> 'striking «0» and'

    Quoted text can contain quotes too: 'inserting "the term "X" means"' has only one.
    """
    if text.count('"') < 2:
        # At most the start of a quote, which then has no end
        start, *rest = text.split('"')
        return (f"{start}\u00ab0\u00bb", rest) if rest else (text, [])

    plain: List[str] = []
    quotes: List[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(text):
        if char != '"':
            if depth == 0:
                plain.append(char)
            continue
        before = text[index - 1 : index] or " "
        after = text[index + 1 : index + 2] or " "
        nested = before in " ([-" and not after.isspace() and after not in ',.;:)"'
        if depth == 0:
            depth, start = 1, index + 1
        elif nested:
            depth += 1
        else:
            depth -= 1
            if depth == 0:
                plain.append(f"\u00ab{len(quotes)}\u00bb")
                quotes.append(text[start:index])
    if depth == 0:
        return "".join(plain), quotes

    # The nesting didn't add up, so take the quotes in pairs
    parts = text.split('"')
    quotes = parts[1::2]
    plain = parts[:1]
    for index in range(len(quotes)):
        plain.append(f"\u00ab{index}\u00bb")
        plain.extend(parts[2 * index + 2 : 2 * index + 3])
    return "".join(plain), quotes


def strip_quotes(text: str) -> str:
    """The text with everything it quotes left out"""
    return QUOTE_REGEX.sub('""', split_quotes(text)[0])
