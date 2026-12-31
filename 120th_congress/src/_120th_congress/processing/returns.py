import numpy as np
import polars as pl

from ..sources.french import INDUSTRIES


def metrics(returns):
    wealth = np.vstack([np.ones(returns.shape[1]), np.cumprod(1 + returns, axis=0)])
    drawdown = wealth / np.maximum.accumulate(wealth, axis=0) - 1
    return (
        wealth[-1] - 1,
        returns.std(axis=0, ddof=1) * np.sqrt(252),
        drawdown.min(axis=0),
    )


def holding_periods(regimes, daily):
    dates = daily["date"]
    assets = [*INDUSTRIES, "market"]
    results = []
    for term in regimes.iter_rows(named=True):
        start, end = term["seated"], term["term_end"]
        window = daily.filter(pl.col("date").is_between(start, end, closed="left"))
        if window.height < 3:
            continue
        complete = dates.min() <= start and dates.max() >= end
        # The entry day's return belongs to the previous close.
        held = window.slice(1)
        values = held.select(assets).to_numpy()
        if not np.isfinite(values).all():
            raise ValueError(f"Missing returns in Congress {term['congress']}")
        total, vol, dd = metrics(values)
        for i, asset in enumerate(assets):
            results.append(
                {
                    "congress": term["congress"],
                    "alignment": term["alignment"],
                    "episode": term["episode"],
                    "review": term["review"],
                    "complete": complete,
                    "entry": window["date"][0],
                    "exit": window["date"][-1],
                    "sessions": held.height,
                    "asset": asset,
                    "total_return": total[i],
                    "market_return": total[-1],
                    "active_pp": 100 * (total[i] - total[-1]),
                    "annual_volatility": vol[i],
                    "max_drawdown": dd[i],
                }
            )
    if not results:
        raise ValueError("No overlapping holding periods")
    return pl.DataFrame(results)


def correlations(frame):
    x = frame.select(INDUSTRIES).to_numpy()
    market = frame["market"].to_numpy()
    design = np.column_stack([np.ones(len(x)), market])
    residual = x - design @ np.linalg.lstsq(design, x, rcond=None)[0]
    for label, data in (("raw", x), ("residual", residual)):
        matrix = np.corrcoef(data.T)
        yield (
            label,
            pl.DataFrame({"asset": INDUSTRIES, **dict(zip(INDUSTRIES, matrix))}),
        )
