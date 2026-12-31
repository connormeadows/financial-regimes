import json

import polars as pl

FIELDS = ["open", "close", "adjOpen", "adjClose", "divCash", "splitFactor", "volume"]


def prices(payload, ticker):
    rows = json.loads(payload)
    if not rows or not isinstance(rows, list):
        raise ValueError(f"{ticker}: no price history returned")
    if any(
        not isinstance(row, dict)
        or not all(row.get(k) is not None for k in ["date", *FIELDS])
        for row in rows
    ):
        raise ValueError(f"{ticker}: incomplete EOD history")
    df = (
        pl.DataFrame(
            rows, schema={"date": pl.String, **dict.fromkeys(FIELDS, pl.Float64)}
        )
        .with_columns(
            pl.col("date").str.slice(0, 10).str.to_date("%Y-%m-%d"),
            ticker=pl.lit(ticker),
        )
        .sort("date")
    )
    if (
        df["date"].n_unique() != df.height
        or df.filter(
            pl.any_horizontal(
                ~pl.col(FIELDS).is_finite(),
                pl.col("adjClose") <= 0,
                pl.col("splitFactor") <= 0,
            )
        ).height
    ):
        raise ValueError(f"{ticker}: invalid or duplicate prices")
    return df.with_columns(
        daily_return=pl.col("adjClose") / pl.col("adjClose").shift() - 1
    )
