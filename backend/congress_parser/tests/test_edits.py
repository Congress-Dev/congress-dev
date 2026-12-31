"""Tests for the wording of amendments, from the text of a clause to its diffs"""

import pytest

from congress_db.models import USCContent
from congress_parser.actions.apply import find_sentences
from congress_parser.actions.edits import AnchorKind, EditKind, parse_edits
from congress_parser.tests.test_apply_actions import (  # noqa: F401
    AMENDED,
    SECTION,
    clause,
    code,
    new,
    quoted,
)


@pytest.mark.parametrize(
    "text, kinds",
    [
        ('by striking "a" and inserting a semicolon; and', [EditKind.STRIKE]),
        ('by inserting "a" after "b";', [EditKind.INSERT]),
        ("by inserting after clause (ii) the following:", [EditKind.INSERT]),
        ("by inserting after section 5 of such title the following new sections:", [EditKind.INSERT]),
        ("by adding at the end the following new subparagraphs:", [EditKind.APPEND]),
        ("by striking paragraphs (2) and (3) and inserting the following:", [EditKind.REPLACE]),
        ("by amending subsection (a) to read as follows:", [EditKind.REPLACE]),
        ("Section 5 (42 U.S.C. 10) is amended to read as follows:", [EditKind.REPLACE]),
        ("by striking paragraph (2);", [EditKind.REPEAL]),
        ("Section 5 (42 U.S.C. 10) is hereby repealed.", [EditKind.REPEAL]),
        ("by redesignating paragraph (2) as paragraph (3); and", [EditKind.REDESIGNATE]),
        (
            'by striking "and" at the end of paragraph (1), by striking the period at the '
            'end of paragraph (2) and inserting ", and", and by adding at the end the '
            "following new paragraph:",
            [EditKind.STRIKE, EditKind.STRIKE, EditKind.APPEND],
        ),
        ("by moving paragraph (2) 2 ems to the left;", [EditKind.UNKNOWN]),
        # Not about existing law
        ("The Secretary shall improve safety by adding staff.", []),
        ("The term State means each of the several States.", []),
    ],
)
def test_parse_edits(text, kinds):
    assert [x.kind for x in parse_edits(text)] == kinds


def test_parts_of_a_clause():
    [edit] = parse_edits(
        'in the second sentence, by striking "a" and all that follows through the period '
        'at the end and inserting "b.";'
    )
    assert edit.sentence == 1
    assert edit.target.texts == ["a"]
    assert edit.through.kind == AnchorKind.ENDING
    assert edit.new.texts == ["b."]


def test_references_with_asides():
    [edit] = parse_edits(
        "by inserting after paragraph (52), as redesignated by paragraph (1), the following:"
    )
    assert [x.path for x in edit.target.parts] == [["52"]]
    [edit] = parse_edits(
        "by redesignating paragraphs (5) and (7) as new paragraphs (4) and (5), respectively."
    )
    assert [x.path[0] for x in edit.names] == ["4", "5"]


def test_find_sentences():
    text = 'See 5 U.S.C. 1. The Act of Jan. 5 applies. It ends "here." Done.'
    assert [text[x:y] for x, y in find_sentences(text)] == [
        "See 5 U.S.C. 1.",
        "The Act of Jan. 5 applies.",
        'It ends "here."',
        "Done.",
    ]


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            'in subsection (b)(1), by striking "one" and inserting a comma;',
            {"b/1": ",;"},
        ),
        ('in subsection (b)(2), by striking "; and" and inserting a period;', {"b/2": "two."}),
        ('in subsection (b)(2), by striking "and" at the end;', {"b/2": "two;"}),
        ('by striking "and" at the end of subsection (b)(2);', {"b/2": "two;"}),
        # The end of a list is the end of its last item
        ('in subsection (b), by striking "and" at the end;', {"b/2": "two;"}),
        (
            'in subsection (a), by striking "Attorney" and all that follows through "shall" '
            'and inserting "Secretary may";',
            {"a": "The Secretary may act."},
        ),
        (
            'in subsection (a), by striking "General" and all that follows through the '
            'period at the end and inserting "rests.";',
            {"a": "The Attorney rests."},
        ),
        (
            'in subsection (b), by striking "one report" and all that follows through "two" '
            'and inserting "three";',
            {"b": "The agency shall include three", "b/1": "", "b/2": "; and"},
        ),
        # Several edits, also of the same text
        (
            'in subsection (a), by striking "shall" and inserting "may" and by inserting '
            '"promptly" after "act";',
            {"a": "The Attorney General may act promptly."},
        ),
        (
            'in subsection (a), by striking "Attorney" and "act" and inserting "Major" and '
            '"rest", respectively;',
            {"a": "The Major General shall rest."},
        ),
        (
            'by striking "one" in subsection (b)(1) and inserting "1", and by striking "two" '
            'in subsection (b)(2) and inserting "2";',
            {"b/1": "1;", "b/2": "2; and"},
        ),
        (
            'in subsection (a), by inserting "or not" before the period at the end;',
            {"a": "The Attorney General shall act or not."},
        ),
        (
            "in subsection (a), by striking the first sentence and inserting the following: "
            '"Nothing."',
            {"a": "Nothing."},
        ),
        (
            'in paragraphs (1) and (2) of subsection (b), by striking the semicolon;',
            {"b/1": "one", "b/2": "two and"},
        ),
        ("by striking subsections (b) and (c).", {"b": "", "b/1": "", "b/2": "", "c": ""}),
        # Already there
        ('in subsection (a), by inserting "General" after "Attorney";', {}),
        ('in subsection (a), by inserting "Attorney" before "General";', {}),
        # "Attorney General" is only in (a), but "one" is in both (b) and (b)(1)
        ('by striking "Attorney General" and inserting "Major";', {"a": "The Major shall act."}),
        ('by striking "one";', {}),
        ('in subsection (a), by striking "missing" and inserting "found";', {}),
        # Tables of contents aren't in the US Code that we store
        ("in the table of sections, by striking the item relating to section 10;", {}),
    ],
)
def test_wording(code, text, expected):  # noqa: F811
    diffs = code.apply(clause(AMENDED, clause(text)))
    assert {k.removeprefix(f"{SECTION}/"): v.content_str for k, v in diffs.items()} == expected


