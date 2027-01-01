#!/usr/bin/env python3
"""Antigravity PreToolUse guard for run_command in the regimes repository.

- Denies commands that directly dump .env or TIINGO_API_TOKEN.
- Prompts ("ask") before running `120th-congress fetch ... --refresh`, which
  overwrites checksummed raw snapshots in data/raw/.
- Allows all other commands.

Reads camelCase PreToolUse JSON on stdin and emits protojson on stdout.
Always exits 0 so valid decisions are honored cleanly.
"""

from __future__ import annotations

import json
import re
import sys

SECRET_DUMP_PATTERNS = (
    # Printing/reading .env files directly (ignore .env.example / .env.sample)
    re.compile(
        r"\b(?:cat|head|tail|less|more|sed|awk|grep|rg|bat|nl|type)\b"
        r"[^\n;|]*?(?:^|[\s/'\"])\.env(?![\w.])",
        re.IGNORECASE,
    ),
    # Direct expansion/printing of TIINGO_API_TOKEN
    re.compile(
        r"\b(?:echo|printf|printenv)\b[^\n;|]*\bTIINGO_API_TOKEN\b",
        re.IGNORECASE,
    ),
    re.compile(r"\$\{?TIINGO_API_TOKEN\}?", re.IGNORECASE),
)

REFRESH_PATTERN = re.compile(
    r"\b120th-congress\s+fetch\b[^\n;|]*--refresh\b",
    re.IGNORECASE,
)


def evaluate(command_line: str) -> dict[str, str]:
    for pattern in SECRET_DUMP_PATTERNS:
        if pattern.search(command_line):
            return {
                "decision": "deny",
                "reason": (
                    "Blocked by .agents/hooks/guard_commands.py: do not print "
                    "or read .env / TIINGO_API_TOKEN directly."
                ),
            }
    if REFRESH_PATTERN.search(command_line):
        return {
            "decision": "ask",
            "reason": (
                "120th-congress fetch --refresh replaces checksummed snapshots "
                "in data/raw/. Confirm before overwriting the current vintage."
            ),
        }
    return {"decision": "allow"}


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        sys.stdout.write(json.dumps({"decision": "allow"}) + "\n")
        return 0

    tool_call = payload.get("toolCall") or {}
    args = tool_call.get("args") or {}
    command_line = args.get("CommandLine") or ""

    if not isinstance(command_line, str):
        result = {"decision": "allow"}
    else:
        result = evaluate(command_line)

    sys.stdout.write(json.dumps(result) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
