from __future__ import annotations

from importlib.metadata import entry_points

from .schema import RegimeSpec

ENTRY_POINT_GROUP = "regimes.plugins"


def discover_regimes() -> dict[str, RegimeSpec]:
    """Discover all installed regime plugins via Python entry points."""
    regimes: dict[str, RegimeSpec] = {}
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        factory = ep.load()
        spec = factory()
        if not isinstance(spec, RegimeSpec):
            raise TypeError(
                f"Entry point '{ep.name}' did not return a RegimeSpec (got {type(spec).__name__})"
            )
        regimes[spec.id] = spec
    return dict(sorted(regimes.items()))


def list_regimes() -> list[RegimeSpec]:
    return list(discover_regimes().values())


def get_regime(regime_id: str) -> RegimeSpec:
    regimes = discover_regimes()
    if regime_id not in regimes:
        available = ", ".join(regimes) or "(none)"
        raise KeyError(f"Unknown regime '{regime_id}'. Available: {available}")
    return regimes[regime_id]
