"""Shared fixtures for the Rework gate suites: a passing set of gate facts and GitHub state.

``facts()`` returns inputs on which ``rework_policy.decide`` proceeds; each test
breaks one of them. ``github()`` builds the ``factory_github_fake`` state the
gate reads.
"""

from __future__ import annotations

import itertools

from factory_github_fake import FakeGitHub
from factory_handoff import REVIEW_WORKFLOW, REWORK_WORKFLOW, WORKFLOW_BOT_LOGIN, agent_branch

REPO = "fabiandistler/agents"
PR = 42
ISSUE = 12
HEAD = "a" * 40
OTHER_HEAD = "b" * 40
THIRD_HEAD = "c" * 40
# A branch an agent outside the implementer opens a pull request from (ADR-0026).
SLUG_BRANCH = "agent/rework-agent-branches"
PERSON = {"login": "fabiandistler", "type": "User"}
REVIEW_RUN = 900
OWN_RUN = 1000
BOT = WORKFLOW_BOT_LOGIN

PR_COMMENTS = f"/repos/{REPO}/issues/{PR}/comments"
ISSUE_PATH = f"/repos/{REPO}/issues/{ISSUE}"
REWORK_DISPATCH = f"/repos/{REPO}/actions/workflows/rework.yml/dispatches"
# Distinct ids, as GitHub gives them; the fake gives a posted comment the next free one.
_COMMENT_IDS = itertools.count(1)


def finding(message: str = "Missing test") -> dict:
    return {"path": "scripts/x.py", "line": 3, "severity": "warning", "message": message}


def review(**overrides: object) -> dict:
    payload = {
        "number": PR,
        "head_sha": HEAD,
        "status": "ok",
        "verdict": "concerns",
        "findings": [finding()],
    }
    payload.update(overrides)
    return payload


def context(**overrides: object) -> dict:
    payload = {"number": PR, "head_sha": HEAD, "fork": False}
    payload.update(overrides)
    return payload


def run(**overrides: object) -> dict:
    payload = {
        "id": REVIEW_RUN,
        "path": ".github/workflows/pr-review.yml",
        "conclusion": "success",
        "event": "pull_request_target",
        # A pull_request_target run carries the pull request's head commit.
        "head_sha": HEAD,
    }
    payload.update(overrides)
    return payload


def head(ref: str = agent_branch(ISSUE), sha: str = HEAD, repo: str = REPO) -> dict:
    return {"ref": ref, "sha": sha, "repo": {"full_name": repo}}


def pull(**overrides: object) -> dict:
    payload = {
        "number": PR,
        "state": "open",
        "draft": False,
        "body": f"Closes #{ISSUE}\n",
        "user": {"login": "claude[bot]", "type": "Bot"},
        "head": head(),
        "base": {"ref": "main", "repo": {"full_name": REPO}},
        "labels": [{"name": "review:concerns"}],
    }
    payload.update(overrides)
    return payload


def slug_pull(**overrides: object) -> dict:
    """A pull request a chat session opened as a person from ``agent/<name>``, with no issue."""
    payload = pull(head=head(ref=SLUG_BRANCH), body="No issue: a decision in chat.\n", user=PERSON)
    payload.update(overrides)
    return payload


def issue(**overrides: object) -> dict:
    payload = {"number": ISSUE, "state": "open", "labels": [{"name": "ready-for-agent"}]}
    payload.update(overrides)
    return payload


def comment(body: str, author: str = BOT) -> dict:
    return {"id": 1, "body": body, "author": author}


def marker(round_number: int, head: str) -> str:
    return f"<!-- rework-round:{round_number} head:{head} -->"


def facts(**overrides: object) -> dict:
    payload = {
        "repo": REPO,
        "run": run(),
        "review": review(),
        "context": context(),
        "pull": pull(),
        "issue": issue(),
        "comments": [],
    }
    payload.update(overrides)
    return payload


def gate_job(name: str = "gate", status: str = "in_progress", started: str = "") -> dict:
    return {"name": name, "status": status, "started_at": started or "2026-11-14T10:00:00Z"}


def github(
    pull_payload: dict | None = None,
    comments: list[dict] | None = None,
    review_runs: list[dict] | None = None,
    run_artifacts: dict[int, list[str]] | None = None,
) -> FakeGitHub:
    """GitHub as the gate reads it: the reviewed run, the pull request, issue and comments.

    ``review_runs`` are further successful runs of the review workflow on the
    live head; ``run_artifacts`` the artifact names each run uploaded. Only
    this Rework run works.
    """
    fake = FakeGitHub(repo=REPO, refs={"main": HEAD})
    fake.runs[REVIEW_WORKFLOW] = [run()]
    for listed in review_runs or []:
        fake.runs[REVIEW_WORKFLOW].append(
            {"head_sha": HEAD, "event": "pull_request_target", "status": "completed", **listed}
        )
    for run_id, names in (run_artifacts or {}).items():
        fake.artifacts[run_id] = [{"name": name, "expired": False} for name in names]
    fake.pulls[PR] = pull_payload or pull()
    fake.add_issue(PR)
    fake.comments[PR] = list(comments or [])
    set_issue(fake, issue())
    add_rework_run(fake, OWN_RUN, [gate_job()])
    return fake


def set_issue(fake: FakeGitHub, payload: dict) -> None:
    """Hold ``payload``, an issue as GitHub returns it, in ``fake``."""
    fake.add_issue(payload["number"], tuple(label["name"] for label in payload["labels"]))
    fake.issues[payload["number"]].update(
        {key: value for key, value in payload.items() if key != "labels"}
    )


def add_rework_run(fake: FakeGitHub, run_id: int, jobs: list[dict]) -> None:
    fake.runs.setdefault(REWORK_WORKFLOW, []).append({"id": run_id, "status": "in_progress"})
    fake.jobs[run_id] = jobs


def writes(fake: FakeGitHub) -> list[str]:
    """Every write ``fake`` received, as "METHOD path", in order."""
    return [request for request in fake.requests if not request.startswith("GET ")]


def bodies(fake: FakeGitHub) -> list[str]:
    """The bodies of the pull request's comments, oldest first."""
    return [entry["body"] for entry in fake.comments[PR]]


def rest_comment(body: str, login: str = BOT) -> dict:
    return {"id": next(_COMMENT_IDS), "body": body, "user": {"login": login}}
