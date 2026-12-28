"""Tests for how run_through.py turns bill XML into LegislationContent"""

from lxml import etree

from congress_parser.run_through import count_structure, recursive_bill_content


class FakeSession:
    def __init__(self):
        self.rows = []

    def add(self, row):
        self.rows.append(row)
        row.legislation_content_id = len(self.rows)

    def flush(self):
        pass


def parse(xml):
    session = FakeSession()
    recursive_bill_content(None, etree.fromstring(xml), 0, 1, session)
    return session.rows


def test_nothing_is_lost():
    rows = parse(
        """<legis-body><!-- note --><section id="S1"><enum>1.</enum>
        <header>Changes to <act-name>X Act</act-name> rules</header>
        <text>Section 5 is amended-</text>
        <paragraph id="P1"><enum>(1)</enum><text>by striking <quote>a</quote>;</text></paragraph>
        <continuation-text>and more.</continuation-text>
        </section></legis-body>"""
    )
    assert [
        (x.content_type, x.parent_id, x.lc_ident, x.section_display, x.heading)
        for x in rows
    ] == [
        ("legis-body", None, None, None, None),
        ("section", 1, "S1", "1.", "Changes to X Act rules"),
        ("paragraph", 2, "P1", "(1)", None),
        ("continuation-text", 2, None, None, None),
    ]
    assert [x.content_str for x in rows] == [
        None,
        "Section 5 is amended-",
        'by striking "a";',
        "and more.",
    ]


def test_element_with_a_single_child():
    rows = parse(
        """<legis-body><section id="S1"><enum>1.</enum><text>x</text>
        <quoted-block id="Q"><section id="S2"><enum>2.</enum><text>y</text></section>
        </quoted-block></section></legis-body>"""
    )
    assert [x.content_type for x in rows] == [
        "legis-body",
        "section",
        "quoted-block",
        "section",
    ]
    assert rows[3].parent_id == rows[2].legislation_content_id


def test_count_structure_never_exceeds_what_is_stored():
    xml = """<legis-body><section id="S1"><enum>1.</enum><text>x</text>
        <quoted-block id="Q"><section id="S2"><enum>2.</enum><text>y</text></section>
        </quoted-block></section><section id="S3"><text>z</text></section></legis-body>"""
    assert count_structure(etree.fromstring(xml)) <= len(parse(xml)) - 1
