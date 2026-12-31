import json
import re
from datetime import date, datetime

import polars as pl

from ..config import DATA, OUT
from ..processing.delegations import (
    ADMISSIONS,
    GROUP,
    boundaries,
    entry_roster,
    state_features,
)
from ..sources import voteview

# The tracked House scrape concatenated superscript footnotes with these counts.
HOUSE_SEAT_FOOTNOTES = {
    (40, "2261"): 226,
    (86, "4363"): 436,
    (99, "4354"): 435,
    (116, "4355"): 435,
    (117, "4356"): 435,
}


def retrospective(members):
    eligible = members.filter(
        pl.col("chamber").is_in(["House", "Senate"])
        & pl.col("state_abbrev").is_in(list(ADMISSIONS))
    ).rename({"state_abbrev": "state"})
    score = pl.when(pl.col("nominate_dim1").is_finite()).then(pl.col("nominate_dim1"))
    return (
        eligible.group_by(GROUP)
        .agg(
            member_records=pl.len(),
            democratic_records=(pl.col("party_code") == 100).sum(),
            republican_records=(pl.col("party_code") == 200).sum(),
            dim1_scored_records=score.count(),
            dim1_median=score.median(),
            dim1_std_dev=score.std(),
            dim1_republican_minus_democratic=(
                score.filter(pl.col("party_code") == 200).mean()
                - score.filter(pl.col("party_code") == 100).mean()
            ),
        )
        .sort(GROUP)
    )


def first_sessions(senate):
    # The Senate party-division table omits the 13th's first legislative
    # session label. The House Historian's session table gives May 24, 1813.
    sessions = (
        {13: date(1813, 5, 24)}
        if senate["cell_1"].str.starts_with("13th Congress").any()
        else {}
    )
    number = None
    labels = senate.filter(pl.col("table_index") == 1).sort("row_index")["cell_1"]
    for label in labels:
        congress = re.match(r"^(\d+)(?:st|nd|rd|th) Congress", label)
        if congress:
            number = int(congress[1])
        elif number is not None and number not in sessions:
            session = re.search(
                r"\b1st (?:\([^)]+\) )?session\s*\((\d+/\d+/\d{4})",
                label,
                re.IGNORECASE,
            )
            if session:
                day = datetime.strptime(session[1], "%m/%d/%Y").date()
                start, _, end = boundaries(number)
                if start <= day < end:
                    sessions[number] = day
    return sessions


def reconciliation(features, senate):
    references = []
    for chamber in ("House", "Senate"):
        table = (
            senate
            if chamber == "Senate"
            else pl.read_parquet(DATA / "house_party_divisions.parquet")
        )
        modern_house_header = False
        for row in table.iter_rows(named=True):
            cells = json.loads(row["raw_cells"])
            if row["row_kind"] == "header" and chamber == "House":
                modern_house_header = cells[2:4] == ["Democrats", "Republicans"]
            match = re.match(r"^(\d+)(?:st|nd|rd|th)\b", cells[0])
            if row["row_kind"] != "data" or not match:
                continue
            number = int(match[1])
            if chamber == "House" and len(cells) >= 5 and cells[1].isdigit():
                total = HOUSE_SEAT_FOOTNOTES.get((number, cells[1]), int(cells[1]))
                dem, rep = (
                    int(s) if s.isdigit() and modern_house_header else None
                    for s in cells[2:4]
                )
            elif chamber == "Senate" and len(cells) == 6 and cells[-1].isdigit():
                total = int(cells[-1]) - int(cells[-2]) if cells[-2].isdigit() else None
                parties = {}
                for cell in cells[1:3]:
                    party = re.match(r"^(\d+) (Democrats?|Republicans?)\b", cell)
                    if party:
                        parties[party[2].rstrip("s")] = int(party[1])
                dem, rep = parties.get("Democrat"), parties.get("Republican")
            else:
                continue
            references.append(
                {
                    "congress": number,
                    "chamber": chamber,
                    "reference_seats": total,
                    "reference_democrats": dem,
                    "reference_republicans": rep,
                    "reference_raw_cells": row["raw_cells"],
                }
            )
    totals = features.group_by("congress", "chamber").agg(
        pl.col(
            "voting_seats_observed",
            "democratic_seats",
            "republican_seats",
            "unknown_seats",
            "unresolved_candidate_rows",
        ).sum()
    )
    return (
        totals.join(
            pl.DataFrame(references),
            on=["congress", "chamber"],
            how="left",
            validate="1:1",
        )
        .with_columns(
            seat_difference=pl.col("voting_seats_observed") - pl.col("reference_seats"),
            democratic_difference=pl.col("democratic_seats")
            - pl.col("reference_democrats"),
            republican_difference=pl.col("republican_seats")
            - pl.col("reference_republicans"),
        )
        .sort("congress", "chamber")
    )


