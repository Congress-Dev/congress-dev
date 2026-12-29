"""Tests for reading the US Code XML. The structures are cut from release 119-162not155."""

import pytest

from congress_parser.importers.uscode_parser import UnknownElement, parse_title


def title(body: str, ident: str = "/us/usc/t2", tag: str = "title"):
    return parse_title(
        f"""<uscDoc xmlns="http://xml.house.gov/schemas/uslm/1.0" identifier="{ident}"
            xmlns:dc="http://purl.org/dc/elements/1.1/">
        <meta><dc:title>Title</dc:title></meta><main>
        <{tag} identifier="{ident}"><num value="2">Title 2—Appendix</num>
        <heading>THE CONGRESS</heading>{body}</{tag}></main></uscDoc>""".encode()
    )


def section(body: str, attributes: str = 'identifier="/us/usc/t2/s1" id="a"') -> str:
    return f"""<section {attributes}><num value="1">§ 1.</num>
        <heading> Oath</heading>{body}</section>"""


def only(parsed):
    (result,) = [x for x in parsed.walk() if x.content]
    return result


def test_text_after_children_is_kept_in_order():
    content = only(
        title(
            section(
                """<chapeau>He must be—</chapeau>
                <paragraph identifier="/us/usc/t2/s1/1"><num value="1">(1)</num>
                <content>a voter; and</content></paragraph>
                <paragraph identifier="/us/usc/t2/s1/2"><num value="2">(2)</num>
                <content>of age.</content></paragraph>
                <continuation>Otherwise he forfeits it.</continuation>"""
            )
        )
    ).content
    assert content.text == "He must be-"
    assert [(x.ident, x.text) for x in content.children] == [
        ("/us/usc/t2/s1/1", "a voter; and"),
        ("/us/usc/t2/s1/2", "of age."),
        ("/us/usc/t2/s1/continuation", "Otherwise he forfeits it."),
    ]


def test_inline_elements_do_not_add_spaces():
    content = only(
        title(
            section(
                "<content><p>See <ref>section 5</ref>, or</p><p>not.</p></content>"
            )
        )
    ).content
    assert content.text == "See section 5, or not."


def test_notes_are_separate():
    result = only(
        title(
            section(
                """<content>any <ref class="footnoteRef" idref="f">1</ref><note
                type="footnote" id="f"><num>1</num> So in original.</note> other</content>
                <sourceCredit>(June 1, 1789, ch. 1.)</sourceCredit>
                <notes type="uscNote"><note topic="amendments"><heading>Amendments
                </heading><p>1948—Added.</p><p>1990—Changed.</p></note></notes>"""
            )
        )
    )
    assert result.content.text == "any other"
    assert [(x.note_type, x.heading, x.text) for x in result.notes] == [
        ("footnote", None, "1 So in original."),
        ("sourceCredit", None, "(June 1, 1789, ch. 1.)"),
        ("amendments", "Amendments", "1948—Added.\n1990—Changed."),
    ]


def test_combined_sections_use_the_first_identifier():
    both = 'status="repealed" identifier="/us/usc/t2/s42a–1 /us/usc/t2/s42b"'
    assert only(title(section("", both))).ident == "/us/usc/t2/s42a-1"


def test_reorganization_plans():
    result = only(
        title(
            """<reorganizationPlans identifier="/us/usc/t5a/reorgPlans">
            <heading>REORGANIZATION PLANS</heading>
            <reorganizationPlan identifier="/us/usc/t5a/reorgPlan/1939/I">
            <heading>PLAN NO. I</heading><content>Text.</content></reorganizationPlan>
            </reorganizationPlans>""",
            "/us/usc/t5a",
            "appendix",
        )
    )
    assert (result.ident, result.number) == ("/us/usc/t5a/reorgPlan/1939/I", "1939-I")
    assert (result.heading, result.content.text) == ("PLAN NO. I", "Text.")
    assert result.tag == "section"


