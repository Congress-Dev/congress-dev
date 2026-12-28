from congress_parser.bioguide.manager import congresses_of_terms


def term(start, end):
    return {"start": start, "end": end}


def test_house_terms():
    terms = [term("2023-01-03", "2025-01-03"), term("2025-01-03", "2027-01-03")]
    assert congresses_of_terms(terms, 119) == [118, 119]


def test_special_election():
    assert congresses_of_terms([term("2026-04-14", "2027-01-03")], 119) == [119]


def test_left_early():
    assert congresses_of_terms([term("2026-03-24", "2026-11-30")], 119) == [119]


def test_senate_term_stops_at_the_current_congress():
    assert congresses_of_terms([term("2025-01-03", "2031-01-03")], 119) == [119]