def political_features(features, snapshots, sessions, vintage):
    panel = pl.DataFrame(
        {
            "congress": list(snapshots),
            "entry_date": list(snapshots.values()),
            "first_session_date_known": [number in sessions for number in snapshots],
            "service_retrieved": [vintage] * len(snapshots),
        }
    )
    for chamber in ("House", "Senate"):
        prefix = chamber.lower()
        summary = (
            features.filter(pl.col("chamber") == chamber)
            .group_by("congress")
            .agg(
                states_observed=(pl.col("voting_seats_observed") > 0).sum(),
                voting_seats_observed=pl.col("voting_seats_observed").sum(),
                party_known_seats=pl.col("party_known_seats").sum(),
                democratic_seats=pl.col("democratic_seats").sum(),
                republican_seats=pl.col("republican_seats").sum(),
                other_seats=pl.col("other_seats").sum(),
                unknown_seats=pl.col("unknown_seats").sum(),
                age_known_seats=pl.col("age_known_seats").sum(),
                mean_state_age_years=pl.col("mean_age_years").mean(),
                mean_state_prior_service_years=pl.col(
                    "mean_prior_service_years"
                ).mean(),
                mean_state_democratic_share_change=pl.col(
                    "democratic_share_change"
                ).mean(),
                democratic_share_change_known_states=pl.col(
                    "democratic_share_change"
                ).count(),
                unresolved_candidate_rows=pl.col("unresolved_candidate_rows").sum(),
                split_states=pl.when(pl.col("split_affiliation").count() > 0).then(
                    pl.col("split_affiliation").sum()
                ),
                split_status_known_states=pl.col("split_affiliation").count(),
                mean_state_democratic_share=pl.col("democratic_share").mean(),
                democratic_share_known_states=pl.col("democratic_share").count(),
                mean_state_returning_share=pl.col("returning_share").mean(),
                returning_share_known_states=pl.col("returning_share").count(),
            )
            .rename(
                lambda name, prefix=prefix: (
                    name if name == "congress" else f"{prefix}_{name}"
                )
            )
        )
        panel = panel.join(summary, on="congress", how="left", validate="1:1")
    markets = (
        pl.read_parquet(OUT / "regime_returns.parquet")
        .filter(pl.col("asset") == "market")
        .select("congress", pl.col("entry").alias("financial_entry_close"))
    )
    return panel.join(markets, on="congress", how="left", validate="1:1").with_columns(
        snapshot_by_financial_entry_close=pl.when(
            pl.col("first_session_date_known")
        ).then(pl.col("entry_date") <= pl.col("financial_entry_close"))
    )


def build_if_cached():
    if not voteview.MEMBERS.exists():
        return
    members = voteview.load_members()
    OUT.mkdir(parents=True, exist_ok=True)
    members.write_parquet(OUT / "legislators.parquet")
    retrospective(members).write_parquet(
        OUT / "delegation_ideology_retrospective.parquet"
    )
    if not all(path.exists() for path in voteview.SERVICE):
        print(
            "Dated service cache incomplete. Run fetch voteview to build entry snapshots."
        )
        return
    congresses = sorted(members["congress"].unique().to_list())
    senate = pl.read_parquet(DATA / "senate_party_divisions.parquet")
    sessions = first_sessions(senate)
    snapshots = {
        number: sessions.get(number, boundaries(number)[0]) for number in congresses
    }
    roster, unresolved, excluded = entry_roster(voteview.load_service(), snapshots)
    features = state_features(roster, unresolved, snapshots)
    vintage = max(
        json.loads(path.with_suffix(".meta.json").read_text())["retrieved"]
        for path in voteview.SERVICE
    )
    outputs = {
        "delegation_entry_roster": pl.DataFrame(
            roster + unresolved, infer_schema_length=None
        ).with_columns(
            entry_status=pl.Series(
                ["included"] * len(roster) + ["unresolved"] * len(unresolved)
            ),
        ),
        "state_delegations": features,
        "political_features": political_features(
            features, snapshots, sessions, vintage
        ),
        "delegation_reconciliation": reconciliation(features, senate),
    }
    for name, frame in outputs.items():
        frame.write_parquet(OUT / f"{name}.parquet")
        print(name, frame.height)
    (OUT / "delegation_exclusions.json").write_text(
        json.dumps(
            [
                {
                    "congress": number,
                    "chamber": chamber,
                    "reason": reason,
                    "count": count,
                }
                for (number, chamber, reason), count in sorted(excluded.items())
            ],
            indent=2,
        )
    )

    from . import political_entry

    political_entry.build()


