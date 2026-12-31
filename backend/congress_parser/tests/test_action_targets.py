"""Tests for which text and which part of the US Code an action targets"""

import pytest

from congress_db.models import LegislationActionParse
from congress_parser.actions.parser import resolve_citation
from congress_parser.actions.utils import expand_references, strike_emulation
from congress_parser.utils.cite_parser import find_default_title, parse_text_for_cite
from congress_parser.utils.quotes import split_quotes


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
        # The level tells letters and roman numerals apart
        ("clauses (i) through (iv)", ["i", "ii", "iii", "iv"]),
        ("subsections (h) through (j)", ["h", "i", "j"]),
        ("items (aa) through (cc)", ["aa", "bb", "cc"]),
        ("paragraphs (2A) through (4)", []),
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
        ("Section 45(a) of the Internal Revenue Code of 1986 is amended", "/us/usc/t26/s45/a"),
        ("Part IV of chapter 1 of the Internal Revenue Code of 1986 is amended by inserting after section 45A the following new section:", "/us/usc/t26/s45A"),
        ("Chapter 1209 of title 10, United States Code, is amended-", "/us/usc/t10"),
        # Only the section matters, not what follows it
        ("Section 5 (42 U.S.C. 10(b)(1) note; Public Law 101-1) is amended", "/us/usc/t42/s10/b/1/note"),
        ("Section 5 (42 U.S.C. 10, 11) is amended", "/us/usc/t42/s10"),
        ("The X Act (42 U.S.C. 10 et seq.) is amended", "/us/usc/t42"),
        # The matter before a paragraph isn't in the paragraph
        ("in subsection (a), in the matter preceding paragraph (1), by striking", "/a"),
        ("in the matter preceding paragraph (1) of subsection (a), by striking", "/a"),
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
        # Subsections are directly below the section
        (["Section 5 (42 U.S.C. 10(b)) is amended-", "in subsection (c), by striking"], "/us/usc/t42/s10/c"),
        (["Section 5 (42 U.S.C. 10) is amended-", "in subsection (b)-", "in subsection (c),", "in paragraph (1),"], "/us/usc/t42/s10/c/1"),
        (["Title 5, United States Code, is amended-", "in section 922-", "in subsection (a),"], "/us/usc/t5/s922/a"),
        (["Title 5, United States Code, is amended-", "in section 9(a), by striking"], "/us/usc/t5/s9/a"),
        (["Section 45 of the Internal Revenue Code of 1986 is amended", "Section 46(a) of such Code is amended"], "/us/usc/t26/s46/a"),
        (["Title 5, United States Code, is amended-", "Section 9 of the X Act is amended"], None),
    ],
)
def test_resolve_citation(texts, expected):
    *parents, action = [
        LegislationActionParse(citations=parse_text_for_cite(x)) for x in texts
    ]
    assert resolve_citation(action, parents) == expected


def test_title_from_the_rest_of_the_bill():
    section = LegislationActionParse(citations=parse_text_for_cite("Section 9 is amended"))
    such = LegislationActionParse(
        citations=parse_text_for_cite("Section 9 of such Code is amended")
    )
    act = LegislationActionParse(citations=parse_text_for_cite("Section 9 of the X Act is"))
    assert resolve_citation(section, [], default_title="26") == "/us/usc/t26/s9"
    assert resolve_citation(section, [], last_title="26") is None
    assert resolve_citation(such, [], last_title="26") == "/us/usc/t26/s9"
    assert resolve_citation(act, [], default_title="26", last_title="26") is None


def test_find_default_title():
    text = (
        "Except as otherwise expressly provided, whenever in this {} an amendment or "
        "repeal is expressed in terms of an amendment to, or repeal of, a section or "
        "other provision, the reference shall be considered to be made to a section or "
        "other provision of {}."
    )
    code = "the Internal Revenue Code of 1986"
    assert find_default_title(text.format("Act", code)) == ("act", "26")
    code = "title 38, United States Code"
    assert find_default_title(text.format("title", code)) == ("title", "38")
    assert find_default_title(text.format("Act", "the X Act")) is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ('by striking "a" and inserting "b";', ("by striking «0» and inserting «1»;", ["a", "b"])),
        ('inserting "the term "X" means"; and', ("inserting «0»; and", ['the term "X" means'])),
        ('striking " and" at', ("striking «0» at", [" and"])),
        ('inserting "the rest', ("inserting «0»", ["the rest"])),
        ("nothing", ("nothing", [])),
    ],
)
def test_split_quotes(text, expected):
    assert split_quotes(text) == expected
