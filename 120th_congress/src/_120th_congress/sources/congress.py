import re

import polars as pl

from ..config import DATA


def rows():
    table = pl.read_parquet(DATA / "house_party_government.parquet")
    for row in table.filter(pl.col("row_kind") == "data").iter_rows(named=True):
        number = re.match(r"(\d+)(?:st|nd|rd|th)\s*\((\d{4})", row["cell_1"])
        if not number:
            raise ValueError(f"Unknown Congress: {row['cell_1']}")
        yield int(number[1]), int(number[2]), row
