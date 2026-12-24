"""Tests for factory_clean_up.py: what bot merges and ended claims leave behind (#1607)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import factory_clean_up
import pr_cli
import pytest
from factory_github_fake import FakeGitHub
from factory_handoff import WORKFLOW_BOT_LOGIN
from pr_github_client import PER_PAGE, FetchError

REPO = "owner/repo"
NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
CLAIM = "agent/issue-9"
MERGED = "claude/issue-7"
MAIN, CLAIMED, HEAD, MOVED = "a" * 40, "b" * 40, "c" * 40, "d" * 40


def claimed_repo(state: str = "closed", own_commits: int = 0) -> FakeGitHub:
    """Issue 9 with its claim, beside a session's branch that sits on the same commit."""
    refs = {"main": MAIN, CLAIM: CLAIMED, "claude/issue-9": CLAIMED}
    fake = FakeGitHub(repo=REPO, refs=refs)
    fake.add_issue(9)
    fake.issues[9]["state"] = state
    fake.compares[f"main...{CLAIMED}"] = {"ahead_by": own_commits}
    return fake


def days_ago(days: float) -> str:
    return (NOW - timedelta(days=days)).isoformat()


def bot_merge(merged_by: str = WORKFLOW_BOT_LOGIN, **changes: object) -> FakeGitHub:
    """Pull request 5, merged yesterday; its issue, its branch and the session's claim are left."""
    refs = {"main": MAIN, MERGED: HEAD, "agent/issue-7": CLAIMED}
    fake = FakeGitHub(repo=REPO, refs=refs)
    fake.add_issue(7)
    fake.compares[f"main...{CLAIMED}"] = {"ahead_by": 0}
    merged = {"state": "closed", "merged_at": days_ago(1), "updated_at": days_ago(1)}
    head = {"ref": MERGED, "sha": HEAD}
    pull = {"number": 5, "body": "Closes #7", "base": {"ref": "main"}, "head": head}
    fake.pulls[5] = {**pull, **merged, **changes}
    # GitHub names the merger only in the single pull request, never in the listing.
    fake.pull_reads[5] = [{"merged_by": {"login": merged_by}}]
    return fake


def open_pull(number: int, **sides: object) -> dict[str, object]:
    """An open pull request from a branch of its own into main, except for the ``sides``."""
    head = {"ref": "claude/next", "sha": MOVED}
    return {"number": number, "state": "open", "head": head, "base": {"ref": "main"}, **sides}


def run(fake: FakeGitHub, *options: str) -> None:
    assert factory_clean_up.main(["--repo", REPO, *options], fake, NOW) == pr_cli.EXIT_OK


def test_a_bot_merge_closes_its_open_issue_and_loses_its_branch():
    fake = bot_merge()
    run(fake)
    assert (fake.issues[7]["state"], fake.issues[7]["state_reason"]) == ("closed", "completed")
    # The claim goes in the same run, but after its issue: a failed closing leaves both.
    assert fake.refs == {"main": MAIN}
    assert fake.writes()[0] == f"PATCH /repos/{REPO}/issues/7"


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"merged_by": "maintainer"}, id="merged-by-a-person"),
        pytest.param({"merged_at": None}, id="closed-unmerged"),
        pytest.param({"merged_at": days_ago(15)}, id="merged-before-the-window"),
        pytest.param({"base": {"ref": "claude/stack"}}, id="merged-into-another-branch"),
    ],
)
def test_any_other_closed_pull_request_changes_nothing(changes):
    fake = bot_merge(**changes)
    run(fake)
    assert fake.writes() == []


@pytest.mark.parametrize(
    ("event", "age", "state"),
    [("reopened", 0.5, "open"), ("reopened", 2, "closed"), ("labeled", 0.5, "closed")],
)
def test_only_an_issue_reopened_after_the_merge_stays_open(event, age, state):
    fake = bot_merge()
    fake.events[7] = [{"event": event, "created_at": days_ago(age)}]
    run(fake)
    assert fake.issues[7]["state"] == state


def test_a_pull_request_that_the_body_closes_stays_open():
    fake = bot_merge(body="Closes #6")
    fake.add_issue(6)
    fake.pulls[6] = open_pull(6)
    run(fake)
    assert fake.issues[6]["state"] == "open"


