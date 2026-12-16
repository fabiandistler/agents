"""Shared fakes and builders for the writer tests (test_pr_apply*.py).

``apply_github`` builds the pull request the writer acts on in
``factory_github_fake.FakeGitHub``; the tests assert its requests and the
state the writes leave. ``FakeClient``, the routed fake it replaces, records
the method, path and payload of every call until its last tests move (#1441).
No test performs a network call.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pr_actions
import pr_github_client
from factory_github_fake import FakeGitHub

REPO = "fabiandistler/agents"
NUMBER = 42
LABELS_PATH = f"/repos/{REPO}/labels"
ISSUE_LABELS_PATH = f"/repos/{REPO}/issues/{NUMBER}/labels"
ISSUE_COMMENTS_PATH = f"/repos/{REPO}/issues/{NUMBER}/comments"
REVIEWERS_PATH = f"/repos/{REPO}/pulls/{NUMBER}/requested_reviewers"
ASSIGNEES_PATH = f"/repos/{REPO}/issues/{NUMBER}/assignees"
MAINTAINER = pr_actions.MAINTAINER_LOGIN

SCRIPT = Path(__file__).resolve().parent / "pr_apply.py"


def apply_github(labels: tuple[str, ...] = ()) -> FakeGitHub:
    """Open pull request ``NUMBER`` of ``REPO``, its issue carrying ``labels``."""
    fake = FakeGitHub(repo=REPO)
    fake.add_issue(NUMBER, labels)
    fake.pulls[NUMBER] = {"number": NUMBER, "state": "open"}
    return fake


class FakeClient:
    """A routed fake for the write surface, recording every call."""

    def __init__(self, handler=None) -> None:
        self.calls: list[dict] = []
        self.handler = handler

    def _call(self, method: str, path: str, payload: dict | None) -> pr_github_client.Response:
        self.calls.append({"method": method, "path": path, "payload": payload})
        if self.handler is not None:
            outcome = self.handler(method, path, payload)
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome
        return pr_github_client.Response(status=200, body=b"{}")

    def post(self, path: str, payload: dict | None = None) -> pr_github_client.Response:
        return self._call("POST", path, payload)

    def patch(self, path: str, payload: dict | None = None) -> pr_github_client.Response:
        return self._call("PATCH", path, payload)

    def delete(self, path: str, payload: dict | None = None) -> pr_github_client.Response:
        return self._call("DELETE", path, payload)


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
