"""Helpers shared by the tests of habit_on_stop.py: a hook run and the stub mapper's record."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from new_smells_testkit import run

SCRIPT = Path(__file__).resolve().parent / "habit_on_stop.py"


def stop_event(session_id: str = "session-1", stop_hook_active: bool = False) -> dict:
    return {
        "hook_event_name": "Stop",
        "session_id": session_id,
        "stop_hook_active": stop_hook_active,
    }


def run_hook(
    repo: Path, event: dict | None = None, path: str | None = None
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(repo)}
    if path is not None:
        env["PATH"] = path
    return run(
        [sys.executable, str(SCRIPT)],
        input=json.dumps(event or stop_event()),
        env=env,
    )


def mapper_smells(received: Path) -> dict[str, list[dict]]:
    findings = json.loads(received.read_text(encoding="utf-8"))
    assert {finding["language"] for finding in findings} == {"python"}
    return {finding["smell"]: finding["issues"] for finding in findings}
