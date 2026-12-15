"""Test doubles for the Conflict merge gate's tests: a routed GitHub fake and helpers."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import cast

import conflict_merge_gate
import pr_github_client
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


def json_response(payload: object) -> pr_github_client.Response:
    return pr_github_client.Response(status=200, body=json.dumps(payload).encode("utf-8"))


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


@dataclass
class FakeGitHub:
    """Serves the open pull requests, and each one's single reads in turn (the last repeats).

    Also main's tip, each pull request's comments and the head commit, and
    records every POST in ``writes`` next to the reads in ``calls``.
    """

    pulls: list[dict] = field(default_factory=lambda: [pull()])
    reads: dict[int, list[dict]] = field(default_factory=dict)
    default_branch: str = "main"
    errors: dict[str, int] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)
    comments: dict[int, list[dict]] = field(default_factory=dict)
    committed: datetime = NOW - timedelta(hours=3)
    writes: list[tuple[str, dict]] = field(default_factory=list)

    def get(
        self, path: str, params: dict | None = None, accept: str | None = None
    ) -> pr_github_client.Response:
        self.calls.append(path)
        if path in self.errors:
            status = self.errors[path]
            raise pr_github_client.FetchError(
                f"GitHub API returned {status} for GET {path}", status=status
            )
        if path == REPO_PATH:
            return json_response({"default_branch": self.default_branch})
        if path == f"{REPO_PATH}/branches/{self.default_branch}":
            return json_response({"commit": {"sha": MAIN}})
        if path == PULLS_PATH:
            if (params or {}).get("state") != "open":
                raise AssertionError("plan must list only open pull requests")
            return json_response(self.pulls if (params or {}).get("page") == 1 else [])
        if path.startswith(f"{REPO_PATH}/issues/"):
            number = int(path.split("/")[-2])
            page = self.comments.get(number, [])
            return json_response(page if (params or {}).get("page") == 1 else [])
        if path.startswith(f"{REPO_PATH}/git/commits/"):
            date = self.committed.strftime("%Y-%m-%dT%H:%M:%SZ")
            return json_response({"committer": {"date": date}})
        number = int(path.rsplit("/", 1)[1])
        sequence = self.reads.get(number, [{"mergeable": True, "mergeable_state": "clean"}])
        state = sequence.pop(0) if len(sequence) > 1 else sequence[0]
        listed = next(item for item in self.pulls if item["number"] == number)
        return json_response({**listed, **state})

    def single_reads(self, number: int) -> int:
        return self.calls.count(f"{PULLS_PATH}/{number}")

    def post(self, path: str, payload: dict | None = None) -> pr_github_client.Response:
        if path in self.errors:
            status = self.errors[path]
            raise pr_github_client.FetchError(
                f"GitHub API returned {status} for POST {path}", status=status
            )
        self.writes.append((path, payload or {}))
        self.calls.append(f"POST {path}")
        return json_response({"id": len(self.writes)})

    def patch(self, path: str, payload: dict | None = None) -> pr_github_client.Response:
        raise AssertionError(f"plan wrote PATCH {path}")

    def delete(self, path: str, payload: dict | None = None) -> pr_github_client.Response:
        raise AssertionError(f"plan wrote DELETE {path}")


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
    return FakeGitHub(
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
