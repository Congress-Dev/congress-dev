"""Tests for how run_through.py turns bill XML into LegislationContent"""

from datetime import datetime

import pytest
from lxml import etree

from congress_parser.run_through import (
    UNKNOWN_TITLE,
    count_structure,
    find_body,
    find_effective_date,
    find_title,
    recursive_bill_content,
)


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


ENGROSSED_AMENDMENT = b"""<amendment-doc>
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dublinCore>
<dc:title>119 HR 1 EAS: Some Act: A Beginning</dc:title><dc:date>2025-07-02</dc:date>
</dublinCore></metadata>
<engrossed-amendment-form><action><action-date date="20250701">July 1, 2025</action-date>
</action></engrossed-amendment-form>
<engrossed-amendment-body>
<section id="R" section-type="resolved"><text>That the bill do pass with the following</text>
</section>
<amendment><amendment-instruction><text>Strike all after the first word, and insert:</text>
</amendment-instruction><amendment-block><section id="S1"><enum>1.</enum>
<text>Section 5 of title 5, United States Code, is repealed.</text></section>
</amendment-block></amendment>
</engrossed-amendment-body></amendment-doc>"""


def test_engrossed_amendment():
    root = etree.fromstring(ENGROSSED_AMENDMENT)
    session = FakeSession()
    recursive_bill_content(None, find_body(root), 0, 1, session)
    assert [(x.content_type, x.parent_id) for x in session.rows] == [
        ("legis-body", None),
        ("section", 1),
        ("amendment", 1),
        ("amendment-instruction", 3),
        ("amendment-block", 3),
        ("section", 5),
    ]
    assert session.rows[5].content_str.startswith("Section 5 of title 5")
    assert find_title(root) == "Some Act: A Beginning"
    assert find_effective_date(root) == datetime(2025, 7, 1)


def test_title_and_date_without_metadata():
    root = etree.fromstring(
        """<bill><form><official-title>To name a post office the
        <quote>Example</quote>.</official-title></form><legis-body/>
        <attestation><attestation-date date="20251216">Passed</attestation-date>
        </attestation></bill>"""
    )
    assert find_title(root) == 'To name a post office the "Example".'
    assert find_effective_date(root) == datetime(2025, 12, 16)
    assert find_effective_date(etree.fromstring("<bill/>")) is None
    assert find_title(etree.fromstring("<bill/>")) == UNKNOWN_TITLE


def section(number, text):
    return f"<section id='S{number}'><enum>{number}.</enum><text>{text}</text></section>"


@pytest.mark.parametrize(
    "bodies,expected",
    [
        # Reported with an amendment that replaces everything
        (
            [section(1, "struck") + section(2, "struck"), section(1, "new")],
            ["new"],
        ),
        # Split up for no reason, as in S. 1097 of the 119th Congress
        ([section(1, "title"), section(2, "rest")], ["title", "rest"]),
    ],
)
def test_more_than_one_body(bodies, expected):
    xml = "".join(f"<legis-body>{x}</legis-body>" for x in bodies)
    body = find_body(etree.fromstring(f"<bill>{xml}</bill>"))
    assert [x.findtext("text") for x in body] == expected
