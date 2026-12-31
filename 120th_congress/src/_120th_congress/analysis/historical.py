import polars as pl

from ..config import OUT
from ..processing.regimes import TARGET, regimes
from ..processing.returns import correlations, holding_periods
from ..sources import french


def combine(industry, factors):
    if not industry["date"].equals(factors["date"]):
        raise ValueError("French calendars differ. Refresh both archives.")
    return industry.with_columns(factors["market"])


def build():
    industry = french.load("industries")
    factors = french.load("factors")
    terms = regimes()
    daily = combine(industry, factors)
    periods = holding_periods(terms, daily)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, df in [
        ("industry_returns", industry),
        ("market_factors", factors),
        ("regimes", terms),
        ("regime_returns", periods),
    ]:
        df.write_parquet(OUT / f"{name}.parquet")
        print(name, df.height)


def summarize(df):
    return (
        df.group_by("alignment", "asset")
        .agg(
            terms=pl.len(),
            episodes=pl.col("episode").n_unique(),
            mean_return=pl.col("total_return").mean(),
            mean_market=pl.col("market_return").mean(),
            mean_active_pp=pl.col("active_pp").mean(),
            median_active_pp=pl.col("active_pp").median(),
            win_rate=(pl.col("active_pp") > 0).mean(),
        )
        .sort(["alignment", "mean_active_pp"], descending=[False, True])
    )


def report():
    periods = pl.read_parquet(OUT / "regime_returns.parquet")
    daily = combine(
        pl.read_parquet(OUT / "industry_returns.parquet"),
        pl.read_parquet(OUT / "market_factors.parquet"),
    )
    valid = periods.filter(pl.col("complete") & ~pl.col("review"))
    target = valid.filter(pl.col("alignment") == TARGET)
    summary = summarize(valid)
    episodes = sorted(target["episode"].unique())
    if len(episodes) < 2:
        raise ValueError("Need two or more complete matching episodes")
    sensitivity = pl.concat(
        [
            summarize(target.filter(pl.col("episode") != e)).with_columns(
                omitted_episode=pl.lit(e)
            )
            for e in episodes
        ]
    )
    periods.write_csv(OUT / "terms.csv")
    summary.write_csv(OUT / "alignments.csv")
    sensitivity.write_csv(OUT / "sensitivity.csv")
    for name, sample in [("all", valid), ("target", target)]:
        intervals = sample.filter(pl.col("asset") == "market")
        mask = pl.any_horizontal(
            [
                pl.col("date").is_between(a, b, closed="right")
                for a, b in intervals.select("entry", "exit").iter_rows()
            ]
        )
        for label, matrix in correlations(daily.filter(mask)):
            matrix.write_csv(OUT / f"{name}_{label}_correlation.csv")
    ranges = sensitivity.group_by("asset").agg(
        low=pl.col("mean_active_pp").min(), high=pl.col("mean_active_pp").max()
    )
    other = (
        valid.filter(pl.col("alignment") != TARGET)
        .group_by("asset")
        .agg(other_pp=pl.col("active_pp").mean())
    )
    ranking = (
        summary.filter((pl.col("alignment") == TARGET) & (pl.col("asset") != "market"))
        .join(ranges, on="asset")
        .join(other, on="asset")
        .sort("mean_active_pp", descending=True)
    )
    excluded = (
        periods.filter(~pl.col("complete") | pl.col("review"))["congress"]
        .unique()
        .sort()
        .to_list()
    )
    lines = [
        "# Democratic House and Senate, Republican president",
        "",
        (
            f"{target['congress'].n_unique()} full terms across {len(episodes)} episodes. "
            f"Excluded partial or flagged Congresses: {excluded}."
        ),
        "",
        (
            "Equal-weighted terms. Active returns are percentage points above the US market. "
            "The range drops one continuous episode at a time. Historical associations do not establish predictive alpha."
        ),
        "",
        "| Industry | Mean return | Mean active (pp) | Other terms mean active (pp) | Median active (pp) | Beat market | Omit one episode (pp) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in ranking.iter_rows(named=True):
        lines.append(
            f"| {r['asset']} | {r['mean_return']:.1%} | {r['mean_active_pp']:+.2f} | "
            f"{r['other_pp']:+.2f} | {r['median_active_pp']:+.2f} | {r['win_rate']:.0%} | {r['low']:+.2f} to {r['high']:+.2f} |"
        )
    lines += [
        "",
        "## Matching terms",
        "",
        "| Congress | Entry close | Exit close | US market |",
        "|---|---|---|---:|",
    ]
    for r in target.filter(pl.col("asset") == "market").iter_rows(named=True):
        lines.append(
            f"| {r['congress']} | {r['entry']} | {r['exit']} | {r['total_return']:.2%} |"
        )
    lines += [
        "",
        "Sources: [Kenneth French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) and [House Historian](https://history.house.gov/Institution/Presidents-Coinciding/Party-Government/).",
    ]
    content = "\n".join(lines) + "\n"
    (OUT / "historical.md").write_text(content)
    print(content)
