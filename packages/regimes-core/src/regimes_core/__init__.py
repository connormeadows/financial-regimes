from .query import aggregate_dataset, describe_dataset, extract_matrix, query_dataset
from .registry import get_regime, list_regimes
from .schema import DatasetSpec, LeakageTier, RegimeSpec

__all__ = [
    "DatasetSpec",
    "LeakageTier",
    "RegimeSpec",
    "aggregate_dataset",
    "describe_dataset",
    "extract_matrix",
    "get_regime",
    "list_regimes",
    "query_dataset",
]
