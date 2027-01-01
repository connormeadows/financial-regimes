# `120th_congress` Instructions

Scoped rules for the `120th_congress` package. Inherits root `AGENTS.md`.

## Working Directory & Tooling

- Run all `uv run` commands **from `120th_congress/`**. `src/_120th_congress/config.py` resolves `data/` and `config/` relative to the current working directory.
- Python target is `3.15` (`.python-version`, `uv.lock`).
- On managed/read-only home directories where uv cache fails, prefix commands with:
  `UV_CACHE_DIR=/tmp/uvcache UV_PYTHON_INSTALL_DIR=/tmp/uvpy`

```sh
cd 120th_congress
uv sync --locked
uv run 120th-congress fetch french
uv run 120th-congress build
uv run 120th-congress report historical
uv run 120th-congress report proxies
uv run 120th-congress report delegations
uv run pytest -q
uv run ruff check
```

## Caching & Optional Data

- `sources/cache.py` verifies SHA-256 checksums against `.meta.json` sidecars in `data/raw/`.
- Offline reuse is the default. Avoid `--refresh` unless intentionally replacing a snapshot; suggest archiving `data/raw/` first if an earlier vintage matters.
- `build` runs the French pipeline independently and also builds Voteview/delegations tables when cached in `data/raw/`.
- Tiingo (`fetch tiingo`) uses `TIINGO_API_TOKEN` from `.env` or environment variables. Do not print `.env` or token contents. If `data/processed/etf_prices.parquet` is already present, `report proxies` runs completely offline.

## Research & Data Integrity

- **Join key**: always match political and financial tables on `congress` number, never row position.
- **Units**: returns and risk measures are decimals (fractions), except columns ending in `_pp` (percentage points above benchmark).
- **Missingness**: keep absent states, unresolved seats, and unknown/null values distinct from `0`.
- **Look-ahead / leakage guard**:
  - Entry features must use only information dated on or before the effective entry snapshot.
  - Keep retrospective Voteview ideology scores (`delegation_ideology_retrospective.parquet`, `legislators.parquet`) separate from dated entry features (`delegation_entry_roster.parquet`, `state_delegations.parquet`, `political_features.parquet`).
  - Document denominators explicitly for shares and coverage counts.
- **Reference tables**: tracked files in `data/` (`house_party_government.parquet`, `house_party_divisions.parquet`, `senate_party_divisions.parquet`) preserve original headers, footnotes, and raw cells for reconciliation.

## Stale Handoff Note

- `CODEX_HANDOFF.md` predates commit `68e60c1` (`voteview`). Voteview ingestion, dated entry rosters, discrepancy audit, and `report delegations` are already implemented. Check current `src/_120th_congress/`, `README.md`, and `data/processed/` before relying on older milestone descriptions.
