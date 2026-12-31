import csv
from datetime import date, timedelta
from pathlib import Path

import polars as pl

from ..config import DATA, OUT
from ..processing.delegations import GROUP, entry_roster, state_features
from ..processing.returns import holding_periods
from ..sources import voteview
from .delegations import first_sessions, reconciliation
from .historical import combine

CONTROL = ["house_control", "senate_control", "president_party"]
SCENARIO = ("D", "D", "R")
CORRECTIONS = Path("config/delegation_service_corrections.csv")
HOUSE_OPENING_72 = "https://history.house.gov/Historical-Highlights/1901-1950/The-opening-of-the-72nd-Congress/"
HOUSE_ORGANIZATION_118 = (
    "https://history.house.gov/People/Office/Speakers-Multiple-Ballots/"
)
SENATE_DIVISION = "https://www.senate.gov/about/parties-leadership/party-division.htm"


def corrected_service(people, corrections):
    members = {}
    for person in people:
        key = person["id"]["bioguide"]
        members.setdefault(key, []).extend(person["terms"])
    for row in corrections:
        start = row["original_start"]
        field = row["field"]
        terms = [
            term
            for term in members.get(row["bioguide_id"], [])
            if term["start"] == start and term["type"] == "rep"
        ]
        if len(terms) != 1:
            # Source refreshes must not silently invalidate a manually checked record.
            raise ValueError(
                f"Review service correction for {row['bioguide_id']} at {start}"
            )
        terms[0][field] = int(row["value"]) if field == "district" else row["value"]
    return people


def entry_terms(regimes, sessions):
    updates = []
    for row in regimes.iter_rows(named=True):
        number = row["congress"]
        opening = sessions.get(number)
        ready = max(row["seated"], opening) if opening else None
        alignment = row["alignment"]
        review = row["review"]
        evidence = None
        if number == 72:
            alignment = "D-R-R"
            review = False
            evidence = HOUSE_OPENING_72
        elif number == 118:
            ready = max(ready, date(2023, 1, 7)) if ready else None
            evidence = HOUSE_ORGANIZATION_118
        elif number in (107, 117):
            evidence = SENATE_DIVISION
        # Move to the first market close strictly after the information date.
        # This avoids assuming that a same-day oath or organization preceded the close.
        updates.append(
            {
                "congress": number,
                "opening_date": opening,
                "information_date": ready,
                "seated": ready + timedelta(days=1) if ready else row["seated"],
                "alignment": alignment,
                "review": review,
                "control_evidence": evidence,
            }
        )
    terms = (
        regimes.drop("seated", "alignment", "review", "episode")
        .join(
            pl.DataFrame(updates, infer_schema_length=None),
            on="congress",
            validate="1:1",
        )
        .sort("congress")
    )
    return terms.with_columns(
        episode=pl.when(
            pl.col("alignment") != pl.col("alignment").shift(1).fill_null("")
        )
        .then(pl.col("congress"))
        .forward_fill(),
    )


def discrepancy_audit(before, after, corrections):
    counts = [
        "voting_seats_observed",
        "democratic_seats",
        "republican_seats",
        "unresolved_candidate_rows",
    ]
    keys = ["congress", "chamber"]
    original = before.select(
        *keys,
        *[pl.col(name).alias(f"original_{name}") for name in counts],
        pl.any_horizontal(
            pl.col("seat_difference", "democratic_difference", "republican_difference")
            != 0
        )
        .fill_null(False)
        .alias("original_reference_mismatch"),
    )
    result = after.join(original, on=keys, how="full", coalesce=True, validate="1:1")
    result = result.with_columns(
        reference_mismatch=pl.any_horizontal(
            pl.col("seat_difference", "democratic_difference", "republican_difference")
            != 0
        ).fill_null(False),
        **{
            f"audit_change_{name}": pl.col(name) - pl.col(f"original_{name}")
            for name in counts
        },
    )
    # These official counts describe a different event from the generic reference.
    explanations = pl.DataFrame(
        [
            {
                "congress": 72,
                "chamber": "House",
                "verified_seats": 433,
                "verified_democrats": 219,
                "verified_republicans": 213,
                "dated_evidence": HOUSE_OPENING_72,
                "dated_note": "December opening after special elections",
            },
            {
                "congress": 117,
                "chamber": "Senate",
                "verified_seats": 99,
                "verified_democrats": 46,
                "verified_republicans": 51,
                "dated_evidence": SENATE_DIVISION,
                "dated_note": "January 3 before Georgia winners and Padilla took office",
            },
            {
                "congress": 119,
                "chamber": "House",
                "verified_seats": 434,
                "verified_democrats": 215,
                "verified_republicans": 219,
                "dated_evidence": "https://www.govinfo.gov/content/pkg/CREC-2025-01-03-v171/pdf/CREC-2025-01-03-v171-house.pdf",
                "dated_note": "Florida district 1 was unfilled at opening",
            },
            {
                "congress": 119,
                "chamber": "Senate",
                "verified_seats": 99,
                "verified_democrats": 45,
                "verified_republicans": 52,
                "dated_evidence": SENATE_DIVISION,
                "dated_note": "Justice delayed oath until January 14",
            },
        ]
    )
    patches = (
        pl.DataFrame(corrections)
        .with_columns(
            pl.col("congress").cast(pl.Int64),
            chamber=pl.lit("House"),
        )
        .group_by(keys)
        .agg(pl.len().alias("dated_service_corrections"))
    )
    return (
        result.join(explanations, on=keys, how="left", validate="1:1")
        .join(
            patches,
            on=keys,
            how="left",
            validate="1:1",
        )
        .with_columns(
            residual_known=pl.col("verified_seats").is_not_null()
            | pl.col("reference_seats").is_not_null(),
            residual_seats=pl.col("voting_seats_observed")
            - pl.coalesce("verified_seats", "reference_seats"),
            residual_democrats=pl.col("democratic_seats")
            - pl.coalesce("verified_democrats", "reference_democrats"),
            residual_republicans=pl.col("republican_seats")
            - pl.coalesce("verified_republicans", "reference_republicans"),
        )
        .sort(keys)
    )


