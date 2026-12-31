"""
End to end tests for actions/parser.py and the bill import, against a real database
(see conftest.py).
"""

import pytest
from sqlalchemy import func

import congress_parser.actions.parser as action_parser
import congress_parser.run_through as run_through
from congress_db.models import (
    Congress,
    Legislation,
    LegislationChamber,
    LegislationContent,
    LegislationType,
    LegislationVersion,
    LegislationVersionEnum,
    USCChapter,
    USCContent,
    USCContentDiff,
    USCRelease,
    USCSection,
    Version,
)

SECTION = "/us/usc/t42/s10"
AMENDED = "Section 5 of the X Act (42 U.S.C. 10) is amended-"


class Code:
    """A small US Code release, plus an older one that must never be used"""

    def __init__(self, session):
        self.session = session
        self.old_release = self.add(Version())
        self.release = self.add(Version())
        self.chapters = {
            x.version_id: self.add(
                USCChapter(short_title="42", version_id=x.version_id)
            )
            for x in [self.old_release, self.release]
        }
        self.add_section(
            "10",
            [
                ("a", "In general", "The Attorney General shall act.", []),
                (
                    "b",
                    "Reports",
                    "The agency shall include one report in each year.",
                    [("1", None, "one;", []), ("2", None, "two; and", [])],
                ),
                ("c", None, 'See <usccite src="/usc/42/9">section 9</usccite> now', []),
            ],
        )
        self.add_section("100", [("a", None, "The Attorney General may sue.", [])])
        session.commit()

    def add(self, item):
        self.session.add(item)
        self.session.flush()
        return item

    def add_section(self, number, children):
        version_id = self.release.version_id
        section = self.add(
            USCSection(
                usc_ident=f"/us/usc/t42/s{number}",
                number=number,
                usc_chapter_id=self.chapters[version_id].usc_chapter_id,
                version_id=version_id,
            )
        )

        def add_content(ident, heading, content_str, nested, parent_id, order):
            content = self.add(
                USCContent(
                    usc_ident=ident,
                    heading=heading,
                    content_str=content_str,
                    section_display=f"({ident.rsplit('/')[-1]})",
                    parent_id=parent_id,
                    order_number=order,
                    usc_section_id=section.usc_section_id,
                    version_id=version_id,
                )
            )
            for index, (name, *rest) in enumerate(nested):
                add_content(f"{ident}/{name}", *rest, content.usc_content_id, index)

        add_content(section.usc_ident, "Title", None, children, None, 0)

    def apply(self, *clauses):
        """Parses a bill made of the clauses and returns {ident: diff}"""
        version = self.add(Version(base_id=self.release.version_id))
        legislation = self.add(
            Legislation(
                number=1,
                chamber=LegislationChamber.House,
                legislation_type=LegislationType.Bill,
                version_id=version.version_id,
            )
        )
        bill = self.add(
            LegislationVersion(
                legislation_id=legislation.legislation_id,
                version_id=version.version_id,
            )
        )

        def add_clause(item, parent_id):
            content = self.add(
                LegislationContent(
                    content_type=item.get("type", "paragraph"),
                    section_display=item.get("display"),
                    heading=item.get("heading"),
                    content_str=item.get("text"),
                    parent_id=parent_id,
                    legislation_version_id=bill.legislation_version_id,
                )
            )
            for child in item.get("children", []):
                add_clause(child, content.legislation_content_id)

        for item in clauses:
            add_clause(item, None)
        self.session.commit()
        action_parser.parse_bill_for_actions(bill)
        rows = (
            self.session.query(USCContent, USCContentDiff)
            .join(USCContentDiff)
            .filter(USCContentDiff.version_id == version.version_id)
            .order_by(USCContentDiff.usc_content_diff_id)
            .all()
        )
        chapter_id = self.chapters[self.release.version_id].usc_chapter_id
        assert {x.usc_chapter_id for _, x in rows} <= {chapter_id}
        assert len({x.usc_content_id for x, _ in rows}) == len(rows), "conflicting diffs"
        self.contents = {x.usc_ident: x for x, _ in rows}
        return {x.usc_ident: diff for x, diff in rows}


