import os
from datetime import UTC, datetime

import polars as pl

from ..config import OUT, RAW, universe
from ..processing.prices import prices
from .cache import download, fetch, read_cache


def latest_close(now):
    import exchange_calendars as xc

    schedule = xc.get_calendar("XNYS").schedule
    return schedule.index[schedule["close"] <= now][-1].date()


def request(client, url, params):
    token = os.getenv("TIINGO_API_TOKEN")
    if not token:
        raise ValueError(
            "Set TIINGO_API_TOKEN in the environment or .env for Tiingo downloads"
        )
    return download(
        client, url, headers={"Authorization": f"Token {token}"}, params=params
    )


def fetch_all(client, refresh):
    cfg = universe()
    params = {
        "startDate": cfg["start_date"],
        "endDate": str(latest_close(datetime.now(UTC))),
        "resampleFreq": "daily",
    }
    frames = []
    for ticker in [cfg["benchmark"], *cfg["tickers"]]:
        path = RAW / "tiingo" / f"{ticker}-{params['startDate']}.json"
        url = f"https://api.tiingo.com/tiingo/daily/{ticker}/prices"
        fetch(
            path,
            url,
            lambda b, ticker=ticker: prices(b, ticker),
            refresh,
            lambda url=url: request(client, url, params),
            **params,
        )
        frames.append(prices(read_cache(path), ticker))
    OUT.mkdir(exist_ok=True, parents=True)
    pl.concat(frames).write_parquet(OUT / "etf_prices.parquet")
