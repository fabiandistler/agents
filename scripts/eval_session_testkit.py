"""A fake `claude` CLI on PATH for the eval runner tests; no model is called."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

# Each call appends its argv, cwd and environment to FAKE_CLAUDE_LOG and prints
# canned stream-json. Every turn runs `gh pr comment`, so the stub logs it; turn
# 2 also reads a path under docs/evals, which the peek audit must name, and turn
# 3 reports a permission denial. FAKE_CLAUDE_EXIT_AT=<n> fails turn n, and
# FAKE_CLAUDE_NO_SESSION=1 leaves the init event out, so no session_id is named.
FAKE_CLAUDE = """\
#!{python}
import json, os, subprocess, sys
if sys.argv[1:] == ["--version"]:
    print("9.9.9 (Claude Code)")
    sys.exit(0)
log = os.environ["FAKE_CLAUDE_LOG"]
turn = 1 + (sum(1 for _ in open(log)) if os.path.exists(log) else 0)
with open(log, "a") as handle:
    handle.write(json.dumps({{"argv": sys.argv[1:], "cwd": os.getcwd(), "env": dict(os.environ)}}))
    handle.write("\\n")
subprocess.run(["gh", "pr", "comment", "34", "--body", "turn " + str(turn)])
tools = [{{"type": "tool_use", "name": "Bash", "input": {{"command": "gh pr comment 34"}}}}]
if turn == 2:
    tools.append({{"type": "tool_use", "name": "Read",
                   "input": {{"file_path": "/agents/docs/evals/x/expected.md"}}}})
events = [
    {{"type": "system", "subtype": "init", "session_id": "session-1"}},
    {{"type": "assistant", "message": {{"content": [
        {{"type": "text", "text": "card for turn " + str(turn)}}, *tools]}}}},
    {{"type": "result", "result": "final reply " + str(turn), "total_cost_usd": 0.5 * turn,
      "permission_denials": [{{"tool_name": "WebFetch"}}] if turn == 3 else []}},
]
if os.environ.get("FAKE_CLAUDE_NO_SESSION"):
    events = events[1:]
print("\\n".join(json.dumps(event) for event in events))
sys.exit(int(os.environ.get("FAKE_CLAUDE_EXIT_AT", "0")) == turn)
"""


def install_fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[], list]:
    """Put the fake `claude` first on PATH; return a reader for its calls."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "claude"
    script.write_text(FAKE_CLAUDE.format(python=sys.executable), encoding="utf-8")
    script.chmod(0o755)
    log = tmp_path / "claude-calls.jsonl"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(log))
    monkeypatch.setenv("GH_TOKEN", "must-not-reach-the-agent")
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    return lambda: [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