@pytest.fixture
def code(session, monkeypatch):
    monkeypatch.setattr(action_parser, "PARSER_SESSION", session)
    return Code(session)


def clause(text, *children):
    return {"text": text, "children": list(children)}


def quoted(*children):
    return {"type": "quoted-block", "children": list(children)}


def new(display, text, *children, type="subsection", heading=None):
    return {
        "type": type,
        "display": display,
        "heading": heading,
        "text": text,
        "children": list(children),
    }


@pytest.mark.parametrize(
    "text, ident, expected",
    [
        (
            'in subsection (a), by striking "shall act" and inserting "may act";',
            "/a",
            "The Attorney General may act.",
        ),
        (
            'in subsection (b), by striking "in" and inserting "during";',
            "/b",
            "The agency shall include one report during each year.",
        ),
        (
            'in subsection (a), by striking the period at the end and inserting "; and"',
            "/a",
            "The Attorney General shall act; and",
        ),
        (
            'in subsection (a), by inserting "promptly" after "shall";',
            "/a",
            "The Attorney General shall promptly act.",
        ),
        (
            'in subsection (a), by inserting before the period at the end the following: ", or not"',
            "/a",
            "The Attorney General shall act, or not.",
        ),
        (
            'in subsection (a), by adding at the end the following: "It may delegate."',
            "/a",
            "The Attorney General shall act. It may delegate.",
        ),
        (
            # The stored text has a citation tag in the middle of this
            'in subsection (c), by striking "See section 9" and inserting "Look";',
            "/c",
            "Look now",
        ),
        (
            # The mention of paragraph (1) isn't the target
            'in subsection (a), by striking "act" and inserting "act under paragraph (1)";',
            "/a",
            "The Attorney General shall act under paragraph (1).",
        ),
    ],
)
def test_text_edits(code, text, ident, expected):
    diffs = code.apply(clause(AMENDED, clause(text)))
    assert list(diffs) == [SECTION + ident]
    diff = diffs[SECTION + ident]
    assert diff.content_str == expected
    # None means unchanged, while "" would show the heading as removed
    assert diff.heading is None


@pytest.mark.parametrize(
    "text",
    [
        'by striking "Attorney General" each place such term appears and inserting "Secretary"',
        'by striking "Attorney General" each place it appears and inserting "Secretary";',
        'by striking "Attorney General" and inserting "Secretary" each place it appears;',
    ],
)
def test_each_place_stays_in_section(code, text):
    diffs = code.apply(clause(AMENDED, clause(text)))
    assert {k: v.content_str for k, v in diffs.items()} == {
        f"{SECTION}/a": "The Secretary shall act."
    }


def test_context_survives_unrecognised_clause(code):
    edit = clause('in subsection (a), by striking "shall" and inserting "may";')
    diffs = code.apply(clause(AMENDED, clause("with respect to duties:", edit)))
    assert list(diffs) == [f"{SECTION}/a"]


def test_nearest_complete_cite_wins(code):
    edit = clause('in subsection (a), by striking "shall" and inserting "may";')
    diffs = code.apply(
        clause(
            "Title I of the X Act (42 U.S.C. 1 et seq.) is amended-",
            clause("in section 5 (42 U.S.C. 10)-", edit),
        )
    )
    assert list(diffs) == [f"{SECTION}/a"]


def test_act_section_number_is_not_a_usc_section(code):
    diffs = code.apply(
        clause(
            "The X Act (42 U.S.C. 100) is amended-",
            clause('in section 10(a), by striking "Attorney" and inserting "Major";'),
        )
    )
    assert diffs == {}