def build():
    read = lambda name: pl.read_parquet(OUT / f"{name}.parquet")
    senate = pl.read_parquet(DATA / "senate_party_divisions.parquet")
    sessions = first_sessions(senate)
    regimes = read("regimes")
    baseline = (
        read("regime_returns")
        .filter(pl.col("asset") == "market")
        .select(
            "congress",
            pl.col("entry").alias("baseline_entry"),
        )
    )
    with CORRECTIONS.open(newline="") as file:
        corrections = list(csv.DictReader(file))
    people = corrected_service(voteview.load_service(), corrections)
    opening = dict(
        read("political_features").select("congress", "entry_date").iter_rows()
    )
    roster, conflicts, _ = entry_roster(
        people, opening, review_numbered_house_seats=True
    )
    opening_features = state_features(roster, conflicts, opening)
    audit = discrepancy_audit(
        read("delegation_reconciliation"),
        reconciliation(opening_features, senate),
        corrections,
    )

    terms = entry_terms(regimes, sessions)
    returns = holding_periods(
        terms, combine(read("industry_returns"), read("market_factors"))
    )
    dates = terms.select(
        "congress", "opening_date", "information_date", "control_evidence"
    )
    panel = (
        returns.filter(pl.col("asset") == "market")
        .select(
            "congress",
            "alignment",
            "review",
            "complete",
            "entry",
            "exit",
            "episode",
        )
        .join(baseline, on="congress", how="left", validate="1:1")
        .join(
            dates,
            on="congress",
            validate="1:1",
        )
        .with_columns(
            originally_late=pl.col("opening_date") > pl.col("baseline_entry"),
            entry_shift_days=(
                pl.col("entry") - pl.col("baseline_entry")
            ).dt.total_days(),
            eligible=(
                pl.col("complete")
                & ~pl.col("review")
                & (pl.col("information_date") < pl.col("entry"))
                & pl.col("alignment").str.contains(r"^[DR]-[DR]-[DR]$")
            ).fill_null(False),
            row_kind=pl.lit("historical"),
        )
        .with_columns(
            *[
                pl.col("alignment").str.slice(index * 2, 1).alias(name)
                for index, name in enumerate(CONTROL)
            ],
        )
    )
    # Reconstruct delegation evidence at the political cutoff. Its uncertainty
    # is tracked separately from the official institutional control labels.
    cutoffs = dict(
        panel.filter(pl.col("information_date").is_not_null())
        .select("congress", "information_date")
        .iter_rows()
    )
    members, unresolved, _ = entry_roster(
        people, cutoffs, review_numbered_house_seats=True
    )
    state = state_features(members, unresolved, cutoffs).rename(
        {"entry_date": "information_date"}
    )
    coverage = state.group_by("congress", "chamber").agg(
        pl.col(
            "voting_seats_observed", "unresolved_candidate_rows", "unknown_seats"
        ).sum(),
        observed_states=(pl.col("voting_seats_observed") > 0).sum(),
    )
    for chamber in ("House", "Senate"):
        prefix = chamber.lower()
        summary = (
            coverage.filter(pl.col("chamber") == chamber)
            .drop("chamber")
            .rename(
                lambda name, prefix=prefix: (
                    name if name == "congress" else f"{prefix}_{name}"
                )
            )
        )
        panel = panel.join(summary, on="congress", how="left", validate="1:1")

    target = pl.DataFrame(
        {
            "congress": [120],
            "row_kind": ["scenario"],
            "alignment": ["-".join(SCENARIO)],
            "eligible": [False],
            **dict(zip(CONTROL, ([value] for value in SCENARIO), strict=True)),
        }
    )
    panel = pl.concat([panel, target], how="diagonal_relaxed")
    matches = pl.sum_horizontal(
        pl.col(name) == value for name, value in zip(CONTROL, SCENARIO, strict=True)
    )
    panel = panel.with_columns(
        shared_scenario_features=pl.when(pl.col("eligible")).then(pl.lit(len(CONTROL))),
        scenario_control_similarity=pl.when(pl.col("eligible")).then(
            matches / len(CONTROL)
        ),
    ).sort("congress")
    returns = returns.join(
        panel.select("congress", "eligible"), on="congress", validate="m:1"
    )
    for name, frame in {
        "entry_political_features": panel,
        "entry_state_delegations": state.sort(GROUP),
        "entry_regime_returns": returns,
        "delegation_discrepancy_audit": audit,
    }.items():
        frame.write_parquet(OUT / f"{name}.parquet")
    report(panel, audit, corrections)


