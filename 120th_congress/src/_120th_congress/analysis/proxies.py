"""Compare candidate ETFs with French portfolios over identical holding periods."""

import numpy as np
import polars as pl

from ..config import OUT, universe
from ..processing.regimes import TARGET
from .historical import combine

PAIRS = {"XLV": "Hlth", "XLP": "NoDur"}


def residual_correlation(frame, pair):
    factors = frame.select("Mkt-RF", "SMB", "HML").to_numpy()
    design = np.column_stack([np.ones(frame.height), factors])
    excess = frame.select(pair).to_numpy() - frame.select("RF").to_numpy()
    betas, _, rank, _ = np.linalg.lstsq(design, excess, rcond=None)
    if rank < design.shape[1] or frame.height <= rank + 1:
        return "insufficient observations"
    residuals = excess - design @ betas
    return f"{np.corrcoef(residuals.T)[0, 1]:.2f}"


def industry_summary(terms, daily):
    matched = terms.filter(pl.col("alignment") == TARGET)
    both = (pl.col("Hlth") > 0) & (pl.col("NoDur") > 0)
    lines = [
        "# Healthcare and consumer nondurables",
        "",
        "French portfolios compared with the broad US market. Each full term has equal weight.",
        "",
        "| Sample | Terms | Healthcare wins | Nondurables wins | Both win | Correlation of term outperformance |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, sample in [
        (TARGET, matched),
        ("Other alignments", terms.filter(pl.col("alignment") != TARGET)),
    ]:
        wins = sample.filter(both).height
        corr = sample.select(pl.corr("Hlth", "NoDur")).item()
        lines.append(
            f"| {name} | {sample.height} | {(sample['Hlth'] > 0).sum()} | "
            f"{(sample['NoDur'] > 0).sum()} | {wins} | {corr:.2f} |"
        )
    held = daily.filter(
        pl.any_horizontal(
            [
                pl.col("date").is_between(start, end, closed="right")
                for start, end in matched.select("entry", "exit").iter_rows()
            ]
        )
    )
    lines += [
        "",
        (
            "Daily residual correlation after fitting market, size and value factors "
            f"over matching terms: {residual_correlation(held, list(PAIRS.values()))}."
        ),
        "",
        "## Democratic Congress and Republican president",
        "",
        "Mean percentage points above the market per term within each consecutive episode.",
        "",
        "| Congresses | Healthcare | Nondurables |",
        "|---|---:|---:|",
    ]
    for group in matched.partition_by("episode", maintain_order=True):
        numbers = ", ".join(map(str, group["congress"]))
        lines.append(
            f"| {numbers} | {group['Hlth'].mean():+.2f} | {group['NoDur'].mean():+.2f} |"
        )
    lines += [
        "",
        (
            "These industries were selected after inspecting historical results. "
            "A few episodes cannot establish a repeatable political effect."
        ),
    ]
    return lines


def align_prices(prices, daily, benchmark):
    """Only compare returns when both endpoints match French trading dates."""
    tickers = [benchmark, *PAIRS]
    missing = set(tickers) - set(prices["ticker"])
    if missing:
        raise ValueError(
            f"Missing ETF prices for {sorted(missing)}. Check config/universe.toml and fetch tiingo."
        )
    wide = prices.filter(pl.col("ticker").is_in(tickers)).pivot(
        on="ticker", index="date", values="adjClose"
    )
    aligned = daily.sort("date").join(
        wide, on="date", how="left", maintain_order="left"
    )
    return aligned.with_columns(
        pl.col(tickers) / pl.col(tickers).shift(1) - 1
    ).drop_nulls([*tickers, *PAIRS.values(), "market", "Mkt-RF", "SMB", "HML", "RF"])


