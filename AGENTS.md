# Repository Instructions (`regimes`)

Shared instructions for Antigravity and Codex. Tool-specific extensions live under `.agents/` (see `.agents/README.md`).

## Layout

- `120th_congress/` — active Python research package (historical US industry returns and congressional delegation regimes).
- `.agents/skills/` — shared on-demand runbooks discovered by both Antigravity and Codex.
- `.agents/hooks.json`, `.agents/hooks/` — Antigravity-only lifecycle hooks.

Future research projects may live alongside `120th_congress/` with their own scoped `AGENTS.md`.

## Secrets & Data Boundaries

- Never read, print, log, echo, or commit `.env`, `TIINGO_API_TOKEN`, or raw API credentials.
- Keep `data/raw/` and `data/processed/` local and gitignored. Do not commit provider payloads or generated outputs.
- Treat checksummed raw snapshots (`data/raw/` + `.meta.json` sidecars) as reproducible vintages. Do not run `--refresh` unless the user explicitly wants to replace a vintage.

## Workflow & Hygiene

- Preserve unrelated local edits and existing research artifacts.
- Prefer `uv` (`uv sync --locked`, `uv run ...`) for Python commands.
- Make minimal, scoped changes and run relevant verification (`pytest`, `ruff`) before claiming completion.
- Report exact commands run, observed results, data-quality caveats, and anything left unverified.
