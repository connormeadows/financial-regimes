# Local Codex handoff · 120th Congress

## Start here

You are continuing an existing quantitative research project. The next proposed implementation is **Voteview ingestion and state delegation features**. Start there when the user asks to continue. The user has already downloaded financial history and run the baseline. Inspect local artifacts directly. No need to ask them to paste reports or credentials.

**The user's central question** is how much the political and economic circumstances of the 120th Congress resemble past environments for each industry. Use all eligible Congresses and grade their similarity. Democratic House, Democratic Senate, Republican executive (D-D-R) is one hypothesis and a useful baseline. Restricting training to those 11 terms would discard much of what the user wants to study.

The eventual goal is approximately two affordable clusters with distinct sources of return, a speculative buy and hold over 2027–29, approximately $1,000–$1,500 contributed over a year. Prefer free data. Research is exploratory. No allocation, contribution schedule, subscription, broker connection or trade has been authorized by this handoff. Verify the actual 120th composition and information dates before using it. Treat missing future information as scenario assumptions.

## Local startup

The user's clone is under ~/repos/quantfin/regimes. GitHub repo is connormeadows/financial-regimes, branch codex/historical-research. Code baseline is b024783 (ETF comparisons) on 0e294e1 (research pipeline). Check for newer work and preserve local edits. Run from the project directory because paths resolve relative to the working directory.

```bash
cd ~/repos/quantfin/regimes/120th_congress
git status -sb
git log -3 --oneline
ls data/processed
uv run 120th-congress --help
```

Read README.md, data/README.md, pyproject.toml and config/universe.toml. Python 3.15, uv lockfile, Polars, NumPy, HTTPX, exchange-calendars. Entry point in src/_120th_congress/cli.py. Existing workflow if regeneration is needed:

```bash
uv sync --locked
uv run 120th-congress fetch french
uv run 120th-congress build
uv run 120th-congress report historical
uv run 120th-congress report proxies
```

- The user's working .env contains TIINGO_API_TOKEN. Keep it private. Never print it. Git ignores .env, data/raw and data/processed. GitHub Actions secrets cannot be retrieved with gh. Keep provider data local.
- Tiingo was fetched successfully on the user's Pop!_OS machine. If etf_prices.parquet is missing, run `uv run 120th-congress fetch tiingo`. This writes the ETF file directly. It can rebuild from the ten cached JSON/metadata pairs. Missing symbols may trigger network calls. Avoid --refresh unless intentionally replacing a vintage.
- sources/cache.py validates SHA-256 and stores metadata beside payloads. A manual curl download lacks the sidecar. Check for this before adding Voteview. Preserve existing downloads. Capture the current checksums and date limits when comparing vintages.
- The three tracked political Parquet tables retain headers, footnotes and raw cells. processing/regimes.py currently derives assignments from house_party_government alone. Use house_party_divisions and senate_party_divisions as reconciliation sources, respecting their different snapshot dates.
- processing/returns.py builds holding periods. analysis/historical.py writes terms.csv, alignments.csv, sensitivity.csv, correlations and historical.md. analysis/proxies.py writes proxies.md. Match on Congress number, never row position. Returns are decimals except fields suffixed _pp.

## Research record

The user chose the free [French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) daily value-weighted 12 industries and three factors plus a small Tiingo pilot. The US benchmark is Mkt-RF + RF. ETF active returns use SPY. Compare compounded returns from the entry close through the exit close, excluding the entry day's return. Entry is the first trading close on or after seating, waiting for inauguration in presidential years. Exit is the last close before the next Congress. Preserve historical March starts and the January transition. Current dates approximate actual seating. Review delayed organization, vacancies and changes before treating the data as known at entry.

The reported French vintage covered 26,360 dates from 1926-07-01 through 2026-10-30. There were 48 complete eligible terms. The 69th and 119th were partial. The 72nd was flagged for delayed House organization. The 107th uses Republican Senate control at presidential entry and records the later change. Recompute counts when vintages change.

| French industry | Mean active pp D-D-R | Other terms | Wins D-D-R | Other wins |
|---|---:|---:|---:|---:|
| Healthcare (Hlth) | +16.09 | −1.13 | 8/11 | 19/37 |
| Consumer nondurables (NoDur) | +9.55 | −4.33 | 8/11 | 16/37 |

Both won 5/11 times. Correlation of term outperformance was 0.31 versus 0.50 elsewhere. Daily residual correlation in matching terms was 0.20 after fitting an intercept, market, size and value to excess returns. This describes diversification. It does not establish predictive alpha. The industries were selected after looking at the results. Keep the other industries in future comparisons.

| Consecutive Congresses | Hlth mean active pp | NoDur mean active pp |
|---|---:|---:|
| 84–86 | +41.40 | +11.21 |
| 91–94 | −1.15 | +0.28 |
| 100–102 | +13.24 | +17.48 |
| 110 | +17.73 | +17.87 |

