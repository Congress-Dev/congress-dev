import pytest

from congress_parser.synonyms import GROUPS, normalize, parse_search


def phrases(text):
    return [x.phrases for x in parse_search(text).pieces]


@pytest.mark.parametrize("text", ["food stamps", "Food Stamp", "SNAP", "snap", "EBT"])
def test_each_name_finds_the_others(text):
    (piece,) = parse_search(text).pieces
    assert piece.phrases[0] == text.lower()
    assert "supplemental nutrition assistance" in piece.phrases


def test_kinds_do_not_find_the_whole():
    assert "machinegun" in phrases("guns")[0]
    assert phrases("machinegun") == [("machinegun",)]


def test_words_that_mean_something_else_are_only_for_searching():
    assert "Immigration and Customs Enforcement" in phrases("ICE")[0]
    assert "ICE" not in phrases("Immigration and Customs Enforcement")[0]


def test_the_longest_phrase_counts():
    # Not "tax" and "credit"
    (piece,) = parse_search("child tax credit").pieces
    assert piece.titles == ()
    food, *others = phrases("food stamps work requirements")
    assert "SNAP" in food and others == [("work",), ("requirements",)]


def test_quotes_are_literal():
    search = parse_search('"food stamps" guns')
    assert search.pieces[0].phrases == ("food stamps",)
    assert "firearm" in search.added and "SNAP" not in search.added


@pytest.mark.parametrize("text", ["", " ", '""', "?!", '"'])
def test_nothing_to_search_for(text):
    assert parse_search(text).pieces == ()


def test_normalize():
    words = "Taxes tax disabilities access gas farmer's"
    assert normalize(words) == ("tax", "tax", "disability", "access", "gas", "farmer")


def test_groups_can_be_found():
    for group in GROUPS:
        for name in group.words + group.typed:
            (piece, *_) = parse_search(name).pieces
            assert set(group.words) & {*piece.phrases, name}, name
            assert set(group.titles) <= set(piece.titles), name