def test_insert_at_end(code):
    diffs = code.apply(
        clause(
            "Section 5 of the X Act (42 U.S.C. 10) is amended by adding at the end the following:",
            quoted(
                new("(d)", "Text d.", new("(1)", "One."), new("(2)", "Two.")),
                new("(e)", "Text e.", heading="E"),
            ),
        )
    )
    assert {k: v.content_str for k, v in diffs.items()} == {
        f"{SECTION}/d": "Text d.",
        f"{SECTION}/d/1": "One.",
        f"{SECTION}/d/2": "Two.",
        f"{SECTION}/e": "Text e.",
    }
    orders = [code.contents[f"{SECTION}/{x}"].order_number for x in ["d", "e"]]
    assert orders == [3, 4]
    assert code.contents[f"{SECTION}/d/2"].order_number == 1


@pytest.mark.parametrize(
    "path, order, expected",
    [("", 3, {"d": 3, "e": 3}), ("/a", 0, {"d": 0, "e": 0})],
)
def test_insert_at_end_goes_before_the_text_that_follows(code, path, order, expected):
    parent = code.session.query(USCContent).filter_by(usc_ident=SECTION + path).one()
    code.add(
        USCContent(
            usc_ident=f"{SECTION}{path}/continuation",
            content_type="{http://xml.house.gov/schemas/uslm/1.0}continuation",
            content_str="This applies to all of the above.",
            parent_id=parent.usc_content_id,
            order_number=order,
            usc_section_id=parent.usc_section_id,
            version_id=parent.version_id,
        )
    )
    where = " in subsection (a)," if path else ""
    code.apply(
        clause(
            f"Section 5 of the X Act (42 U.S.C. 10) is amended{where} by adding at the end the following:",
            quoted(new("(d)", "Text d."), new("(e)", "Text e.")),
        )
    )
    # The views put changed content first in a tie
    orders = {x: code.contents[f"{SECTION}{path}/{x}"].order_number for x in expected}
    assert orders == expected


def test_insert_in_the_middle(code):
    diffs = code.apply(
        clause(
            AMENDED,
            clause(
                "by inserting after subsection (a) the following:",
                quoted(new("(a-1)", "New 1."), new("(a-2)", "New 2.")),
            ),
        )
    )
    assert list(diffs) == [f"{SECTION}/a-1", f"{SECTION}/a-2"]
    # Neither may end up after the existing (b), which has order 1
    assert [x.order_number for x in code.contents.values()] == [1, 1]


def test_insert_sections(code):
    diffs = code.apply(
        clause(
            "The X Act is amended by inserting after section 5 (42 U.S.C. 10) the following:",
            quoted(
                new("Sec. 10A.", "Whole text.", type="section", heading="First"),
                new("10B.", None, new("(a)", "Sub."), type="section"),
            ),
        )
    )
    assert {k: v.content_str for k, v in diffs.items()} == {
        "/us/usc/t42/s10A": "Whole text.",
        "/us/usc/t42/s10B/a": "Sub.",
    }


@pytest.mark.parametrize(
    "item",
    [
        clause(
            AMENDED,
            clause(
                "by striking subsection (b) and inserting the following:",
                quoted(new("(b)", "New b.", new("(1)", "New one."))),
            ),
        ),
        clause(
            "Section 5 of the X Act (42 U.S.C. 10(b)) is amended to read as follows:",
            quoted(new("(b)", "New b.", new("(1)", "New one."))),
        ),
    ],
)
def test_replace(session, code, item):
    code.apply(item)
    # The old and the new (1) share an ident, so look at the rows instead
    rows = (
        session.query(USCContent.usc_ident, USCContentDiff.content_str)
        .join(USCContentDiff)
        .order_by(USCContentDiff.usc_content_diff_id)
        .all()
    )
    assert sorted(map(tuple, rows)) == [
        (f"{SECTION}/b", "New b."),
        (f"{SECTION}/b/1", ""),
        (f"{SECTION}/b/1", "New one."),
        (f"{SECTION}/b/2", ""),
    ]


