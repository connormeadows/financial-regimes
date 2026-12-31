from datetime import date

import polars as pl

from _120th_congress.analysis.delegations import first_sessions, retrospective
from _120th_congress.processing.delegations import GROUP, entry_roster, state_features
from _120th_congress.sources.voteview import parse


def legislator(bioguide, *terms):
    return {"id": {"bioguide": bioguide}, "terms": terms}


def test_opening_roster_excludes_late_service_and_resolves_dated_party():
    house = {
        "type": "rep",
        "state": "VT",
        "district": 0,
        "start": "2007-01-04",
        "end": "2008-01-01",
        "party": "Republican",
        "party_affiliations": [
            {"start": "2007-01-04", "end": "2007-07-01", "party": "Democrat"},
            {"start": "2007-07-01", "end": "2008-01-01", "party": "Republican"},
        ],
    }
    senate = {"type": "sen", "state": "VT", "start": "2001-01-03", "end": "2013-01-03"}
    people = [
        legislator("house", house),
        legislator(
            "replacement", {**house, "start": "2008-01-01", "end": "2009-01-03"}
        ),
        legislator("dem", {**senate, "class": 1, "party": "Democrat"}),
        legislator(
            "ind", {**senate, "class": 3, "party": "Independent", "caucus": "Democrat"}
        ),
        legislator("delegate", {**house, "state": "DC"}),
    ]
    snapshots = {110: date(2007, 1, 4)}
    roster, unresolved, exclusions = entry_roster(people, snapshots)
    assert {row["bioguide_id"] for row in roster} == {"house", "dem", "ind"}
    assert not unresolved
    assert sum(exclusions.values()) == 1

    features = state_features(roster, unresolved, snapshots)
    assert not features.select(GROUP).is_duplicated().any()
    house_row, senate_row = features.rows(named=True)
    assert house_row["democratic_seats"] == 1
    assert house_row["returning_share"] == 0
    assert house_row["mean_age_years"] is None
    assert house_row["prior_democratic_share"] is None
    assert senate_row["voting_seats_observed"] == 2
    assert senate_row["democratic_share"] == 0.5
    assert senate_row["other_seats"] == 1
    assert senate_row["split_affiliation"]
    assert senate_row["returning_share"] == 1


def test_first_session_after_executive_session():
    table = pl.DataFrame(
        {
            "table_index": [1, 1],
            "row_index": [1, 2],
            "cell_1": [
                "2nd Congress (3/4/1791 to 3/3/1793)",
                "Executive session (3/4/1791) 1st session (10/24/1791–5/8/1792)",
            ],
        }
    )
    assert first_sessions(table) == {2: date(1791, 10, 24)}


def test_voteview_decimal_codes_and_missing_ideology():
    csv = (
        "congress,chamber,icpsr,state_icpsr,district_code,state_abbrev,party_code,"
        "bioguide_id,occupancy,last_means,born,nominate_dim1,nominate_dim2,"
        "nokken_poole_dim1,nokken_poole_dim2\n"
        "110,House,10,4,0.0,VT,100.0,X000001,,,1950,,0.2,,\n"
        "110,House,11,4,0.0,VT,200,Y000001,,,1940,0.5,0.3,,\n"
        "110,President,12,99,0,USA,200,,,,,0.7,,,\n"
    )
    members = parse(csv.encode())
    assert members["party_code"].to_list() == [100, 200, 200]
    assert members["nominate_dim1"].null_count() == 1
    result = retrospective(members).row(0, named=True)
    assert result["member_records"] == 2
    assert result["dim1_scored_records"] == 1
    assert result["dim1_median"] == 0.5
    assert result["dim1_republican_minus_democratic"] is None
