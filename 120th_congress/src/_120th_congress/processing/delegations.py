from collections import defaultdict
from datetime import date

import polars as pl

from .regimes import window

GROUP = ["congress", "state", "chamber"]
# The original thirteen are handled separately. Dates for later admissions follow
# CRS R47747, Admission of States to the Union, table 2.
ADMISSIONS = dict.fromkeys(
    ["CT", "DE", "GA", "MA", "MD", "NC", "NH", "NJ", "NY", "PA", "RI", "SC", "VA"],
    date(1789, 3, 4),
)
ADMISSIONS.update(
    {
        state: date.fromisoformat(day)
        for state, day in (
            item.split(":")
            for item in [
                "VT:1791-03-04",
                "KY:1792-06-01",
                "TN:1796-06-01",
                "OH:1803-03-01",
                "LA:1812-04-30",
                "IN:1816-12-11",
                "MS:1817-12-10",
                "IL:1818-12-03",
                "AL:1819-12-14",
                "ME:1820-03-15",
                "MO:1821-08-10",
                "AR:1836-06-15",
                "MI:1837-01-26",
                "FL:1845-03-03",
                "TX:1845-12-29",
                "IA:1846-12-28",
                "WI:1848-05-29",
                "CA:1850-09-09",
                "MN:1858-05-11",
                "OR:1859-02-14",
                "KS:1861-01-29",
                "WV:1863-06-20",
                "NV:1864-10-31",
                "NE:1867-03-01",
                "CO:1876-08-01",
                "ND:1889-11-02",
                "SD:1889-11-02",
                "MT:1889-11-08",
                "WA:1889-11-11",
                "ID:1890-07-03",
                "WY:1890-07-10",
                "UT:1896-01-04",
                "OK:1907-11-16",
                "NM:1912-01-06",
                "AZ:1912-02-14",
                "AK:1959-01-03",
                "HI:1959-08-21",
            ]
        )
    }
)
ADMISSIONS.update(NC=date(1789, 11, 21), RI=date(1790, 5, 29))
PARTIES = {"Democrat": "democratic", "Republican": "republican"}


def boundaries(congress):
    return window(1787 + 2 * congress)


def affiliation(term, snapshot):
    periods = term.get("party_affiliations")
    if periods:
        active = [
            period
            for period in periods
            if period["start"] <= snapshot.isoformat() <= period["end"]
        ]
        if not active:
            return None, None
        # When a switch date appears in both periods, use the incoming label.
        term = max(active, key=lambda period: period["start"])
    return term.get("party"), term.get("caucus")


def service_before(intervals, snapshot):
    days = 0
    covered_to = date.min
    for start, end in sorted(intervals):
        start, end = max(start, covered_to), min(end, snapshot)
        if start < end:
            days += (end - start).days
            covered_to = end
    return days


