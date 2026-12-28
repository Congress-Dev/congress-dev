"""Tests for which text and which part of the US Code an action targets"""

import pytest

from congress_db.models import LegislationActionParse
from congress_parser.actions.parser import resolve_citation
from congress_parser.actions.utils import expand_references, strike_emulation
from congress_parser.utils.cite_parser import parse_text_for_cite


@pytest.mark.parametrize(
    "to_strike, to_replace, target, multiple, expected",
    [
        # Whole words only, and only the first unless told otherwise
        ("in", "during", "include it in May in Rome", False, "include it during May in Rome"),
        ("in", "during", "include it in May in Rome", True, "include it during May during Rome"),
        # Neither text is a pattern
        ("a.b", r"\1 \g<0>", "axb a.b", False, r"axb \1 \g<0>"),
        ("$5", "$10", "pay $5 or $50", True, "pay $10 or $50"),
        # Citation tags don't get in the way
        (
            "under section 9",
            "here",
            'x under <usccite src="/usc/42/9">section 9</usccite> y',
            False,
            "x here y",
        ),
        (
            "x",
            "z",
            'x under <usccite src="/usc/42/9">section 9</usccite>',
            False,
            'z under <usccite src="/usc/42/9">section 9</usccite>',
        ),
        ("missing", "x", "unchanged  text", True, "unchanged  text"),
    ],
)
def test_strike_emulation(to_strike, to_replace, target, multiple, expected):
    assert strike_emulation(to_strike, to_replace, target, multiple) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("paragraphs (2), (3), and (5)", ["2", "3", "5"]),
        ("paragraphs (2) through (4)", ["2", "3", "4"]),
        ("subparagraphs (A) through (C)", ["A", "B", "C"]),
        # Could be letters or roman numerals
        ("clauses (i) through (iv)", []),
    ],
)
def test_expand_references(text, expected):
    assert expand_references(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("in section 5 (42 U.S.C. 10)-", "/us/usc/t42/s10"),
        ("section 5(a) of the X Act (42 U.S.C. 10(a)); by", "/us/usc/t42/s10/a"),
        ("Section 5 (42 U.S.C. 10(b)) is amended by striking paragraph (2);", "/us/usc/t42/s10/b/2"),
        ("in clause (i) of paragraph (2), by striking", "/2/i"),
        ("in paragraph (2), as added by subsection (c), by striking", "/2"),
        ('Section 5 (42 U.S.C. 10(c)) is amended by striking "paragraph (3)"', "/us/usc/t42/s10/c"),
        ("Section 101(a) of title 5, United States Code, is amended", "/us/usc/t5/s101/a"),
    ],
)
def test_cites(text, expected):
    assert [x["cite"] for x in parse_text_for_cite(text)] == [expected]


@pytest.mark.parametrize(
    "texts, expected",
    [
        # Outermost first
        (["Section 5 (42 U.S.C. 10) is amended-", "in subsection (a)-", "in paragraph (1),"], "/us/usc/t42/s10/a/1"),
        (["Title I (42 U.S.C. 1) is amended-", "in section 5 (42 U.S.C. 10)-", "in subsection (a),"], "/us/usc/t42/s10/a"),
        (["Section 101 of title 5, United States Code, is amended", "Section 9 of such title is amended"], "/us/usc/t5/s9"),
        # The number of a section in an Act isn't its number in the US Code
        (["The X Act (42 U.S.C. 10) is amended-", "in section 5(a), by striking"], None),
        (["in subsection (a),"], None),
    ],
)
def test_resolve_citation(texts, expected):
    *parents, action = [
        LegislationActionParse(citations=parse_text_for_cite(x)) for x in texts
    ]
    assert resolve_citation(action, parents) == expected
