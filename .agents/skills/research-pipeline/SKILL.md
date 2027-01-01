---
name: research-pipeline
description: >-
  Use this skill when running, refreshing, rebuilding, or troubleshooting the
  120th_congress data pipeline (fetch french/tiingo/voteview, build, or report
  historical/proxies/delegations).
---

# Research Pipeline Runbook (`120th_congress`)

## 1. Environment Check

Run from `120th_congress/`:

```sh
cd 120th_congress
git status -sb
ls -la data/raw data/processed 2>/dev/null || true
```

On a managed machine where `uv` cannot write to the home cache, export:

```sh
export UV_CACHE_DIR=/tmp/uvcache UV_PYTHON_INSTALL_DIR=/tmp/uvpy
```

If dependencies are not synced yet:

```sh
uv sync --locked
```

## 2. Offline-First Build & Reports

Prefer reusing existing checksummed snapshots in `data/raw/` (no `--refresh`):

```sh
uv run 120th-congress build
uv run 120th-congress report historical
uv run 120th-congress report proxies
uv run 120th-congress report delegations
```

Notes:
- `build` runs the French pipeline independently. It also builds Voteview/delegation outputs when the Voteview CSV and dated service JSON snapshots are cached in `data/raw/`.
- `report proxies` reads local `data/processed/etf_prices.parquet` and makes no network requests.
- Key outputs live in `data/processed/`: start with `historical.md`, `proxies.md`, `delegations.md`, and `political_entry_audit.md`.

## 3. Fetching Data Safely

```sh
uv run 120th-congress fetch french
uv run 120th-congress fetch voteview
uv run 120th-congress fetch tiingo   # requires private .env with TIINGO_API_TOKEN
```

- `sources/cache.py` checks SHA-256 checksums against adjacent `.meta.json` sidecars.
- **Do not** pass `--refresh` unless the user explicitly asks to replace an existing vintage; warn them to back up `data/raw/` first if they need reproducibility against the old snapshot.
- Never read, print, or log `.env` or `TIINGO_API_TOKEN`.

## 4. Verification

Inspect `.meta.json` sidecars for `start`, `end`, `rows`, `retrieved`, and `sha256` when comparing vintages, and verify expected files exist in `data/processed/`.