def test_heading(code):  # noqa: F811
    diffs = code.apply(
        clause(
            AMENDED,
            clause(
                'in subsection (b), in the heading, by striking "REPORTS" and inserting "Plans";'
            ),
        )
    )
    assert {k: (v.heading, v.content_str) for k, v in diffs.items()} == {
        f"{SECTION}/b": ("Plans", None)
    }


def test_text_becomes_a_part(code):  # noqa: F811
    diffs = code.apply(
        clause(
            AMENDED,
            clause(
                'in subsection (a), by striking "The Attorney General" and inserting the following:',
                quoted(new("(1)", "The Secretary", type="paragraph", heading="In general")),
            ),
        )
    )
    assert {k: v.content_str for k, v in diffs.items()} == {
        f"{SECTION}/a": "(1) In general.-The Secretary shall act."
    }


def test_text_followed_by_parts(code):  # noqa: F811
    block = quoted(new("(A)", "x; and"), new("(B)", "y."))
    block["text"] = "act on-"
    diffs = code.apply(
        clause(
            AMENDED,
            clause('in subsection (a), by striking "act." and inserting the following:', block),
        )
    )
    assert {k: v.content_str for k, v in diffs.items()} == {
        f"{SECTION}/a": "The Attorney General shall act on-",
        f"{SECTION}/a/A": "x; and",
        f"{SECTION}/a/B": "y.",
    }


def test_text_after_a_list(code):  # noqa: F811
    diffs = code.apply(
        clause(
            AMENDED,
            clause('in subsection (b), by adding at the end the following: "It is final."'),
        )
    )
    assert {k: v.content_str for k, v in diffs.items()} == {
        f"{SECTION}/b/continuation": "It is final."
    }
    assert code.contents[f"{SECTION}/b/continuation"].order_number == 2


def test_insert_before_a_part(code):  # noqa: F811
    code.apply(
        clause(
            AMENDED,
            clause(
                "by inserting before subsection (b) the following:",
                quoted(new("(a-1)", "New.")),
            ),
        )
    )
    # Views put new content first in a tie, and (b) has order 1
    assert code.contents[f"{SECTION}/a-1"].order_number == 1


def test_quoted_blocks_in_order(code):  # noqa: F811
    diffs = code.apply(
        clause(
            "Section 5 of the X Act (42 U.S.C. 10) is amended by inserting after subsection "
            "(a) the following: ; and by adding at the end the following:",
            quoted(new("(a-1)", "First.")),
            quoted(new("(d)", "Second.")),
        )
    )
    assert {k: v.content_str for k, v in diffs.items()} == {
        f"{SECTION}/a-1": "First.",
        f"{SECTION}/d": "Second.",
    }


def test_clauses_that_edit_the_same_text(session, code):  # noqa: F811
    from congress_db.models import USCContentDiff

    with pytest.raises(AssertionError, match="conflicting diffs"):
        code.apply(
            clause(
                AMENDED,
                clause('in subsection (a), by striking "shall" and inserting "may";'),
                clause('in subsection (a), by striking "act" and inserting "rest";'),
            )
        )
    # Each clause has its diff, and all show the result of both
    texts = session.query(USCContentDiff.content_str).all()
    assert texts == [("The Attorney General may rest.",)] * 2


def test_redesignated_part_goes_by_its_new_name(session, code):  # noqa: F811
    from congress_db.models import USCContentDiff

    with pytest.raises(AssertionError, match="conflicting diffs"):
        code.apply(
            clause(
                AMENDED,
                clause("by redesignating subsection (c) as subsection (d);"),
                clause('in subsection (d), as so redesignated, by striking "now";'),
            )
        )
    [diff] = {
        (x.section_display, "now" in x.content_str)
        for x in session.query(USCContentDiff).all()
    }
    assert diff == ("(d)", False)


def test_new_section_goes_by_its_number(session, code):  # noqa: F811
    text = "Chapter 1 of title 42, United States Code, is amended by adding at the end the following new section:"
    diffs = code.apply(clause(text, quoted(new("11.", "Eleven.", type="section"))))
    assert {k: v.content_str for k, v in diffs.items()} == {"/us/usc/t42/s11": "Eleven."}
    root = session.query(USCContent).filter_by(usc_ident="/us/usc/t42/s11").one()
    assert root.parent_id is None
    # The numbers of an Act aren't those of the title that it is in
    text = "The X Act (42 U.S.C. 10 et seq.) is amended by adding at the end the following:"
    assert code.apply(clause(text, quoted(new("12.", "No.", type="section")))) == {}
