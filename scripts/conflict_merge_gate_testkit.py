"""Test doubles for the Conflict merge gate's tests: GitHub state on ``FakeGitHub`` and helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import cast

import conflict_merge_gate
from factory_github_fake import FakeGitHub
from pr_github_client import GitHubClient

REPO = "fabiandistler/agents"
PR = 42
REPO_PATH = f"/repos/{REPO}"
PULLS_PATH = f"/repos/{REPO}/pulls"
MAIN = "c" * 40
HEAD = "a" * 40
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
BOT = "github-actions[bot]"
CONFLICTED = {"mergeable": False, "mergeable_state": "dirty"}
UNKNOWN = {"mergeable": None, "mergeable_state": "unknown"}
CLEAN = {"mergeable": True, "mergeable_state": "clean"}


def pull(number: int = PR, **overrides: object) -> dict:
    payload = {
        "number": number,
        "state": "open",
        "draft": False,
        "title": "secret pull request title",
        "head": {"ref": f"agent/issue-{number}", "sha": "a" * 40, "repo": {"full_name": REPO}},
        "base": {"ref": "main", "repo": {"full_name": REPO}},
        "labels": [],
    }
    payload.update(overrides)
    return payload


def comment(body: str, *, author: str = BOT, age: timedelta = timedelta(hours=5)) -> dict:
    return {
        "id": 1,
        "body": body,
        "user": {"login": author},
        "author_association": "NONE" if author == BOT else "OWNER",
        "created_at": (NOW - age).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def comments_path(number: int) -> str:
    return f"{REPO_PATH}/issues/{number}/comments"


def gate_github(
    pulls: list[dict] | None = None,
    reads: dict[int, list[dict]] | None = None,
    *,
    default_branch: str = "main",
) -> FakeGitHub:
    """Serves the open pull requests, and each one's single reads in turn (the last repeats).

    One pull request by default, read as clean; main's tip is ``MAIN``, and
    ``HEAD`` was committed three hours before ``NOW``.
    """
    fake = FakeGitHub(
        repo=REPO,
        default_branch=default_branch,
        refs={default_branch: MAIN},
        git_commits={HEAD: committed_at(NOW - timedelta(hours=3))},
    )
    for listed in [pull()] if pulls is None else pulls:
        fake.pulls[listed["number"]] = listed
        labels = tuple(label["name"] for label in listed.get("labels", []))
        fake.add_issue(listed["number"], labels)
        fake.pull_reads[listed["number"]] = (reads or {}).get(listed["number"], [CLEAN])
    return fake


def committed_at(moment: datetime) -> dict:
    return {"committer": {"date": moment.strftime("%Y-%m-%dT%H:%M:%SZ")}}


def single_reads(fake: FakeGitHub, number: int) -> int:
    return fake.requests.count(f"GET {PULLS_PATH}/{number}")


@dataclass
class Clock:
    waits: list[float] = field(default_factory=list)
    logged: list[str] = field(default_factory=list)


def run_plan(
    fake: FakeGitHub,
    clock: Clock | None = None,
    *,
    main_sha: str | None = None,
    write: bool = False,
    only: int | None = None,
) -> dict:
    """The gate's plan at ``NOW``; with ``write``, then its try markers, as `decide --write`."""
    clock = clock or Clock()
    client = cast(GitHubClient, fake)
    report = conflict_merge_gate.plan(
        client,
        REPO,
        main_sha,
        clock=conflict_merge_gate.Clock(clock.waits.append, lambda: NOW),
        log=clock.logged.append,
        only=only,
    )
    if write:
        conflict_merge_gate.post_try_markers(client, report)
    return report


def decisions(report: dict) -> dict[int, tuple[str, str]]:
    return {
        entry["number"]: (entry["decision"], entry["reason"]) for entry in report["pull_requests"]
    }


def try_marker(main_sha: str = MAIN, head: str = HEAD) -> str:
    return f"<!-- conflict-merge main:{main_sha} head:{head} -->"


def head_of(branch: str, sha: str = HEAD) -> dict:
    return {"ref": branch, "sha": sha, "repo": {"full_name": REPO}}


def conflicted(*numbers: int, branch: str = "agent/issue-{n}") -> FakeGitHub:
    return gate_github(
        pulls=[pull(n, head=head_of(branch.format(n=n))) for n in numbers],
        reads={n: [CONFLICTED] for n in numbers},
    )


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def cli(monkeypatch, fake: FakeGitHub, arguments: list[str]) -> int:
    monkeypatch.setattr(conflict_merge_gate, "GitHubClient", lambda token: fake)
    monkeypatch.setattr(conflict_merge_gate.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(conflict_merge_gate, "datetime", FixedClock)
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    return conflict_merge_gate.main(arguments)