def entry_roster(people, snapshots, *, review_numbered_house_seats=False):
    candidates = defaultdict(list)
    excluded = defaultdict(int)
    for person in people:
        terms = [
            (date.fromisoformat(term["start"]), date.fromisoformat(term["end"]), term)
            for term in person["terms"]
        ]
        voting_intervals = [
            (start, end)
            for start, end, term in terms
            if term.get("district") != -1
            and ADMISSIONS.get(term["state"], date.max) <= start
        ]
        birthday = person.get("bio", {}).get("birthday")
        born = int(birthday[:4]) if birthday else None
        for start, end, term in terms:
            state = term["state"]
            chamber = {"rep": "House", "sen": "Senate"}[term["type"]]
            seat = term.get("district") if chamber == "House" else term.get("class")
            for number, snapshot in snapshots.items():
                if not start <= snapshot < end:
                    continue
                if state not in ADMISSIONS or seat == -1 or ADMISSIONS[state] > start:
                    excluded[number, chamber, "nonvoting or pre-statehood"] += 1
                    continue
                party, caucus = affiliation(term, snapshot)
                term_start = boundaries(number)[0]
                previous_start = boundaries(number - 1)[0] if number > 1 else None
                prior_days = service_before(voting_intervals, term_start)
                row = {
                    "congress": number,
                    "state": state,
                    "chamber": chamber,
                    "bioguide_id": person["id"]["bioguide"],
                    "entry_date": snapshot,
                    "service_start": start,
                    "seat": seat,
                    "party": party,
                    "caucus": caucus,
                    "party_group": (
                        PARTIES.get(party, "other") if number >= 35 else "other"
                    )
                    if party
                    else "unknown",
                    "age_years": snapshot.year - born
                    if born is not None and born < snapshot.year
                    else None,
                    "prior_service_years": prior_days / 365.2425,
                    "returning": any(
                        a < term_start and b > previous_start and a < b
                        for a, b in voting_intervals
                    )
                    if previous_start
                    else None,
                }
                candidates[number, state, chamber].append(row)

    roster = []
    unresolved = []
    for (number, state, chamber), rows in candidates.items():
        # House districts could elect several members before the modern
        # single-member rule. Senate classes distinguish the two seats.
        keys = defaultdict(list)
        for row in rows:
            seat = row["seat"]
            key = (
                seat
                if seat is not None
                and (
                    chamber == "Senate"
                    or number >= 91
                    or (review_numbered_house_seats and number >= 69 and seat > 0)
                )
                else row["bioguide_id"]
            )
            keys[key].append(row)
        for records in keys.values():
            if len(records) == 1:
                roster.extend(records)
            else:
                unresolved.extend(records)
    return roster, unresolved, excluded


def state_features(roster, unresolved, snapshots):
    grouped = defaultdict(list)
    for member in roster:
        grouped[tuple(member[key] for key in GROUP)].append(member)
    conflicts = defaultdict(int)
    for member in unresolved:
        conflicts[tuple(member[key] for key in GROUP)] += 1
    data = []
    for number, state, chamber in sorted(grouped.keys() | conflicts.keys()):
        key = number, state, chamber
        rows = grouped[key]
        size = len(rows)
        counts = {
            p: sum(row["party_group"] == p for row in rows)
            for p in ("democratic", "republican", "other", "unknown")
        }
        known = size - counts["unknown"]
        labels = {row["party"] for row in rows if row["party"]}
        age = [row["age_years"] for row in rows if row["age_years"] is not None]
        returning = [row["returning"] for row in rows if row["returning"] is not None]
        data.append(
            {
                "congress": number,
                "state": state,
                "chamber": chamber,
                "entry_date": snapshots[number],
                "voting_seats_observed": size,
                "unresolved_candidate_rows": conflicts[key],
                **{f"{p}_seats": count for p, count in counts.items()},
                "party_known_seats": known,
                "democratic_share": counts["democratic"] / known
                if known and number >= 35
                else None,
                "republican_share": counts["republican"] / known
                if known and number >= 35
                else None,
                "split_affiliation": True
                if len(labels) > 1
                else (False if size and known == size and not conflicts[key] else None),
                "age_known_seats": len(age),
                "mean_age_years": sum(age) / len(age) if age else None,
                "returning_known_seats": len(returning),
                "returning_share": sum(returning) / len(returning)
                if returning
                else None,
                "mean_prior_service_years": (
                    sum(row["prior_service_years"] for row in rows) / size
                    if size
                    else None
                ),
            }
        )
    frame = pl.DataFrame(data, infer_schema_length=None)
    previous = frame.select(
        (pl.col("congress") + 1).alias("congress"),
        "state",
        "chamber",
        pl.col("democratic_share").alias("prior_democratic_share"),
        pl.col("voting_seats_observed").alias("prior_voting_seats_observed"),
    )
    return frame.join(previous, on=GROUP, how="left", validate="1:1").with_columns(
        democratic_share_change=pl.col("democratic_share")
        - pl.col("prior_democratic_share"),
        voting_seats_change=pl.col("voting_seats_observed")
        - pl.col("prior_voting_seats_observed"),
    )
