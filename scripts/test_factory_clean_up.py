"""Tests for factory_clean_up.py: the claims that ended without a commit (#1607)."""

from __future__ import annotations

import json

import factory_clean_up
import pr_cli
import pytest
from factory_github_fake import FakeGitHub
from pr_github_client import FetchError

REPO = "owner/repo"
CLAIM = "agent/issue-9"
MAIN, CLAIMED = "a" * 40, "b" * 40


def claimed_repo(state: str = "closed", own_commits: int = 0) -> FakeGitHub:
    """Issue 9 with its claim, beside a session's branch that sits on the same commit."""
    refs = {"main": MAIN, CLAIM: CLAIMED, "claude/issue-9": CLAIMED}
    fake = FakeGitHub(repo=REPO, refs=refs)
    fake.add_issue(9)
    fake.issues[9]["state"] = state
    fake.compares[f"main...{CLAIMED}"] = {"ahead_by": own_commits}
    return fake


def run(fake: FakeGitHub, *options: str) -> None:
    assert factory_clean_up.main(["--repo", REPO, *options], fake) == pr_cli.EXIT_OK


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
    fake = claimed_repo()
    run(fake, "--dry-run")
    assert json.loads(capsys.readouterr().out) == {"dry_run": True, "claim_branches": [CLAIM]}
    assert fake.writes() == []


def test_each_claim_asks_its_own_issue_for_the_state():
    # A listing of the open issues loses one between two pages when another closes.
    fake = claimed_repo(state="open")
    run(fake)
    assert fake.requests == [f"GET /repos/{REPO}{path}" for path in ("", "/branches", "/issues/9")]


def test_a_failed_delete_is_named_on_stderr_after_the_plan(assert_exit_cause):
    fake = claimed_repo()
    call = f"DELETE /repos/{REPO}/git/refs/heads/{CLAIM}"
    fake.failures[call] = FetchError(f"GitHub API returned 502 for {call}", status=502)
    exit_code = factory_clean_up.main(["--repo", REPO], fake)
    stdout, stderr = assert_exit_cause(exit_code, pr_cli.EXIT_ACTION_FAILED)
    assert call in stderr
    assert json.loads(stdout)["claim_branches"] == [CLAIM]


def test_a_missing_token_is_named_on_stderr(monkeypatch, assert_exit_cause):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    exit_code = factory_clean_up.main(["--repo", REPO])
    _, stderr = assert_exit_cause(exit_code, pr_cli.EXIT_ACTION_FAILED)
    assert "GITHUB_TOKEN is not set" in stderr
