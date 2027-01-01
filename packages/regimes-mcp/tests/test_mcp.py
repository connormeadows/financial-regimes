from __future__ import annotations

from typing import Any

from regimes_mcp.server import create_server


class FakeStatsClient:
    def health(self) -> dict[str, Any]:
        return {"http": {"ok": True}, "grpc": {"ok": True, "services": ["stats.v1.Distributions"]}}

    def list_methods(self) -> list[dict[str, Any]]:
        return [{"service": "stats.v1.Distributions", "method": "Profile"}]

    def profile_matrix(self, columns: list[str], rows: int, values: list[float]) -> dict[str, Any]:
        return {"columns": [{"name": c, "rows": rows} for c in columns], "n_values": len(values)}

    def fit_distribution(
        self, columns: list[str], rows: int, values: list[float], *, family: str = "AUTO"
    ) -> dict[str, Any]:
        return {"family": family, "rows": rows}

    def call_unary(
        self, service: str, method: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return {"service": service, "method": method, "echo": payload or {}}


def test_mcp_server_registers_tools_and_resources():
    server = create_server(stats_client=FakeStatsClient())  # type: ignore[arg-type]
    tool_names = set(server._tool_manager._tools.keys())
    assert {
        "list_regimes",
        "describe_dataset",
        "query_dataset",
        "aggregate_dataset",
        "build_regime",
        "stats_health",
        "stats_list_methods",
        "stats_profile_dataset",
        "stats_fit_dataset",
        "stats_call_rpc",
    }.issubset(tool_names)
