from typing import List, Optional, Tuple

from pydantic import BaseModel


class ClauseMatch(BaseModel):
    """A clause with the words. The ranges are where they are, as [start, end]"""

    legislation_content_id: int
    heading_ranges: List[Tuple[int, int]]
    content_ranges: List[Tuple[int, int]]


class CodeMatch(BaseModel):
    """A section of the US Code that a clause changes, with the words in what changes"""

    legislation_content_id: int
    usc_section_id: int
    usc_ident: Optional[str]
    title: Optional[str]
    number: Optional[str]
    heading: Optional[str]
    excerpt: str
    excerpt_ranges: List[Tuple[int, int]]


class BillSearchResult(BaseModel):
    # What was looked for besides the words of the search
    synonyms: List[str]
    clauses: List[ClauseMatch]
    code: List[CodeMatch]
    # Ids of sections without a match that are close in meaning, the closest first
    related: List[int]
