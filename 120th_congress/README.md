# 120th Congress research

Run from the `120th_congress` directory with [uv](https://docs.astral.sh/uv/). The lockfile targets Python 3.15. On a managed machine with a read-only home cache, first run `export UV_CACHE_DIR=/tmp/uvcache UV_PYTHON_INSTALL_DIR=/tmp/uvpy`.

```sh
uv sync --locked
uv run 120th-congress fetch french
uv run 120th-congress build
uv run 120th-congress report historical
uv run pytest -q
```

Start with `data/processed/historical.md`. The public research path needs no keys. Both fetch commands reuse checksummed downloads in `data/raw`. Append `--refresh` to fetch again, replacing that snapshot. Each adjacent metadata file records the URL, query parameters, retrieval time, date range, row count and SHA-256. Archive the raw directory privately before refreshing if you need a specific vintage. Rerun build and report after refreshing French data.

## Study design

- [Kenneth French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) daily value-weighted 12 industry returns and daily three-factor file. Convert percent to decimal and add RF to Mkt-RF to recover the US market. Research portfolios rebalance internally and are imperfect proxies for tradable ETFs.
- [House Historian party government table](https://history.house.gov/Institution/Presidents-Coinciding/Party-Government/) via the [local source files](data/README.md). Use House, Senate and presidency in that order. D-D-R means Democratic control of both chambers and a Republican president. An episode is a consecutive run of the same entry alignment, identified by the first Congress number. The 120th is a scenario outside the historical sample.
- Use constitutional term starts as a proxy for seating, March 4 through 1933 and January 3 thereafter. Wait until January 20 in presidential inauguration years from 1937. Enter at the first available close on or after that date and compound from the next observation through the final close strictly before the next Congress. No intraday execution, transaction costs, taxes or periodic contributions.
- Keep the initial assignment through exit, including the 107th's later Senate change. Preserve source labels and succession flags for review. The 72nd House organized after special elections, so exclude it from comparisons. Require data extending to both boundaries for full terms. The government table is retrospective and does not reconstruct every vacancy, delayed swearing-in or announcement.
- All comparisons are descriptive. Terms receive equal weight even when lengths differ. Consecutive terms share political and macroeconomic conditions. Comparing 12 industries across few episodes creates selection risk. Leaving one episode out measures sensitivity, not out-of-sample forecasting performance.

## Output guide

Everything generated stays out of Git under `data/processed`.

| File | Contents |
| --- | --- |
| industry_returns.parquet, market_factors.parquet | Daily decimal returns and factors keyed by trading date |
| regimes.parquet | Term boundaries, source row, party labels and review flags |
| regime_returns.parquet, terms.csv | Industry and market holding returns including partial windows, sample volatility scaled by √252 and worst drawdown relative to the running peak including entry |
| alignments.csv | Means, medians, win frequency and sample counts by alignment and asset |
| sensitivity.csv | D-D-R comparisons excluding each episode in turn |
| {all,target}_{raw,residual}_correlation.csv | Daily Pearson correlations over eligible holding days. Residuals remove intercept and market exposure via separate full-sample OLS fits for each universe. These are descriptive, unsuitable as forward signals. |

Returns and risk measures are fractions except fields ending in `_pp`, which measure percentage points above the compounded market return. A market row compared to itself always has zero wins.

## Optional Tiingo pilot

Set `TIINGO_API_TOKEN` in the process environment or a private local `.env` based on `.env.example`. GitHub Actions secrets can be injected by a workflow but cannot be read back with the GitHub CLI. Keep provider data private and check your account limits before expanding the universe.

```sh
uv run 120th-congress fetch tiingo
```

The [EOD client](https://www.tiingo.com/documentation/end-of-day) requests one history per symbol in `config/universe.toml` through the last completed NYSE session. Provider availability can lag. Successful symbols are cached individually so a failed batch can resume. Check actual coverage in the metadata. The command writes `etf_prices.parquet` with raw and adjusted opens and closes, volume, distributions, split factors and adjusted close returns between successive available observations. First returns are null. The ETF pilot is separate from the long-run report.

## Comparing industry portfolios with ETFs

After `build`, run `uv run 120th-congress report proxies` to generate `data/processed/proxies.md`. If the Tiingo Parquet file is present, the report also shows symbol coverage and compares XLV with French healthcare (Hlth) and XLP with consumer nondurables (NoDur). These are approximate matches. The report reads local files and makes no API requests.

Focus on active correlation to see whether the ETF and industry beat their respective benchmarks on the same days. Tracking error measures how far their daily returns diverge, scaled by √252. The ETF comparison requires adjusted closes for both ends of each French trading interval and excludes terms with any missing intervals. Compare the total returns over the same terms to see how the daily differences compound.

For diversification, compare the two ETFs' residual correlation with the industries' over the same dates. Each fit regresses daily returns above the risk-free rate on an intercept, market excess return, size and value. The report also fits the industries across the full historical D-D-R sample. These in-sample estimates measure shared variation after factor adjustment. They cannot establish independent sources of alpha.

## Congressional delegations

From `120th_congress`:

```sh
uv run 120th-congress fetch voteview
uv run 120th-congress build
uv run 120th-congress report delegations
```

The public fetch caches the combined Voteview membership CSV and two dated
congressional service JSON files. It reuses SHA-256-verified snapshots offline.
`--refresh` replaces the snapshots. Keep their metadata sidecars to reproduce a
run. The CSV sidecar measures coverage in Congress numbers and the JSON sidecars
measure service start dates. `build` still runs its French pipeline when Voteview
is absent. A cached CSV by itself produces the member and retrospective ideology
files. The entry panel also requires both dated service snapshots.

| Output in `data/processed` | Contents |
| --- | --- |
| `legislators.parquet` | Original Voteview membership fields keyed by Congress, chamber and ICPSR ID, including presidents, original party codes and both ideology measures |
| `delegation_entry_roster.parquet` | Dated candidate service records, BioGuide IDs, party and source caucus labels, seat or Senate class, and included or unresolved status |
| `state_delegations.parquet` | Observed voting seats, affiliation counts and shares, split status, age and service coverage, and changes from the previous Congress, keyed by Congress, state and chamber |
| `political_features.parquet` | One row per Congress with House and Senate totals, equal-state means and contributing state or seat counts. Join financial data on Congress number |
| `delegation_ideology_retrospective.parquet` | Term-wide Voteview member-record counts and first-dimension DW-NOMINATE coverage, median, sample standard deviation and Republican minus Democratic mean, separated by state and chamber |
| `delegation_reconciliation.parquet` | Observed totals and differences against House election-result and Senate Congress-level party division rows, with original reference cells |
| `delegation_exclusions.json`, `delegations.md` | Counts of excluded candidate records and a coverage and reconciliation report |

The snapshot uses the Senate table's first legislative session date as a shared
opening-date proxy, with the House Historian supplying the 13th Congress date.
If neither date is available, it falls back to the constitutional term start and
marks the date as unverified. Service intervals include the start
date and exclude the end date. Statehood and delegate indicators screen voting
membership. The roster preserves historical multi-member House districts and
checks for conflicting candidates by Senate class or modern House district.
`voting_seats_observed` counts included records. Vacancies, missing source records
and unresolved seats require checking against the reference tables. States with
no observed candidates are absent. An unresolved group can have zero included
seats and a positive unresolved count.

Party shares use seats with a known affiliation as the denominator. Other
affiliations count in that denominator, including independents irrespective of
caucus. Modern D/R shares are available starting with the 35th Congress. Split
status uses distinct affiliation labels, with null when incomplete evidence
prevents classifying a group as uniform. Changes subtract the previous Congress's
value and require both observations. Age approximates years as snapshot year
minus birth year. Prior service merges overlapping voting-service intervals
through the constitutional term start. Returning members served at some time in
the preceding constitutional term, possibly in the other chamber. Returning
share and mean age use members with observed values. Shares are fractions, and
changes in shares are differences in fractions.

`entry_date` is the effective snapshot date and `service_retrieved` records
the latest retrieval time of the dated source files. The date comparison
`snapshot_by_financial_entry_close` is null for unverified opening dates or absent
financial observations. A true comparison checks the calendar only. The service
data is a retrospective reconstruction with revisions and potentially incomplete
affiliation histories. Review timing, membership and party discrepancies before
using features for prediction. Voteview scores can incorporate later roll calls
or retrospective revisions. The retrospective file counts member records for
states by postal label across the term and can include later replacements and
historical territorial delegates. Entry features use dated service only, so a
new entrant's Voteview score is never substituted for missing prior voting data.

Source attribution follows the provider documentation. The dated service
dataset is released under CC0. The Voteview member documentation supplies a
dataset citation. A separate reuse license for that CSV was not verified, so
the raw snapshot stays local.

- Voteview, Congressional Roll-Call Votes Database. [Member codebook and citation](https://voteview.com/articles/data_help_members). [Party codes](https://voteview.com/articles/data_help_parties).
- [United States Congress Legislators](https://github.com/unitedstates/congress-legislators) for dated service, party and birth data.
- [Senate Party Division](https://www.senate.gov/about/parties-leadership/party-division.htm) for session dates and comparison totals.
- [House Party Divisions](https://history.house.gov/Institution/Party-Divisions/Party-Divisions/) for House comparisons.
- Congressional Research Service, [Admission of States to the Union](https://www.everycrsreport.com/reports/R47747.html) for statehood dates.
- [House session dates for the 10th through 19th Congresses](https://history.house.gov/Institution/Session-Dates/10-19/) for the 13th Congress opening date.
