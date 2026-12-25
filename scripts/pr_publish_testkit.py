"""Shared builders and fakes for the publish tests (test_pr_*.py of the publisher).

Every publish test builds its context, assessment and review here, and the live
tests serve ``fetch_context`` from ``publish_github``; keep new fixtures in this one
place so the test modules stay small.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import factory_github_fake
import pr_actions
import pr_comment
from factory_handoff import WORKFLOW_BOT_LOGIN
from pr_context import SELF_MERGE_PATHS_PATH
from pr_context_testkit import make_context

SCRIPT = Path(__file__).resolve().parent / "pr_publish.py"
MARKER = pr_comment.COMMENT_MARKER
# The login GITHUB_TOKEN writes as; only its comments can be the sticky comment.
BOT_AUTHOR = WORKFLOW_BOT_LOGIN
MAINTAINER = pr_actions.MAINTAINER_LOGIN

# The kinds the writer resolves; a plan must name no other.
ACTION_KINDS = set(pr_actions.KINDS)


def make_assessment(**overrides: object) -> dict:
    assessment = {
        "schema_version": 1,
        "number": 42,
        "head_sha": "abc1234",
        "risk": "low",
        "reasons": ["docs: docs/guide.md"],
        "auto_merge_eligible": True,
        "counts": {"files": 1, "additions": 1, "deletions": 0, "changed_lines": 1},
    }
    assessment.update(overrides)
    return assessment


def make_review(**overrides: object) -> dict:
    review = {
        "schema_version": 1,
        "number": 42,
        "head_sha": "abc1234",
        "status": "ok",
        "risk": "low",
        "verdict": "pass",
        "summary": "The documentation change is accurate and complete.",
        "findings": [
            {
                "path": "docs/guide.md",
                "line": 12,
                "severity": "info",
                "message": "The heading could name the command it documents.",
                "suggestion": "Use the command name in the heading.",
            }
        ],
        "partial": False,
        "raw": None,
    }
    review.update(overrides)
    if review["status"] == "ok":
        # A finished review has a card; this one finds nothing wrong and nothing to read.
        review.setdefault("card", make_card(lane="Durch", faults=[], places=[]))
    return review


# What the card model answers: a reading card with one fault and one place.
CARD = """{
 "before_now": "Vorher blieb der Fehler liegen → Jetzt geht er an den Agenten.",
 "faults": [{"path": "docs/guide.md", "line": 12, "kind": "d", "text_only": false,
             "when": "leere Liste", "wrong": "das Review bricht ab"}],
 "places": [{"path": "docs/guide.md", "start": 10, "end": 10, "question": "Soll das so?"}],
 "live_only": "", "lane": "Lesen", "lane_reason": "Merge-Regel: ein Fehler hält den Merge auf."
}"""


def make_card(**overrides: object) -> dict:
    return {**json.loads(CARD), **overrides}


def omissions(**overrides: object) -> dict:
    """An omissions record of a review, complete unless overridden."""
    record = {
        "diff_cut": False,
        "diff_markup_removed": False,
        "diff_last_full_file": None,
        "diff_files_not_in_full": [],
        "base_content_missing": [],
    }
    record.update(overrides)
    return record


def actions_of(plan: dict, kind: str) -> list[dict]:
    return [action for action in plan["actions"] if action["kind"] == kind]


def label_action(plan: dict) -> dict:
    labels = actions_of(plan, "set_labels")
    assert len(labels) == 1
    return labels[0]


def comment_action(plan: dict) -> dict:
    comments = actions_of(plan, "upsert_comment")
    assert len(comments) == 1
    return comments[0]


REPO = "fabiandistler/agents"
NUMBER = 42
PR_PATH = f"/repos/{REPO}/pulls/{NUMBER}"
COMMENTS_PATH = f"/repos/{REPO}/issues/{NUMBER}/comments"
EVENTS_PATH = f"/repos/{REPO}/issues/{NUMBER}/events"


def pull_request(head_sha: str, labels: list[str]) -> dict:
    return {
        "title": "A change",
        "body": "",
        "state": "open",
        "user": {"login": "someone-else"},
        "head": {"sha": head_sha, "ref": "fix/x", "repo": {"full_name": REPO}},
        "base": {
            "sha": "base123",
            "ref": "main",
            "repo": {"full_name": REPO, "default_branch": "main"},
        },
        "node_id": "PR_kwDOtest42",
        "draft": False,
        "mergeable": True,
        "auto_merge": None,
        "labels": [{"name": label} for label in labels],
    }


# The `auto_merge` object of a pull request payload while auto-merge is on.
ACTIVE_AUTO_MERGE = {"merge_method": "merge", "enabled_by": {"login": WORKFLOW_BOT_LOGIN}}

# When each head of publish_github was pushed; a release after it covers the head.
HEAD_PUSHED_AT = "2026-01-01T10:00:00Z"


def publish_github(
    *head_shas: str,
    labels: tuple[str, ...] = (),
    changed_paths: tuple[str, ...] = ("docs/guide.md",),
) -> factory_github_fake.FakeGitHub:
    """Pull request NUMBER in the shared fake; each single read serves the next head SHA.

    Each head was pushed to the head branch at HEAD_PUSHED_AT.
    """
    fake = factory_github_fake.FakeGitHub(repo=REPO, login=BOT_AUTHOR)
    pull = pull_request(head_shas[0], list(labels))
    fake.pulls[NUMBER] = {**pull, "number": NUMBER}
    fake.pull_reads[NUMBER] = [{"head": {**pull["head"], "sha": sha}} for sha in head_shas]
    fake.add_issue(NUMBER, labels)
    fake.pull_files[NUMBER] = [
        {"filename": path, "status": "modified", "additions": 1, "deletions": 0, "patch": "@@"}
        for path in changed_paths
    ]
    # The base commit frees docs/, as in make_context.
    free_docs = {"path": SELF_MERGE_PATHS_PATH, "type": "blob", "text": "docs/*\n"}
    fake.trees[pull["base"]["sha"]] = [free_docs]
    fake.activity = [
        {"after": sha, "ref": "refs/heads/fix/x", "timestamp": HEAD_PUSHED_AT}
        for sha in dict.fromkeys(reversed(head_shas))
    ]
    return fake


# The labels of a pull request whose auto-merge the bot armed.
BOT_LABELS = ["risk:low", "review:pass", "auto-merge:bot"]
# The action that takes the bot's label off; plans place it after the disable.
REMOVE_BOT_LABEL = {"kind": "set_labels", "add": [], "remove": ["auto-merge:bot"]}


def bot_armed_pull_request(*head_shas: str) -> factory_github_fake.FakeGitHub:
    """publish_github's pull request, with the bot's armed auto-merge and BOT_LABELS."""
    fake = publish_github(*head_shas, labels=tuple(BOT_LABELS))
    fake.pulls[NUMBER]["auto_merge"] = ACTIVE_AUTO_MERGE
    return fake


def write_json(tmp_path: Path, name: str, payload: dict) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def run_cli(*args: str, **env: str) -> subprocess.CompletedProcess:
    clean_env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PR_AUTO_MERGE", "PR_SKIP_HEAD_PREFIXES", "GITHUB_TOKEN"}
    }
    clean_env.update(env)
    return subprocess.run(  # noqa: S603 -- test invokes its own script with argv, no shell.
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        env=clean_env,
        check=False,
    )


def offline_args(tmp_path: Path) -> list[str]:
    return [
        "--context",
        str(write_json(tmp_path, "context.json", make_context())),
        "--assessment",
        str(write_json(tmp_path, "assessment.json", make_assessment())),
        "--review",
        str(write_json(tmp_path, "review.json", make_review())),
    ]


def live_args(tmp_path: Path) -> list[str]:
    return [
        "--live",
        "--repo",
        REPO,
        "--pr",
        str(NUMBER),
        "--assessment",
        str(write_json(tmp_path, "assessment.json", make_assessment())),
        "--review",
        str(write_json(tmp_path, "review.json", make_review())),
    ]
