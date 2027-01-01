---
name: quant-verification
description: >-
  Use this skill after modifying code, configs, or pipeline logic in
  120th_congress to run tests, lint checks, and produce an accurate verification
  summary before handing off.
---

# Verification & Handoff (`120th_congress`)

## 1. Automated Checks

Run from `120th_congress/`:

```sh
uv run pytest -q
uv run ruff check
uv run ruff format --check
```

If `uv` reports a read-only cache error, export `UV_CACHE_DIR=/tmp/uvcache UV_PYTHON_INSTALL_DIR=/tmp/uvpy` first.

## 2. Diff & Artifact Hygiene

From the repo root:

```sh
git status -sb
git diff --stat
```

Confirm:
- No `.env`, `data/raw/`, or `data/processed/` files are staged or untracked.
- No unrelated edits or local research outputs were overwritten.

## 3. Conditional Report Spot-Check

If you modified `processing/` or `analysis/` logic and cached data is present, re-run the affected command (`uv run 120th-congress build` and relevant `report {historical,proxies,delegations}`) and check the updated Markdown/Parquet output counts, nulls, and key uniqueness.

## 4. Handoff Summary

Include:
1. Changed files (short list).
2. Exact commands run and actual results (pass/fail/warnings).
3. Any data-quality caveats, discrepancies, or unresolved limitations.
4. Anything that could not be verified (e.g., network-only fetches skipped).