The user's local ETF report had 7,006 common daily returns from 1998-12-23 through 2026-10-30 with zero internal gaps. Tiingo extended to 2026-12-30. XLV/Hlth raw and active correlations were 0.84 and 0.65 with 10.1% annualized tracking error. XLP/NoDur had 0.87 and 0.83 with 7.9% error. Full overlap three-factor residual correlations were 0.25 for XLV/XLP and 0.32 for Hlth/NoDur. Only one of 13 covered terms matched D-D-R. In the 110th, SPY lost 31.44%, XLV lost 16.17% and XLP lost 3.50%. Investigate defensive exposure and recession effects. ETF holdings differ from French portfolios.

## Next implementation · proposed acceptance criteria

1. Add `uv run 120th-congress fetch voteview` with existing cache and refresh conventions. [Official data portal](https://voteview.com/data) and [combined membership CSV](https://voteview.com/static/data/out/members/HSall_members.csv). Public download, no key. Cloud inspection found 51,067 records through Congress 119, including Presidents. Treat that as a snapshot. Verify the current codebook, attribution and licensing. Roll calls and individual votes can wait.
2. Extend build to process Voteview when cached and keep the French path usable independently. Retain original identifiers and source fields in legislators.parquet. Inspect congress, chamber, icpsr, bioguide_id, state_abbrev, district_code, party_code, occupancy, last_means, born, nominate_dim1/2 and nokken_poole_dim1/2. Preserve nonmajor parties and distinguish affiliation from caucus. Exclude presidential rows from chamber totals.
3. Establish a defensible entry roster before counting seats. A member row can represent partial service. Check replacements, party changes, at-large seats, multiple senators, nonvoting delegates, vacancies, statehood and contested elections. Avoid deduplicating senators by state or House seats by district alone. If the file cannot resolve timing, supplement with dated service records or flag unresolved rows and publish descriptive counts separately. Record discrepancies against the tracked political tables.
4. Write state_delegations.parquet keyed by Congress, state and chamber at the chosen entry snapshot. Include party counts, voting seats, shares with explicit denominators, split status, changes from prior term, returning-member share, prior service and approximate age with coverage. Keep absent states and unknown values distinct from zero. Start political_features.parquet with one row per Congress and documented state/chamber feature names, units, availability dates and coverage. Avoid multiplying financial observations by the number of states.
5. Guard against future information. Current-term votes, later replacements, retrospective career scores and even revised prior scores can leak. Keep descriptive ideology separate until an as-of construction is documented. For entrants without prior votes, record missingness. A historical vintage or vote-only-through-cutoff fit is preferable for prediction. Current-term median, dispersion and party distance are useful for retrospective profiling.
6. Add `uv run 120th-congress report delegations` with coverage, excluded records, party totals, mismatches, and examples for the 110th and latest available Congress. Document commands and outputs. Suggested checks include midterm replacement, split Senate, at-large House, independents, missing ideology, no future features, unique keys and offline cache reuse. Existing checks are `uv run pytest -q` and `uv run ruff check`. Report actual results and unresolved limitations.

## Follow-on research

- Link state political representation to lagged BEA output and BLS employment by industry. Define the industry crosswalk and compare equal-state, seat-weighted and industry-weighted summaries. Explore governors, legislatures, election margins, committee leadership, public opinion and political personalities later where dated evidence exists.
- Add economic controls available by entry, starting with trailing market returns, volatility, inflation, rates, yield curve, employment, industrial production and credit spreads. Track publication lags, revisions and sample coverage. Consider ALFRED vintages. Compare political-only, economic-only and combined forecasts on identical dates.
- Begin with an interpretable distance such as Gower with weights normalized within feature families. Display closest historical terms, weights, shared coverage, distance contributions and effective sample size. Validate on expanding chronological windows using only prior completed outcomes. Fit transforms, feature selection and tuning inside each training window. Compare against unconditional industry returns and simple party alignment. Check sensitivity to whole episodes, defensive beta, correlated features and multiple comparisons. Many columns still leave about 50 historical outcomes per industry.
- The user owns a Rust Monte Carlo crate with stdio MCP. Another Codex session was exploring gRPC. Discover actual local tools, schemas, crate documentation and service status. No executable path, RPC contract or working connection was confirmed here. Use MCP for exploration and gRPC for repeatable batches once available. Coordinate with that session before changing its work. Voteview can proceed independently.
- For simulations, preserve joint sector and benchmark paths, serial dependence and episode uncertainty. Record input vintages, seeds, model weights and costs. Compare terminal wealth, probability of beating SPY, probability of losing principal, drawdowns and tail outcomes under identical contribution dates. Distinguish the historical lump-sum experiment from gradual deposits. Simulation draws quantify uncertainty conditional on assumptions and add no independent historical episodes.

When handing back, give the user a brief interpretation, changed paths, exact local commands, data quality issues and the next research decision. Keep the workflow local so the user can inspect and edit it immediately.
