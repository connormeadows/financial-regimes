---
name: data-integrity-audit
description: >-
  Use this skill when adding, modifying, or reviewing political, economic, or
  market features in 120th_congress to check for look-ahead leakage, join keys,
  null vs zero semantics, denominators, and reference-table reconciliation.
---

# Data Integrity Audit (`120th_congress`)

Run this checklist whenever changing feature engineering, `processing/`, `analysis/`, or `data/processed/` schemas.

## 1. Keys & Granularity

- Confirm every political/regime table joins on `congress` number — never row position.
- Confirm uniqueness of primary keys (e.g., `(congress, state, chamber)` for `state_delegations.parquet`, `(congress)` for `political_features.parquet`, trading `date` for return/factor series).
- Confirm state/member panels do not multiply financial holding-period observations.

## 2. Look-Ahead & Leakage Guard

- Verify each entry feature uses only information available on or before the effective entry snapshot date (`entry_date` / `seated`).
- Keep retrospective datasets (e.g., Voteview career/term-wide scores in `delegation_ideology_retrospective.parquet`, `legislators.parquet`) strictly separate from dated entry features.
- For entrants without prior voting records, preserve nulls rather than imputing current/future scores.
- Verify any transforms, feature selection, or tuning for forecasting are fit strictly inside expanding chronological training windows.

## 3. Units, Missingness, & Denominators

- Returns and risk measures must be decimal fractions; percentage-point spreads use the `_pp` suffix.
- Absent states, unresolved seats, and missing observations must stay null/absent — never silently coerced to `0`.
- Document the exact denominator for every share, mean, and coverage metric.
- Preserve non-major parties and distinguish formal affiliation from caucus.

## 4. Reference-Table Reconciliation

- Reconcile delegation totals and alignment labels against the three tracked source tables in `120th_congress/data/`:
  - `house_party_government.parquet`
  - `house_party_divisions.parquet`
  - `senate_party_divisions.parquet`
- Respect each table's snapshot convention (initial election results vs session/date snapshots) and retain discrepancy records (`delegation_reconciliation.parquet`, `delegation_discrepancy_audit.parquet`) instead of silently overwriting source differences.
- Check `config/delegation_service_corrections.csv` when investigating historical service-date mismatches.
