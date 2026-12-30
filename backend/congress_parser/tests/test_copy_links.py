from congress_parser.importers.copy_links import copy_links

SECTION = "/us/usc/t20/s1001"


def linked(source: str, phrase: str, target: str) -> list:
    start = source.index(phrase)
    found = copy_links(source, [[start, start + len(phrase), SECTION]], target)
    return [target[x:y] for x, y, _ in found]


def test_copies_to_text_that_is_spaced_differently():
    source = "as defined in section 1001 of title 20)."
    target = "as defined in  section 1001 of title 20 )."
    assert linked(source, "section 1001 of title 20", target) == [
        "section 1001 of title 20"
    ]


def test_positions_do_not_count_citation_tags():
    target = 'see <usccite src="/usc/title/20">section 1001</usccite> now'
    assert copy_links("see section 1001 now", [[4, 16, SECTION]], target) == [
        [4, 16, SECTION]
    ]


def test_does_not_match_part_of_a_number():
    source = "under section 1 of this title"
    for target in ["under section 10", "under section 1a", "under section 1-2"]:
        assert linked(source, "section 1", target) == []


def test_skips_a_reference_that_is_ambiguous():
    source = "section 5 applies"
    assert linked(source, "section 5", "section 5 and section 5 apply") == []


def test_keeps_the_order_of_repeated_references():
    source = "section 5, or section 5"
    links = [[0, 9, "/a"], [14, 23, "/b"]]
    assert copy_links(source, links, "section 5 , or section 5 .") == [
        [0, 9, "/a"],
        [15, 24, "/b"],
    ]