def test_sections_without_identifier_are_named_after_the_act():
    parsed = title(
        "".join(
            f"<compiledAct><heading>{x} ACT</heading>{section('', 'id=\"a\"')}</compiledAct>"
            for x in ["COMMITTEE", "ETHICS"]
        ),
        "/us/usc/t5a",
        "appendix",
    )
    assert parsed.name == "TITLE 2-APPENDIX"
    assert [x.ident for x in parsed.walk() if x.content] == [
        "/us/usc/t5a/COMMITTEE-ACT/s1",
        "/us/usc/t5a/ETHICS-ACT/s1",
    ]


def test_court_rules():
    parsed = title(
        """<courtRules><heading>BANKRUPTCY</heading>
        <part identifier="/us/usc/ptI"><num value="I">PART I</num><heading>CASE</heading>
        <courtRule identifier="/us/usc/ptI/rule1002"><num value="1002">Rule 1002.</num>
        <heading>Petition</heading><subsection identifier="/us/usc/ptI/rule1002/a">
        <num value="a">(a)</num><content>File it.</content></subsection></courtRule>
        </part></courtRules>""",
        "/us/usc/t11a",
        "appendix",
    )
    rule = only(parsed)
    assert rule.ident == "/us/usc/t11a/ptI/rule1002"
    assert rule.content.children[0].ident == "/us/usc/t11a/ptI/rule1002/a"
    assert [x.tag for x in parsed.walk()] == ["courtRules", "part", "section"]


def test_acts_in_the_title_18_appendix():
    ident = "/us/usc/t18a/pl/91/538"
    act = f"""<compiledAct identifier="{ident}"><heading>DETAINERS</heading>
        {section('<content>Text.</content>', f'identifier="{ident}/s1"')}</compiledAct>"""
    assert only(title(act, "/us/usc/t18a", "appendix")).ident == f"{ident}/s1"


def test_same_section_twice():
    parsed = title(section("<content>Old</content>") + section("<content>New</content>"))
    assert [(x.occurrence, x.content.text) for x in parsed.walk()] == [
        (1, "Old"),
        (2, "New"),
    ]


def test_hashes_only_change_with_the_text():
    def hashes(content="Text.", note="1948—Added.", guid="a"):
        result = only(
            title(
                section(
                    f"<content>{content}</content><notes><note><p>{note}</p></note></notes>",
                    f'identifier="/us/usc/t2/s1" id="{guid}"',
                )
            )
        )
        return result.content_hash, result.notes_hash

    content_hash, notes_hash = hashes()
    assert hashes(guid="b") == (content_hash, notes_hash)
    changed = hashes(content="Other text.")
    assert changed[0] != content_hash and changed[1] == notes_hash
    changed = hashes(note="1949—Added.")
    assert changed[0] == content_hash and changed[1] != notes_hash


def test_release_name_in_a_note_is_not_a_change():
    assert title("<note><p>Current through 119-154</p></note>").notes == []


def test_unknown_elements_are_an_error():
    with pytest.raises(UnknownElement, match="mystery"):
        title("<mystery>Text</mystery>")
    with pytest.raises(UnknownElement, match="mystery"):
        title(section("<mystery>Text</mystery>"))


def test_references_are_kept_apart_from_the_text():
    body = (
        "<content>See <ref href='/us/usc/t5/s552/a'>section 552(a) of title 5</ref>, "
        "<ref href='/us/pl/1/2'>Pub. L. 1-2</ref> and "
        "<ref href='/us/usc/t42/s210\u20131'>210\u20131</ref>.</content>"
    )
    content = only(title(section(body))).content
    assert content.text == "See section 552(a) of title 5, Pub. L. 1-2 and 210-1."
    assert [(content.text[x:y], href) for x, y, href in content.links] == [
        ("section 552(a) of title 5", "/us/usc/t5/s552/a"),
        ("210-1", "/us/usc/t42/s210-1"),
    ]


def test_references_in_notes():
    body = (
        "<content>Text</content><notes><note><heading>References</heading>"
        "<p><ref href='/us/usc/t2/s2'>Section 2</ref> applies.</p></note></notes>"
    )
    (note,) = only(title(section(body))).notes
    ((start, end, href),) = note.links
    assert (note.text[start:end], href) == ("Section 2", "/us/usc/t2/s2")
