from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

LeakageTier = Literal["entry_safe", "retrospective", "market", "reference"]


@dataclass(frozen=True)
class DatasetSpec:
    """Declarative metadata for a canonical Parquet dataset belonging to a regime."""

    name: str
    path: Path
    description: str
    join_keys: tuple[str, ...]
    grain: str
    leakage_tier: LeakageTier
    units: str = "decimals (fractions) unless suffixed _pp"
    caveats: tuple[str, ...] = ()

    @property
    def exists(self) -> bool:
        return self.path.exists()


@dataclass(frozen=True)
class RegimeSpec:
    """Declarative registration for a research regime plugin."""

    id: str
    title: str
    description: str
    root_dir: Path
    raw_dir: Path
    processed_dir: Path
    methodology: str
    datasets: tuple[DatasetSpec, ...]
    build_fn: Callable[[], None] | None = None
    default_target_alignment: str | None = None
    caveats: tuple[str, ...] = field(default_factory=tuple)

    def get_dataset(self, name: str) -> DatasetSpec:
        for ds in self.datasets:
            if ds.name == name:
                return ds
        available = ", ".join(ds.name for ds in self.datasets)
        raise KeyError(f"Unknown dataset '{name}' in regime '{self.id}'. Available: {available}")

    def dataset_map(self) -> dict[str, DatasetSpec]:
        return {ds.name: ds for ds in self.datasets}