@pytest.mark.parametrize("body", ["Closes other/repo#7", "Closes #8 and #7 stays open"])
def test_an_issue_that_github_would_not_close_stays_open(body):
    fake = bot_merge(body=body)
    run(fake)
    assert fake.issues[7]["state"] == "open"


@pytest.mark.parametrize("side", ["head", "base"])
@pytest.mark.parametrize("branch", [MERGED, "agent/issue-7"])
def test_a_branch_that_an_open_pull_request_uses_stays(branch, side):
    # Its delete would close that pull request.
    fake = bot_merge()
    fake.pulls[8] = open_pull(8, **{side: {"ref": branch, "sha": fake.refs[branch]}})
    run(fake)
    assert set(fake.refs) == {"main", branch}


def test_a_branch_that_moved_on_after_the_merge_stays():
    fake = bot_merge()
    fake.refs[MERGED] = MOVED
    run(fake)
    assert fake.refs[MERGED] == MOVED


def test_a_branch_name_reaches_the_url_quoted():
    # Unquoted, the URL would end at the `#` and name the branch `fix`.
    fake = bot_merge(head={"ref": "fix#7", "sha": HEAD})
    fake.refs = {"main": MAIN, "fix": MOVED, "fix#7": HEAD}
    run(fake)
    assert f"DELETE /repos/{REPO}/git/refs/heads/fix%237" in fake.writes()


def test_only_a_fresh_merge_that_left_something_costs_a_request_of_its_own():
    fake = bot_merge()
    fake.pulls[4] = {**fake.pulls[5], "number": 4, "body": None, "head": {"ref": "x", "sha": HEAD}}
    old = {**fake.pulls[5], "merged_at": days_ago(15), "updated_at": days_ago(15)}
    fake.pulls |= {number: {**old, "number": number} for number in range(100, 101 + PER_PAGE)}
    run(fake)
    asked = [request for request in fake.requests if "/pulls" in request]
    # The open ones, then one page of more than one closed ones, and of the two fresh
    # merges only the unfinished one.
    assert asked == [f"GET /repos/{REPO}/pulls"] * 2 + [f"GET /repos/{REPO}/pulls/5"]


def test_the_empty_claim_branch_of_a_closed_issue_goes():
    fake = claimed_repo()
    run(fake)
    assert set(fake.refs) == {"main", "claude/issue-9"}


@pytest.mark.parametrize(
    ("state", "own_commits"),
    [
        pytest.param("closed", 1, id="commits-of-its-own"),
        pytest.param("open", 0, id="issue-still-open"),
    ],
)
def test_any_other_claim_branch_stays(state, own_commits):
    fake = claimed_repo(state, own_commits)
    run(fake)
    assert fake.writes() == []


def test_dry_run_prints_the_plan_and_writes_nothing(capsys):
    fake = bot_merge()
    run(fake, "--dry-run")
    plan = {"issues": [7], "merged_branches": [MERGED], "claim_branches": ["agent/issue-7"]}
    assert json.loads(capsys.readouterr().out) == {"dry_run": True, **plan}
    assert fake.writes() == []


def test_each_claim_asks_its_own_issue_for_the_state():
    # A listing of the open issues loses one between two pages when another closes.
    fake = claimed_repo(state="open")
    run(fake)
    paths = ("", "/branches", "/pulls", "/issues", "/pulls", "/issues/9")
    assert fake.requests == [f"GET /repos/{REPO}{path}" for path in paths]


def test_a_failed_delete_is_named_on_stderr_after_the_plan(assert_exit_cause):
    fake = claimed_repo()
    call = f"DELETE /repos/{REPO}/git/refs/heads/{CLAIM}"
    fake.failures[call] = FetchError(f"GitHub API returned 502 for {call}", status=502)
    exit_code = factory_clean_up.main(["--repo", REPO], fake, NOW)
    stdout, stderr = assert_exit_cause(exit_code, pr_cli.EXIT_ACTION_FAILED)
    assert call in stderr
    assert json.loads(stdout)["claim_branches"] == [CLAIM]


def test_a_missing_token_is_named_on_stderr(monkeypatch, assert_exit_cause):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    exit_code = factory_clean_up.main(["--repo", REPO])
    _, stderr = assert_exit_cause(exit_code, pr_cli.EXIT_ACTION_FAILED)
    assert "GITHUB_TOKEN is not set" in stderr
