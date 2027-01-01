from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

from .schema import DatasetSpec, RegimeSpec


class RetrospectiveAccessError(PermissionError):
    """Raised when querying a retrospective dataset without explicit opt-in."""


def _serialize_value(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _serialize_rows(df: pl.DataFrame) -> list[dict[str, Any]]:
    return [
        {k: _serialize_value(v) for k, v in row.items()}
        for row in df.iter_rows(named=True)
    ]


def read_vintages(raw_dir: Path) -> list[dict[str, Any]]:
    """Collect checksummed snapshot metadata from data/raw/**/*.meta.json."""
    if not raw_dir.exists():
        return []
    vintages: list[dict[str, Any]] = []
    for meta_path in sorted(raw_dir.rglob("*.meta.json")):
        try:
            meta = json.loads(meta_path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        vintages.append(
            {
                "file": str(meta_path.relative_to(raw_dir)),
                "retrieved": meta.get("retrieved"),
                "sha256": meta.get("sha256"),
                "rows": meta.get("rows"),
                "start": meta.get("start"),
                "end": meta.get("end"),
            }
        )
    return vintages


def _check_leakage(ds: DatasetSpec, allow_retrospective: bool) -> None:
    if ds.leakage_tier == "retrospective" and not allow_retrospective:
        raise RetrospectiveAccessError(
            f"Dataset '{ds.name}' is marked 'retrospective' (contains full-term or "
            "post-entry information). Pass allow_retrospective=True to query it explicitly."
        )


def _apply_filters(lf: pl.LazyFrame, filters: dict[str, Any] | None) -> pl.LazyFrame:
    if not filters:
        return lf
    schema = lf.collect_schema()
    for col, cond in filters.items():
        if col not in schema:
            raise ValueError(f"Filter column '{col}' not found. Available: {list(schema.names())}")
        expr = pl.col(col)
        if isinstance(cond, list):
            lf = lf.filter(expr.is_in(cond))
        elif isinstance(cond, dict):
            for op, val in cond.items():
                if op == "eq":
                    lf = lf.filter(expr == val)
                elif op == "ne":
                    lf = lf.filter(expr != val)
                elif op == "gt":
                    lf = lf.filter(expr > val)
                elif op == "gte":
                    lf = lf.filter(expr >= val)
                elif op == "lt":
                    lf = lf.filter(expr < val)
                elif op == "lte":
                    lf = lf.filter(expr <= val)
                elif op == "in":
                    lf = lf.filter(expr.is_in(val))
                elif op == "is_null":
                    lf = lf.filter(expr.is_null() if val else expr.is_not_null())
                else:
                    raise ValueError(f"Unsupported filter operator '{op}' on column '{col}'")
        elif cond is None:
            lf = lf.filter(expr.is_null())
        else:
            lf = lf.filter(expr == cond)
    return lf


def _scan_dataset(
    regime: RegimeSpec, dataset_name: str, *, allow_retrospective: bool = False
) -> tuple[DatasetSpec, pl.LazyFrame]:
    ds = regime.get_dataset(dataset_name)
    _check_leakage(ds, allow_retrospective)
    if not ds.exists:
        raise FileNotFoundError(
            f"Dataset '{ds.name}' has not been built yet ({ds.path}). "
            f"Run build_regime('{regime.id}') first."
        )
    return ds, pl.scan_parquet(ds.path)


def describe_dataset(regime: RegimeSpec, dataset_name: str) -> dict[str, Any]:
    """Return schema, null counts, row count, and integrity metadata for a dataset."""
    ds = regime.get_dataset(dataset_name)
    info: dict[str, Any] = {
        "regime": regime.id,
        "dataset": ds.name,
        "description": ds.description,
        "exists": ds.exists,
        "path": str(ds.path),
        "join_keys": list(ds.join_keys),
        "grain": ds.grain,
        "leakage_tier": ds.leakage_tier,
        "units": ds.units,
        "caveats": list(ds.caveats),
    }
    if not ds.exists:
        return info

    df = pl.read_parquet(ds.path)
    columns = []
    for name, dtype in df.schema.items():
        series = df[name]
        col_info: dict[str, Any] = {
            "name": name,
            "dtype": str(dtype),
            "null_count": series.null_count(),
        }
        if dtype.is_numeric() or dtype.is_temporal():
            non_null = series.drop_nulls()
            if len(non_null) > 0:
                col_info["min"] = _serialize_value(non_null.min())
                col_info["max"] = _serialize_value(non_null.max())
        columns.append(col_info)

    info["row_count"] = df.height
    info["columns"] = columns
    return info


def query_dataset(
    regime: RegimeSpec,
    dataset_name: str,
    *,
    filters: dict[str, Any] | None = None,
    columns: list[str] | None = None,
    sort_by: list[str] | None = None,
    descending: bool = False,
    limit: int = 50,
    allow_retrospective: bool = False,
) -> dict[str, Any]:
    """Filter, project, and return a bounded preview of a dataset."""
    ds, lf = _scan_dataset(regime, dataset_name, allow_retrospective=allow_retrospective)
    lf = _apply_filters(lf, filters)
    total_matched = lf.select(pl.len()).collect().item()

    if sort_by:
        lf = lf.sort(sort_by, descending=descending)
    if columns:
        lf = lf.select(columns)

    capped_limit = max(1, min(limit, 500))
    df = lf.limit(capped_limit).collect()
    return {
        "regime": regime.id,
        "dataset": ds.name,
        "leakage_tier": ds.leakage_tier,
        "units": ds.units,
        "total_matched_rows": total_matched,
        "returned_rows": df.height,
        "truncated": total_matched > df.height,
        "rows": _serialize_rows(df),
    }


def aggregate_dataset(
    regime: RegimeSpec,
    dataset_name: str,
    *,
    group_by: list[str],
    metrics: dict[str, list[str]],
    filters: dict[str, Any] | None = None,
    sort_by: list[str] | None = None,
    descending: bool = False,
    limit: int = 100,
    allow_retrospective: bool = False,
) -> dict[str, Any]:
    """Run server-side Polars aggregations (mean, median, std, min, max, sum, count, n_unique)."""
    ds, lf = _scan_dataset(regime, dataset_name, allow_retrospective=allow_retrospective)
    lf = _apply_filters(lf, filters)

    agg_exprs: list[pl.Expr] = [pl.len().alias("_row_count")]
    for col, ops in metrics.items():
        for op in ops:
            alias = f"{col}_{op}"
            if op == "mean":
                agg_exprs.append(pl.col(col).mean().alias(alias))
            elif op == "median":
                agg_exprs.append(pl.col(col).median().alias(alias))
            elif op == "std":
                agg_exprs.append(pl.col(col).std().alias(alias))
            elif op == "min":
                agg_exprs.append(pl.col(col).min().alias(alias))
            elif op == "max":
                agg_exprs.append(pl.col(col).max().alias(alias))
            elif op == "sum":
                agg_exprs.append(pl.col(col).sum().alias(alias))
            elif op == "count":
                agg_exprs.append(pl.col(col).count().alias(alias))
            elif op == "n_unique":
                agg_exprs.append(pl.col(col).n_unique().alias(alias))
            elif op == "positive_rate":
                agg_exprs.append((pl.col(col) > 0).mean().alias(alias))
            else:
                raise ValueError(f"Unsupported aggregation op '{op}' on column '{col}'")

    if group_by:
        out = lf.group_by(group_by).agg(agg_exprs)
    else:
        out = lf.select(agg_exprs)

    if sort_by:
        out = out.sort(sort_by, descending=descending)

    df = out.limit(max(1, min(limit, 500))).collect()
    return {
        "regime": regime.id,
        "dataset": ds.name,
        "leakage_tier": ds.leakage_tier,
        "units": ds.units,
        "group_by": group_by,
        "rows": _serialize_rows(df),
    }


def extract_matrix(
    regime: RegimeSpec,
    dataset_name: str,
    *,
    columns: list[str],
    filters: dict[str, Any] | None = None,
    allow_retrospective: bool = False,
) -> dict[str, Any]:
    """Extract a clean, null-free row-major float matrix for statistical gRPC calls."""
    ds, lf = _scan_dataset(regime, dataset_name, allow_retrospective=allow_retrospective)
    lf = _apply_filters(lf, filters)
    selected = lf.select(columns).collect()
    total_rows = selected.height
    clean = selected.drop_nulls()
    dropped_nulls = total_rows - clean.height
    if clean.height == 0:
        raise ValueError(
            f"No non-null rows available for columns {columns} in '{ds.name}' "
            f"(matched {total_rows}, dropped {dropped_nulls} with nulls)."
        )
    flat_values: list[float] = []
    for row in clean.iter_rows():
        flat_values.extend(float(x) for x in row)
    return {
        "regime": regime.id,
        "dataset": ds.name,
        "leakage_tier": ds.leakage_tier,
        "columns": columns,
        "rows": clean.height,
        "dimensions": len(columns),
        "dropped_null_rows": dropped_nulls,
        "values": flat_values,
    }
