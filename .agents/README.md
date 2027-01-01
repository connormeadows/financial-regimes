# `.agents/` Harness Map

This directory holds repository-level agentic infrastructure for `regimes`.

## Shared (Antigravity + Codex)

- `../AGENTS.md` — root repository rules (secrets, data boundaries, workflow).
- `../120th_congress/AGENTS.md` — scoped rules for the `120th_congress` package.
- `skills/` — progressive-disclosure `SKILL.md` runbooks:
  - `research-pipeline` — running, inspecting, and troubleshooting the `120th-congress` CLI.
  - `data-integrity-audit` — checking new/modified features for leakage, keys, denominators, and reconciliation.
  - `quant-verification` — running tests, lints, and output checks before handoff.

## Antigravity-Specific

- `hooks.json` — lifecycle hooks configuration (`PreToolUse` safety guard on `run_command`).
- `hooks/guard_commands.py` — stdlib-only script that denies direct `.env` / `TIINGO_API_TOKEN` dumps and asks before `fetch --refresh`.

Codex safely ignores `hooks.json` and `hooks/`.

## Extending This Setup

- Add a new shared workflow as `.agents/skills/<name>/SKILL.md` with YAML `name` and `description` frontmatter.
- If a new research package is added beside `120th_congress/`, give it a scoped `<package>/AGENTS.md`.
