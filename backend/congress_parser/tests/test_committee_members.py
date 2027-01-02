from congress_parser.importers.committee_members import find_seats


def test_find_seats():
    membership = {
        "SSAF": [
            {"bioguide": "B001236", "rank": 1, "title": "Chairman", "party": "majority"},
            {"bioguide": "X000000", "rank": 2, "party": "majority"},
        ],
        # A subcommittee, which isn't among the committees
        "SSAF13": [{"bioguide": "B001236", "rank": 1}],
    }

    assert find_seats(membership, {"SSAF": 7}, {"B001236"}) == [
        {
            "bioguide_id": "B001236",
            "legislation_committee_id": 7,
            "rank": 1,
            "title": "Chairman",
            "side": "majority",
        }
    ]
