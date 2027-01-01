import re
from pathlib import Path

import polars as pl

from ..config import DATA


def rows():
    path = DATA / "house_party_government.parquet"
    if not path.exists():
        path = Path(__file__).resolve().parents[3] / "data" / "house_party_government.parquet"
    table = pl.read_parquet(path)
    for row in table.filter(pl.col("row_kind") == "data").iter_rows(named=True):
        number = re.match(r"(\d+)(?:st|nd|rd|th)\s*\((\d{4})", row["cell_1"])
        if not number:
            raise ValueError(f"Unknown Congress: {row['cell_1']}")
        yield int(number[1]), int(number[2]), row