def etf_summary(prices, daily, terms):
    benchmark = universe()["benchmark"]
    aligned = align_prices(prices, daily, benchmark)
    lines = [
        "",
        "## Tiingo coverage",
        "",
        "| Symbol | First close | Last close | Rows |",
        "|---|---|---|---:|",
    ]
    for group in prices.sort("ticker", "date").partition_by(
        "ticker", maintain_order=True
    ):
        lines.append(
            f"| {group['ticker'][0]} | {group['date'][0]} | {group['date'][-1]} | {group.height} |"
        )
    if aligned.height < 2:
        return lines + ["", "Insufficient common history for comparison."]
    first, last = aligned["date"][0], aligned["date"][-1]
    expected = daily.filter(pl.col("date").is_between(first, last)).height
    lines += [
        "",
        "## Daily tracking",
        "",
        (
            f"{aligned.height} common returns from {first} through {last}. "
            f"Skipped {expected - aligned.height} internal dates with incomplete data."
        ),
        "",
        (
            f"Active returns subtract {benchmark} for ETFs and the broad US market for French portfolios. "
            "Tracking error is the annualized standard deviation of ETF minus industry returns."
        ),
        "",
        "| Pair | Return correlation | Active correlation | Tracking error |",
        "|---|---:|---:|---:|",
    ]
    for etf, industry in PAIRS.items():
        a, b = aligned[etf], aligned[industry]
        raw = np.corrcoef(a, b)[0, 1]
        active = np.corrcoef(a - aligned[benchmark], b - aligned["market"])[0, 1]
        error = (a - b).std() * np.sqrt(252)
        lines.append(f"| {etf} / {industry} | {raw:.2f} | {active:.2f} | {error:.1%} |")
    lines += [
        "",
        "Daily residual correlations after fitting market, size and value over the entire overlap",
        "",
        f"- XLV and XLP · {residual_correlation(aligned, list(PAIRS))}",
        f"- Hlth and NoDur · {residual_correlation(aligned, list(PAIRS.values()))}",
        "",
        "## Buy and hold",
        "",
        "Total returns between the same closes. Only complete terms with every common return qualify.",
        "",
        f"| Congress | Alignment | Entry | Exit | {benchmark} | US market | XLV | Hlth | XLP | NoDur |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    counts = {True: 0, False: 0}
    assets = [benchmark, "market", "XLV", "Hlth", "XLP", "NoDur"]
    for row in terms.iter_rows(named=True):
        held = aligned.filter(
            pl.col("date").is_between(row["entry"], row["exit"], closed="right")
        )
        if held.height != row["sessions"]:
            continue
        totals = np.prod(1 + held.select(assets).to_numpy(), axis=0) - 1
        counts[row["alignment"] == TARGET] += 1
        returns = " | ".join(f"{value:.2%}" for value in totals)
        lines.append(
            f"| {row['congress']} | {row['alignment']} | {row['entry']} | {row['exit']} | {returns} |"
        )
    lines += [
        "",
        f"Matching terms covered: {counts[True]}. Other terms covered: {counts[False]}.",
        (
            "XLV and XLP have different holdings from the French portfolios. "
            "High raw correlation can reflect shared market exposure."
        ),
    ]
    return lines


def report():
    periods = pl.read_parquet(OUT / "regime_returns.parquet")
    terms = (
        periods.filter(
            pl.col("complete"),
            ~pl.col("review"),
            pl.col("asset").is_in(list(PAIRS.values())),
        )
        .pivot(
            on="asset",
            index=["congress", "episode", "alignment", "entry", "exit", "sessions"],
            values="active_pp",
        )
        .sort("congress")
    )
    factors = pl.read_parquet(OUT / "market_factors.parquet")
    daily = combine(
        pl.read_parquet(OUT / "industry_returns.parquet"), factors
    ).with_columns(factors.select("Mkt-RF", "SMB", "HML", "RF").get_columns())
    lines = industry_summary(terms, daily)
    path = OUT / "etf_prices.parquet"
    if path.exists():
        lines.extend(etf_summary(pl.read_parquet(path), daily, terms))
    else:
        lines += [
            "",
            "ETF history unavailable here. Run `uv run 120th-congress fetch tiingo` and repeat this report.",
        ]
    content = "\n".join(lines) + "\n"
    (OUT / "proxies.md").write_text(content)
    print(content)
