"""
Gives the links of the official XML to the release that was imported without them.

The XML of the original release can't be downloaded any more, so they are copied from
releases that have them: a reference in text with the same identifier refers to the
same thing. The text stays as it is, since bills are compared with it.

    python3 -m congress_parser.importers.copy_links [--dry-run]
"""

import argparse
import re
from collections import defaultdict
from typing import List, Optional, Sequence, Tuple

from congress_db.models import USCContent, USCRelease
from congress_db.releases import LATEST_FIRST, LINKS_VERSION
from congress_db.session import Session

CITE_TAGS = re.compile(r"</?usccite\b[^>]*>")
BATCH = 5000


def squash(text: str) -> Tuple[str, List[int]]:
    """The text without whitespace, and where each of its characters was"""
    positions = [i for i, x in enumerate(text) if not x.isspace()]
    return "".join(text[i] for i in positions), positions


def find_phrase(text: str, phrase: str) -> List[Tuple[int, int]]:
    """
    Where the phrase is, however it is spaced, as whole words and numbers: "section 1"
    is not in "section 10", "section 1a" or "section 1-2".
    """
    squashed, positions = squash(text)
    found = []
    at = squashed.find(phrase)
    while at >= 0:
        start, end = positions[at], positions[at + len(phrase) - 1] + 1
        starts_word = start == 0 or not (phrase[0].isalnum() and text[start - 1].isalnum())
        ends_word = not (phrase[-1].isalnum() and re.match(r"-?\w", text[end:]))
        if starts_word and ends_word:
            found.append((start, end))
        at = squashed.find(phrase, at + 1)
    return found


def copy_links(source: str, links: Sequence, target: str) -> List[list]:
    """
    The links of source as they apply to target, which may be spaced differently and
    have changed elsewhere. A reference is only linked if it is in both texts the same
    number of times, so that it is clear which one is which.
    """
    source = CITE_TAGS.sub("", source)
    target = CITE_TAGS.sub("", target)
    copied = []
    for start, end, ident in links:
        phrase = squash(source[start:end])[0]
        if not phrase:
            continue
        in_source = find_phrase(source, phrase)
        in_target = find_phrase(target, phrase)
        if len(in_source) != len(in_target):
            continue
        for (at, _), place in zip(in_source, in_target):
            if at == start:
                copied.append([*place, ident])
    result: List[list] = []
    for link in sorted(copied):
        if not result or link[0] >= result[-1][1]:
            result.append(link)
    return result


def find_releases(session) -> Tuple[Optional[USCRelease], List[USCRelease]]:
    """The release without links, and those to copy from, best first"""
    query = session.query(USCRelease).filter(USCRelease.completed_at.isnot(None))
    target = query.filter(USCRelease.parser_version.is_(None)).one_or_none()
    linked = query.filter(USCRelease.parser_version >= LINKS_VERSION)
    linked = linked.order_by(*LATEST_FIRST).all()
    # The oldest is the closest to the original, the latest has what it may lack
    return target, linked[-1:] + linked[:1] if len(linked) > 1 else linked


def add_links(dry_run: bool = False) -> None:
    session = Session()
    target, sources = find_releases(session)
    if target is None:
        print("Every release has links")
        return
    if not sources:
        raise RuntimeError("There is no release with links to copy from")

    references = defaultdict(list)
    for release in sources:
        query = session.query(
            USCContent.usc_ident, USCContent.content_str, USCContent.links
        ).filter(
            USCContent.version_id == release.version_id, USCContent.links.isnot(None)
        )
        for row in query.yield_per(BATCH):
            references[row.usc_ident].append((row.content_str, row.links))

    idents = sorted(x for x in references if x)
    rows = links = 0
    for first in range(0, len(idents), BATCH):
        query = session.query(
            USCContent.usc_content_id, USCContent.usc_ident, USCContent.content_str
        ).filter(
            USCContent.version_id == target.version_id,
            USCContent.usc_ident.in_(idents[first : first + BATCH]),
        )
        updates = []
        for row in query:
            found = max(
                (
                    copy_links(text, x, row.content_str or "")
                    for text, x in references[row.usc_ident]
                ),
                key=len,
            )
            if found:
                updates.append({"usc_content_id": row.usc_content_id, "links": found})
                links += len(found)
        rows += len(updates)
        session.bulk_update_mappings(USCContent, updates)

    print(f"{links} links for {rows} rows of {target.short_title}")
    if dry_run:
        session.rollback()
        print("Dry run, nothing was changed")
        return
    target.parser_version = LINKS_VERSION
    session.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description="Copies links to the original release")
    parser.add_argument(
        "--dry-run", action="store_true", help="only count what would be linked"
    )
    add_links(parser.parse_args().dry_run)


if __name__ == "__main__":
    main()
