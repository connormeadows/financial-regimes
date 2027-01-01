from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest
from regimes_core.query import (
    RetrospectiveAccessError,
    aggregate_dataset,
    describe_dataset,
    extract_matrix,
    query_dataset,
)
from regimes_core.registry import discover_regimes, get_regime
from regimes_core.schema import DatasetSpec, RegimeSpec
from regimes_core.stats import StatsClient


def _make_test_regime(tmp_path: Path) -> RegimeSpec:
    processed = tmp_path / "processed"
    processed.mkdir()
    entry_path = processed / "entry.parquet"
    retro_path = processed / "retro.parquet"

    pl.DataFrame(
        {
            "congress": [100, 101, 102, 103],
            "alignment": ["D-D-R", "D-D-R", "R-R-R", "D-D-R"],
            "active_pp": [2.5, -1.0, 0.5, None],
        }
    ).write_parquet(entry_path)

    pl.DataFrame(
        {
            "congress": [100, 101],
            "dim1_median": [0.1, 0.2],
        }
    ).write_parquet(retro_path)

    return RegimeSpec(
        id="test_regime",
        title="Test Regime",
        description="Synthetic test regime",
        root_dir=tmp_path,
        raw_dir=tmp_path / "raw",
        processed_dir=processed,
        methodology="Synthetic",
        datasets=(
            DatasetSpec(
                name="entry",
                path=entry_path,
                description="Entry-safe table",
                join_keys=("congress",),
                grain="congress",
                leakage_tier="entry_safe",
            ),
            DatasetSpec(
                name="retro",
                path=retro_path,
                description="Retrospective table",
                join_keys=("congress",),
                grain="congress",
                leakage_tier="retrospective",
            ),
        ),
    )


def test_plugin_discovery_finds_120th_congress():
    regimes = discover_regimes()
    assert "120th_congress" in regimes
    spec = get_regime("120th_congress")
    assert spec.default_target_alignment == "D-D-R"
    assert spec.get_dataset("delegation_ideology_retrospective").leakage_tier == "retrospective"


def test_leakage_guard_blocks_retrospective_by_default(tmp_path: Path):
    reg = _make_test_regime(tmp_path)
    with pytest.raises(RetrospectiveAccessError):
        query_dataset(reg, "retro")
    res = query_dataset(reg, "retro", allow_retrospective=True)
    assert res["returned_rows"] == 2


def test_query_aggregate_and_extract_matrix(tmp_path: Path):
    reg = _make_test_regime(tmp_path)
    desc = describe_dataset(reg, "entry")
    assert desc["row_count"] == 4

    q = query_dataset(reg, "entry", filters={"alignment": "D-D-R"}, sort_by=["congress"])
    assert q["total_matched_rows"] == 3

    agg = aggregate_dataset(
        reg,
        "entry",
        group_by=["alignment"],
        metrics={"active_pp": ["mean", "count", "positive_rate"]},
        sort_by=["alignment"],
    )
    ddr = next(r for r in agg["rows"] if r["alignment"] == "D-D-R")
    assert ddr["active_pp_count"] == 2
    assert ddr["active_pp_mean"] == pytest.approx(0.75)

    mat = extract_matrix(reg, "entry", columns=["active_pp"], filters={"alignment": "D-D-R"})
    assert mat["rows"] == 2
    assert mat["dropped_null_rows"] == 1
    assert mat["values"] == [2.5, -1.0]


def test_build_inline_data_payload():
    payload = StatsClient.build_inline_data(["Hlth", "NoDur"], 2, [0.01, 0.02, -0.01, 0.03])
    dense = payload["inline"]["batch"]["dense"]
    assert dense["rows"] == 2
    assert dense["dimensions"] == 2
    assert len(dense["values"]) == 4