def report(panel, audit, corrections):
    terms = panel.filter(pl.col("eligible"))
    late = panel.filter(pl.col("originally_late"))
    residual = audit.filter(
        pl.any_horizontal(
            pl.col("residual_seats", "residual_democrats", "residual_republicans") != 0
        )
        | (pl.col("unresolved_candidate_rows") > 0)
    )
    lines = [
        "# Delegation discrepancies and political entry audit",
        "",
        f"{terms.height} Congresses have complete financial outcomes and verified control timing. "
        f"{terms.filter(pl.col('scenario_control_similarity') == 1).height} match all three D-D-R assumptions.",
        f"{late.height} opening snapshots were later than their baseline close. "
        f"{late.filter(pl.col('eligible')).height} enter the eligible sample after retiming.",
        "",
        "## Retimed late snapshots",
        "",
        "| Congress | Baseline close | Opening proxy | Information through | New entry close | Eligible |",
        "|---|---|---|---|---|---|",
    ]
    for row in late.select(
        "congress",
        "baseline_entry",
        "opening_date",
        "information_date",
        "entry",
        "eligible",
    ).iter_rows():
        lines.append("| " + " | ".join(map(str, row)) + " |")
    lines += [
        "",
        "The 72nd enters after the House organized on December 7, 1931. "
        "The dated House count is 219 Democrats, 213 Republicans and one other. "
        f"[House Historian]({HOUSE_OPENING_72})",
        "",
        f"The 118th waits for the House to elect the Speaker on January 7, 2023. "
        f"[House Speaker elections]({HOUSE_ORGANIZATION_118})",
        "",
        "The 107th uses Republican Senate control after the vice presidential transition. "
        "The 117th uses Democratic Senate control after the January 20 oaths and vice presidential transition. "
        f"[Senate Party Division]({SENATE_DIVISION})",
        "",
        "## Delegation evidence",
        "",
        f"{len(corrections)} dated record corrections were applied. "
        f"{residual.height} Congress/chamber rows still have a reference difference or unresolved candidates.",
        "The audit preserves the original totals and deltas and records the revised counts. "
        "House election-result totals and occupied opening seats can differ. Ambiguous numbered seats "
        "in the financial era are flagged and withheld from reconstructed seat counts.",
        "",
        "| Congress | BioGuide | Field | Corrected value | Evidence |",
        "|---|---|---|---|---|",
    ]
    for patch in corrections:
        lines.append(
            f"| {patch['congress']} | {patch['bioguide_id']} | {patch['field']} | "
            f"{patch['value']} | [{patch['evidence']}]({patch['source']}) |"
        )
    lines += [
        "",
        "## 120th comparison",
        "",
        "D-D-R is the scenario. Each historical score is the fraction of the three institutional "
        "control labels shared with that scenario. The panel includes every eligible history, "
        "including the lower-scoring Congresses. State and seat counts are audit evidence. "
        "They require stronger point-in-time verification and a 120th roster before scoring. "
        "The 120th has no assigned roster, opening date or outcome.",
    ]
    (OUT / "political_entry_audit.md").write_text("\n".join(lines) + "\n")
    print(
        f"entry_political_features {panel.height} rows, {terms.height} eligible historical terms"
    )
