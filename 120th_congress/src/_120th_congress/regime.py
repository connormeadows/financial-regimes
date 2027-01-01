from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

from regimes_core.schema import DatasetSpec, RegimeSpec

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PACKAGE_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"

METHODOLOGY = """\
Historical US industry returns (Kenneth French 12-industry daily value-weighted portfolios
and 3-factor returns) matched to US Congressional party-government alignments (House-Senate-President,
e.g. D-D-R for Democratic House & Senate with a Republican president).

Term windows use constitutional seating dates (March 4 through 1933, January 3 thereafter,
waiting until January 20 in presidential inauguration years from 1937). Entry is at the first
available close on or after seating; returns compound from the next observation through the
final close strictly before the next Congress.

Entry political features use dated congressional service records strictly on or before the
effective opening snapshot. Voteview ideology scores are retrospective (term-wide) and kept
strictly separate from entry-safe features.
"""


@contextmanager
def _in_package_root():
    prev = Path.cwd()
    os.chdir(PACKAGE_ROOT)
    try:
        yield
    finally:
        os.chdir(prev)


def build_all() -> None:
    """Rebuild canonical processed Parquet tables offline from checksummed raw snapshots."""
    with _in_package_root():
        from .analysis import delegations, historical

        historical.build()
        delegations.build_if_cached()


def get_regime_spec() -> RegimeSpec:
    p = PROCESSED_DIR
    return RegimeSpec(
        id="120th_congress",
        title="US Congressional Alignment Regimes (120th Congress)",
        description=(
            "Historical US 12-industry returns, Fama-French factors, ETF proxies, and "
            "dated congressional delegation features keyed by Congress number."
        ),
        root_dir=PACKAGE_ROOT,
        raw_dir=RAW_DIR,
        processed_dir=PROCESSED_DIR,
        methodology=METHODOLOGY,
        build_fn=build_all,
        default_target_alignment="D-D-R",
        caveats=(
            "All historical comparisons are descriptive; terms receive equal weight even when lengths differ.",
            "Consecutive terms in the same episode share political and macroeconomic conditions.",
            "The 72nd Congress House organized after special elections and is flagged for review.",
            "Always join political and financial tables on `congress` number, never row position.",
            "Keep absent states, unresolved seats, and unknown/null values distinct from 0.",
        ),
        datasets=(
            DatasetSpec(
                name="industry_returns",
                path=p / "industry_returns.parquet",
                description="Daily value-weighted Kenneth French 12-industry decimal returns.",
                join_keys=("date",),
                grain="trading_date",
                leakage_tier="market",
            ),
            DatasetSpec(
                name="market_factors",
                path=p / "market_factors.parquet",
                description="Daily Fama-French 3 factors (Mkt-RF, SMB, HML, RF) and recovered US market return.",
                join_keys=("date",),
                grain="trading_date",
                leakage_tier="market",
            ),
            DatasetSpec(
                name="etf_prices",
                path=p / "etf_prices.parquet",
                description="Optional Tiingo EOD ETF prices and adjusted close daily returns.",
                join_keys=("ticker", "date"),
                grain="ticker_x_trading_date",
                leakage_tier="market",
            ),
            DatasetSpec(
                name="regimes",
                path=p / "regimes.parquet",
                description="Congressional term boundaries, party alignment labels, episodes, and review flags.",
                join_keys=("congress",),
                grain="congress",
                leakage_tier="entry_safe",
            ),
            DatasetSpec(
                name="regime_returns",
                path=p / "regime_returns.parquet",
                description="Industry and market holding-period returns, volatility, and max drawdown by Congress.",
                join_keys=("congress", "asset"),
                grain="congress_x_asset",
                leakage_tier="market",
            ),
            DatasetSpec(
                name="entry_regime_returns",
                path=p / "entry_regime_returns.parquet",
                description="Holding-period returns aligned to dated entry political snapshots.",
                join_keys=("congress", "asset"),
                grain="congress_x_asset",
                leakage_tier="market",
            ),
            DatasetSpec(
                name="delegation_entry_roster",
                path=p / "delegation_entry_roster.parquet",
                description="Dated candidate service records at Congress opening snapshot.",
                join_keys=("congress", "bioguide_id"),
                grain="congress_x_member",
                leakage_tier="entry_safe",
            ),
            DatasetSpec(
                name="state_delegations",
                path=p / "state_delegations.parquet",
                description="State-by-chamber observed voting seats, party shares, split status, age, and prior service.",
                join_keys=("congress", "state", "chamber"),
                grain="congress_x_state_x_chamber",
                leakage_tier="entry_safe",
            ),
            DatasetSpec(
                name="entry_state_delegations",
                path=p / "entry_state_delegations.parquet",
                description="Entry-snapshot state delegation features filtered to verified entry coverage.",
                join_keys=("congress", "state", "chamber"),
                grain="congress_x_state_x_chamber",
                leakage_tier="entry_safe",
            ),
            DatasetSpec(
                name="political_features",
                path=p / "political_features.parquet",
                description="One row per Congress with House/Senate totals and equal-state delegation means.",
                join_keys=("congress",),
                grain="congress",
                leakage_tier="entry_safe",
            ),
            DatasetSpec(
                name="entry_political_features",
                path=p / "entry_political_features.parquet",
                description="Entry-safe Congress-level political features for joining with financial returns.",
                join_keys=("congress",),
                grain="congress",
                leakage_tier="entry_safe",
            ),
            DatasetSpec(
                name="legislators",
                path=p / "legislators.parquet",
                description="Original Voteview membership records including term-wide DW-NOMINATE ideology scores.",
                join_keys=("congress", "chamber", "icpsr"),
                grain="congress_x_chamber_x_icpsr",
                leakage_tier="retrospective",
                caveats=(
                    "Retrospective: DW-NOMINATE scores incorporate roll calls across the full term and later revisions.",
                ),
            ),
            DatasetSpec(
                name="delegation_ideology_retrospective",
                path=p / "delegation_ideology_retrospective.parquet",
                description="Term-wide Voteview ideology aggregates by Congress, state, and chamber.",
                join_keys=("congress", "state", "chamber"),
                grain="congress_x_state_x_chamber",
                leakage_tier="retrospective",
                caveats=(
                    "Retrospective: do not use as entry-time predictors.",
                ),
            ),
            DatasetSpec(
                name="delegation_reconciliation",
                path=p / "delegation_reconciliation.parquet",
                description="Reconciliation of observed delegation totals against House/Senate reference tables.",
                join_keys=("congress", "chamber"),
                grain="congress_x_chamber",
                leakage_tier="reference",
            ),
            DatasetSpec(
                name="delegation_discrepancy_audit",
                path=p / "delegation_discrepancy_audit.parquet",
                description="Audit table of seat/party discrepancies against official House/Senate divisions.",
                join_keys=("congress", "chamber"),
                grain="congress_x_chamber",
                leakage_tier="reference",
            ),
        ),
    )