def report():
    members = pl.read_parquet(OUT / "legislators.parquet")
    states = pl.read_parquet(OUT / "state_delegations.parquet")
    comparison = pl.read_parquet(OUT / "delegation_reconciliation.parquet")
    exclusions = json.loads((OUT / "delegation_exclusions.json").read_text())
    political = pl.read_parquet(OUT / "political_features.parquet")
    fallbacks = (~political["first_session_date_known"]).sum()
    late = (~political["snapshot_by_financial_entry_close"]).sum()
    latest = members["congress"].max()
    differences = ["seat_difference", "democratic_difference", "republican_difference"]
    mismatches = comparison.filter(pl.any_horizontal(pl.col(differences) != 0))
    lines = [
        "# Congressional delegation coverage",
        "",
        (
            f"Voteview covers Congresses {members['congress'].min()}–{latest} "
            f"with {members.height:,} records, including "
            f"{members.filter(pl.col('chamber') == 'President').height} presidential records."
        ),
        (
            f"The dated roster produced {states.height:,} state/chamber snapshots. "
            f"It excluded {sum(row['count'] for row in exclusions):,} nonvoting or pre-statehood "
            f"candidates and {states['unresolved_candidate_rows'].sum():,} conflicting candidate rows."
        ),
        f"Included seats with unknown affiliation across snapshots: {states['unknown_seats'].sum():,}.",
        (
            f"Voteview records with missing DW-NOMINATE dimension 1: "
            f"{members['nominate_dim1'].null_count():,} (all chambers and presidents)."
        ),
        "",
        (
            f"Entry uses the first legislative session date recorded by the Senate, with {fallbacks} "
            "constitutional-start fallbacks. "
            f"{late} dated snapshots fall after the corresponding financial entry close. "
            "House references reflect initial election results. Senate references use Congress-level rows. "
            "Review the raw reference labels and discrepancies before modeling."
        ),
        "",
        (
            f"{mismatches.height} Congress/chamber rows differ on a comparable seat or major-party count. "
            "Full totals, deltas and source rows are in delegation_reconciliation.parquet."
        ),
        "",
        "| Congress | Chamber | Observed voting seats | D | R | Reference seats | Seat delta | D delta | R delta |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    examples = comparison.filter(pl.col("congress").is_in([110, latest]))
    fields = [
        "congress",
        "chamber",
        "voting_seats_observed",
        "democratic_seats",
        "republican_seats",
        "reference_seats",
        *differences,
    ]
    for row in examples.select(fields).iter_rows():
        lines.append(
            "| "
            + " | ".join("—" if value is None else str(value) for value in row)
            + " |"
        )
    if latest == 119:
        lines += [
            "",
            (
                "The 119th House discrepancy is consistent with Florida's 1st district remaining "
                "unfilled at opening. Matt Gaetz informed the Clerk he would not serve. "
                "[Congressional Record](https://www.govinfo.gov/content/pkg/CREC-2025-01-03-v171/pdf/CREC-2025-01-03-v171-house.pdf)"
            ),
            (
                "West Virginia Senator Jim Justice took the oath on January 14, 2025. "
                "[U.S. Senate oath dates](https://www.senate.gov/senators/NewSenators.htm)"
            ),
        ]
    lines += [
        "",
        "| Congress | State | Chamber | Voting seats | D | R | Split affiliation |",
        "|---|---|---|---:|---:|---:|---|",
    ]
    for row in (
        states.filter(
            pl.col("congress").is_in([110, latest])
            & pl.col("state").is_in(["DE", "ME", "VT"])
        )
        .select(
            *GROUP,
            "voting_seats_observed",
            "democratic_seats",
            "republican_seats",
            "split_affiliation",
        )
        .iter_rows()
    ):
        lines.append(
            "| "
            + " | ".join("—" if value is None else str(value) for value in row)
            + " |"
        )
    content = "\n".join(lines) + "\n"
    (OUT / "delegations.md").write_text(content)
    print(content)
