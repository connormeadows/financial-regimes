from __future__ import annotations

import argparse
import json
from typing import Any

from mcp.server.mcpserver import MCPServer
from regimes_core.query import (
    aggregate_dataset as core_aggregate_dataset,
)
from regimes_core.query import (
    describe_dataset as core_describe_dataset,
)
from regimes_core.query import (
    extract_matrix,
    read_vintages,
)
from regimes_core.query import (
    query_dataset as core_query_dataset,
)
from regimes_core.registry import get_regime
from regimes_core.registry import list_regimes as core_list_regimes
from regimes_core.stats import StatsClient


def create_server(
    *,
    stats_client: StatsClient | None = None,
) -> MCPServer:
    mcp = MCPServer(
        "regimes",
        instructions=(
            "Multi-regime quantitative research MCP server. "
            "Use data tools to inspect schemas, vintages, and leakage tiers before running "
            "statistical analyses via the local stats.v1 gRPC service."
        ),
    )
    client = stats_client or StatsClient()

    # ── Resources ─────────────────────────────────────────────────────────────

    @mcp.resource("regimes://catalog")
    def resource_catalog() -> str:
        """Catalog of all registered research regimes and their build/vintage status."""
        items = []
        for reg in core_list_regimes():
            built = sum(1 for ds in reg.datasets if ds.exists)
            items.append(
                {
                    "id": reg.id,
                    "title": reg.title,
                    "description": reg.description,
                    "datasets_built": built,
                    "datasets_total": len(reg.datasets),
                    "default_target_alignment": reg.default_target_alignment,
                    "vintages": read_vintages(reg.raw_dir),
                }
            )
        return json.dumps(items, indent=2)

    @mcp.resource("regimes://{regime_id}/datasets")
    def resource_datasets(regime_id: str) -> str:
        """Dataset metadata catalog for a specific regime."""
        reg = get_regime(regime_id)
        data = [
            {
                "name": ds.name,
                "exists": ds.exists,
                "grain": ds.grain,
                "join_keys": list(ds.join_keys),
                "leakage_tier": ds.leakage_tier,
                "units": ds.units,
                "description": ds.description,
                "caveats": list(ds.caveats),
            }
            for ds in reg.datasets
        ]
        return json.dumps(data, indent=2)

    @mcp.resource("regimes://{regime_id}/methodology")
    def resource_methodology(regime_id: str) -> str:
        """Study design, boundaries, and data-integrity caveats for a regime."""
        reg = get_regime(regime_id)
        lines = [f"# {reg.title} (`{reg.id}`)", "", reg.methodology]
        if reg.caveats:
            lines += ["", "## Key Caveats", *[f"- {c}" for c in reg.caveats]]
        return "\n".join(lines)

    # ── Data & Regime Tools ───────────────────────────────────────────────────

    @mcp.tool()
    def list_regimes() -> list[dict[str, Any]]:
        """List all registered research regimes, dataset build counts, and raw vintages."""
        out = []
        for reg in core_list_regimes():
            out.append(
                {
                    "id": reg.id,
                    "title": reg.title,
                    "description": reg.description,
                    "datasets_built": sum(1 for ds in reg.datasets if ds.exists),
                    "datasets_total": len(reg.datasets),
                    "dataset_names": [ds.name for ds in reg.datasets],
                    "default_target_alignment": reg.default_target_alignment,
                }
            )
        return out

    @mcp.tool()
    def describe_dataset(regime: str, dataset: str) -> dict[str, Any]:
        """Inspect schema, column dtypes, null counts, min/max ranges, join keys, and leakage tier."""
        reg = get_regime(regime)
        return core_describe_dataset(reg, dataset)

    @mcp.tool()
    def query_dataset(
        regime: str,
        dataset: str,
        filters: dict[str, Any] | None = None,
        columns: list[str] | None = None,
        sort_by: list[str] | None = None,
        descending: bool = False,
        limit: int = 50,
        allow_retrospective: bool = False,
    ) -> dict[str, Any]:
        """Query and filter rows from a regime dataset (bounded preview; guards retrospective data)."""
        reg = get_regime(regime)
        return core_query_dataset(
            reg,
            dataset,
            filters=filters,
            columns=columns,
            sort_by=sort_by,
            descending=descending,
            limit=limit,
            allow_retrospective=allow_retrospective,
        )

    @mcp.tool()
    def aggregate_dataset(
        regime: str,
        dataset: str,
        group_by: list[str],
        metrics: dict[str, list[str]],
        filters: dict[str, Any] | None = None,
        sort_by: list[str] | None = None,
        descending: bool = False,
        limit: int = 100,
        allow_retrospective: bool = False,
    ) -> dict[str, Any]:
        """Run server-side Polars aggregations (mean, median, std, min, max, sum, count, n_unique, positive_rate)."""
        reg = get_regime(regime)
        return core_aggregate_dataset(
            reg,
            dataset,
            group_by=group_by,
            metrics=metrics,
            filters=filters,
            sort_by=sort_by,
            descending=descending,
            limit=limit,
            allow_retrospective=allow_retrospective,
        )

    @mcp.tool()
    def build_regime(regime: str) -> dict[str, Any]:
        """Rebuild canonical processed Parquet tables offline from checksummed data/raw snapshots."""
        reg = get_regime(regime)
        if reg.build_fn is None:
            raise ValueError(f"Regime '{regime}' does not define a build_fn.")
        reg.build_fn()
        return {
            "regime": reg.id,
            "status": "built",
            "datasets_built": sum(1 for ds in reg.datasets if ds.exists),
            "datasets_total": len(reg.datasets),
        }

    # ── Stats-as-a-Service gRPC Tools ─────────────────────────────────────────

    @mcp.tool()
    def stats_health() -> dict[str, Any]:
        """Check connectivity and capabilities of the local stats-as-a-service (gRPC + HTTP health)."""
        return client.health()

    @mcp.tool()
    def stats_list_methods() -> list[dict[str, Any]]:
        """List all reflected gRPC services and RPC methods on the local stats-as-a-service."""
        return client.list_methods()

    @mcp.tool()
    def stats_profile_dataset(
        regime: str,
        dataset: str,
        columns: list[str],
        filters: dict[str, Any] | None = None,
        allow_retrospective: bool = False,
    ) -> dict[str, Any]:
        """Extract numeric columns via Polars and run stats.v1.Distributions/Profile over gRPC."""
        reg = get_regime(regime)
        mat = extract_matrix(
            reg,
            dataset,
            columns=columns,
            filters=filters,
            allow_retrospective=allow_retrospective,
        )
        profile = client.profile_matrix(mat["columns"], mat["rows"], mat["values"])
        return {
            "regime": reg.id,
            "dataset": dataset,
            "leakage_tier": mat["leakage_tier"],
            "columns": mat["columns"],
            "rows_used": mat["rows"],
            "rows_dropped_null": mat["dropped_null_rows"],
            "profile": profile,
        }

    @mcp.tool()
    def stats_fit_dataset(
        regime: str,
        dataset: str,
        columns: list[str],
        family: str = "AUTO",
        filters: dict[str, Any] | None = None,
        allow_retrospective: bool = False,
    ) -> dict[str, Any]:
        """Extract numeric columns via Polars and fit a distribution via stats.v1.Distributions/Fit over gRPC."""
        reg = get_regime(regime)
        mat = extract_matrix(
            reg,
            dataset,
            columns=columns,
            filters=filters,
            allow_retrospective=allow_retrospective,
        )
        model = client.fit_distribution(
            mat["columns"], mat["rows"], mat["values"], family=family
        )
        return {
            "regime": reg.id,
            "dataset": dataset,
            "leakage_tier": mat["leakage_tier"],
            "columns": mat["columns"],
            "rows_used": mat["rows"],
            "rows_dropped_null": mat["dropped_null_rows"],
            "model": model,
        }

    @mcp.tool()
    def stats_call_rpc(
        service: str,
        method: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Invoke any reflected unary RPC on the local stats-as-a-service (e.g., Models/Inspect, Workflows/Bootstrap)."""
        return client.call_unary(service, method, payload)

    # ── Prompts ───────────────────────────────────────────────────────────────

    @mcp.prompt()
    def investigate_regime(regime: str, question: str) -> str:
        """Structured research prompt for investigating a regime question with integrity guardrails."""
        return (
            f"Investigate the following question in regime '{regime}':\n"
            f"  {question}\n\n"
            "Follow these research guardrails:\n"
            "1. Read `regimes://{regime}/methodology` and `regimes://{regime}/datasets` first.\n"
            "2. Check sample sizes, distinct episodes, and exclusions before interpreting averages.\n"
            "3. Keep `entry_safe` features strictly separate from `retrospective` tables.\n"
            "4. Use `stats_profile_dataset` / `stats_fit_dataset` / `stats_call_rpc` for formal "
            "statistical inference rather than eyeballing summary tables.\n"
            "5. Report exact filters, dropped-null counts, and key caveats alongside insights."
        )

    @mcp.prompt()
    def audit_regime_data(regime: str) -> str:
        """Structured prompt for auditing data vintages, missingness, and reconciliation."""
        return (
            f"Perform a data integrity audit on regime '{regime}':\n"
            "1. Check `regimes://catalog` for raw snapshot vintages and build completeness.\n"
            "2. Inspect null counts and date/key ranges via `describe_dataset`.\n"
            "3. Verify reconciliation tables if present and report any unresolved discrepancies."
        )

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(prog="regimes-mcp")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        help="MCP transport mode (default: stdio)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host for streamable-http")
    parser.add_argument("--port", type=int, default=3001, help="Port for streamable-http")
    args = parser.parse_args()

    server = create_server()
    if args.transport == "streamable-http":
        server.run(transport="streamable-http", host=args.host, port=args.port)
    else:
        server.run(transport="stdio")
