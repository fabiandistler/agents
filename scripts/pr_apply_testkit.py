"""Shared builders for the writer tests (test_pr_apply*.py, test_pr_verdict_status.py).

``apply_github`` builds the pull request the writer acts on in
``factory_github_fake.FakeGitHub``; the tests assert its requests and the
state the writes leave. No test performs a network call.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pr_actions
from factory_github_fake import FakeGitHub

REPO = "fabiandistler/agents"
NUMBER = 42
LABELS_PATH = f"/repos/{REPO}/labels"
ISSUE_LABELS_PATH = f"/repos/{REPO}/issues/{NUMBER}/labels"
ISSUE_COMMENTS_PATH = f"/repos/{REPO}/issues/{NUMBER}/comments"
REVIEWERS_PATH = f"/repos/{REPO}/pulls/{NUMBER}/requested_reviewers"
ASSIGNEES_PATH = f"/repos/{REPO}/issues/{NUMBER}/assignees"
MAINTAINER = pr_actions.MAINTAINER_LOGIN
NODE_ID = "PR_kwDOtest42"

SCRIPT = Path(__file__).resolve().parent / "pr_apply.py"


def apply_github(labels: tuple[str, ...] = ()) -> FakeGitHub:
    """Open pull request ``NUMBER`` (node ``NODE_ID``) of ``REPO``, its issue with ``labels``."""
    fake = FakeGitHub(repo=REPO)
    fake.add_issue(NUMBER, labels)
    fake.pulls[NUMBER] = {"number": NUMBER, "state": "open", "node_id": NODE_ID}
    return fake


def make_plan(actions: list[dict] | None = None, **overrides: object) -> dict:
    plan = {
        "schema_version": 1,
        "repo": REPO,
        "number": NUMBER,
        "head_sha": "abc123",
        "status": "planned",
        "abort_reason": None,
        "actions": [] if actions is None else actions,
        "decision": {
            "risk": "low",
            "review_status": "ok",
            "verdict": "pass",
            "auto_merge": "off",
        },
    }
    plan.update(overrides)
    return plan


def only_result(results: list[dict]) -> dict:
    assert len(results) == 1
    return results[0]


def write_plan(tmp_path: Path, plan: dict, name: str = "plan.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(plan), encoding="utf-8")
    return path


def run_cli(*args: str, **env: str) -> subprocess.CompletedProcess:
    clean_env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"GITHUB_ACTIONS", "GITHUB_TOKEN"}
    }
    clean_env.update(env)
    return subprocess.run(  # noqa: S603 -- test invokes its own script with argv, no shell.
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        env=clean_env,
        check=False,
    )