@pytest.mark.parametrize(
    "text, struck",
    [
        ("by striking subsection (b);", ["b", "b/1", "b/2"]),
        ("in subsection (b), by striking paragraph (2);", ["b/2"]),
        ("in subsection (b), by striking paragraphs (1) and (2);", ["b/1", "b/2"]),
        # Nothing may be struck when the target doesn't exist
        ("by striking subsection (z);", []),
    ],
)
def test_strike_structure(code, text, struck):
    diffs = code.apply(clause(AMENDED, clause(text)))
    assert sorted(diffs) == [f"{SECTION}/{x}" for x in struck]
    assert all(x.content_str == "" for x in diffs.values())


def test_redesignate(code):
    diffs = code.apply(
        clause(
            AMENDED,
            clause("by redesignating subsections (b) and (c) as subsections (c) and (d);"),
        )
    )
    assert {k: v.section_display for k, v in diffs.items()} == {
        f"{SECTION}/b": "(c)",
        f"{SECTION}/c": "(d)",
    }
    assert all(x.content_str is None for x in diffs.values())


BILL_XML = """
<bill><legis-body>
    <section id="S1"><enum>1.</enum><header>One</header><text>First.</text></section>
    <section id="S2"><enum>2.</enum><text>Second.</text></section>
</legis-body></bill>
"""


@pytest.fixture
def import_bill(session, monkeypatch):
    version = Version()
    session.add(version)
    session.flush()
    session.add_all(
        [
            USCRelease(version_id=version.version_id, completed_at=func.now()),
            Congress(session_number=119),
        ]
    )
    session.commit()
    monkeypatch.setattr(run_through, "Session", lambda: session)
    monkeypatch.setattr(run_through, "init_session", lambda: None)
    monkeypatch.setattr(run_through, "extract_sponsors_from_api", lambda *args: None)
    run_through.get_congress_from_session_number.cache_clear()
    bill = {
        "bill_number": 1,
        "bill_version": "IH",
        "chamber": "House",
        "congress_session": "119",
    }
    return lambda: run_through.parse_bill(BILL_XML, "1", bill, {"file": "x"})


def test_interrupted_import_is_repeated(session, import_bill, monkeypatch):
    original = run_through.recursive_bill_content

    def crash(*args):
        original(*args)
        raise RuntimeError("interrupted")

    monkeypatch.setattr(run_through, "recursive_bill_content", crash)
    assert import_bill() is None
    assert session.query(LegislationContent).count() == 0

    monkeypatch.setattr(run_through, "recursive_bill_content", original)
    version_id = import_bill()
    assert version_id is not None
    assert session.query(LegislationVersion).count() == 1
    assert session.query(LegislationContent).count() == 3
    # And now it's done
    assert import_bill() is None


def test_partial_content_is_replaced(session, import_bill):
    import_bill()
    session.query(LegislationVersion).update({"completed_at": None})
    session.query(LegislationContent).filter_by(lc_ident="S2").delete()
    session.commit()
    assert import_bill() is not None
    assert session.query(LegislationContent).count() == 3


def test_complete_import_without_date_is_kept(session, import_bill):
    import_bill()
    before = {x.legislation_content_id for x in session.query(LegislationContent)}
    session.query(LegislationVersion).update({"completed_at": None})
    session.commit()
    assert import_bill() is None
    after = {x.legislation_content_id for x in session.query(LegislationContent)}
    assert after == before


def test_completed_import_without_content_is_repeated(session, import_bill):
    import_bill()
    session.query(LegislationContent).delete()
    session.query(Legislation).update({"title": run_through.UNKNOWN_TITLE})
    session.commit()
    assert import_bill() is not None
    assert session.query(LegislationContent).count() == 3
