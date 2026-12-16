"""The implementer intake: ``assess`` and the branch rule, against the routed fake API.

No workflow run and no claim: these call the intake module directly and check
that it only reads.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import cast

import implementer_intake
import pytest
from implementer_setup import DEFAULT_SETUP
from pr_github_client import FetchError, GitHubClient
from test_implementer_claim import (
    AHEAD_SHA,
    BRANCH,
    COMMENTS,
    ISSUE,
    ISSUE_PATH,
    MAIN_SHA,
    PULLS,
    REPO,
    FakeGitHub,
    http_error,
    pull_request,
)
from test_implementer_intake_gates import blocker

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def assess(fake: FakeGitHub) -> implementer_intake.Intake:
    intake = implementer_intake.assess(cast(GitHubClient, fake), REPO, ISSUE, DEFAULT_SETUP)
    assert fake.writes == [], "the intake only reads"
    return intake


def test_an_issue_that_may_start_carries_its_contract_and_no_blockers():
    intake = assess(FakeGitHub(issue_body="Build the fix."))
    assert intake.stop is None
    assert intake.pull_request is None
    assert intake.contract is not None
    assert "Build the fix." in intake.contract
    assert intake.blockers is not None
    assert not intake.blockers.block


def test_a_pull_request_holding_the_issue_stops_before_the_ticket_is_read():
    fake = FakeGitHub(pulls=[pull_request(number=9, body=f"Closes #{ISSUE}")])
    intake = assess(fake)
    assert (intake.stop, intake.pull_request) == (implementer_intake.PR_EXISTS, 9)
    assert intake.contract is None
    assert fake.reads == [PULLS]
    assert ISSUE_PATH not in fake.reads


def test_an_open_pull_request_on_the_branch_holds_the_issue():
    fake = FakeGitHub(pulls=[pull_request(number=4, head_label=f"fabiandistler:{BRANCH}")])
    assert assess(fake).pull_request == 4


def test_an_issue_without_a_contract_stops_before_its_blockers_are_read():
    fake = FakeGitHub(issue_body="Build this.", issue_author_association="NONE")
    intake = assess(fake)
    assert intake.stop == implementer_intake.NO_CONTRACT
    assert (intake.contract, intake.blockers) == (None, None)
    assert COMMENTS in fake.reads
    assert not any("/dependencies/" in path for path in fake.reads)


def test_an_open_blocker_stops_with_its_number_and_the_contract():
    fake = FakeGitHub(
        issue_body="Blocked by: #3",
        blocker_issues={3: blocker(state="open", state_reason=None)},
    )
    intake = assess(fake)
    assert intake.stop == implementer_intake.BLOCKED
    assert intake.contract is not None
    assert intake.blockers is not None
    assert intake.blockers.numbers == (3,)


def test_a_done_blocker_lets_the_issue_start():
    fake = FakeGitHub(issue_body="Blocked by: #3", blocker_issues={3: blocker()})
    assert assess(fake).stop is None


def test_assess_reads_no_branch_and_no_run():
    fake = FakeGitHub(branch_sha=AHEAD_SHA, ahead_by=2, jobs={})
    assert assess(fake).stop is None, "the branch rule is the callers' step, not a stop"
    assert not any("/git/ref" in path or "/actions/" in path for path in fake.reads)


def test_an_api_error_surfaces():
    fake = FakeGitHub(errors={("GET", ISSUE_PATH): http_error(502, ISSUE_PATH)})
    with pytest.raises(FetchError) as caught:
        assess(fake)
    assert caught.value.status == 502


# The branch rule.


@pytest.mark.parametrize(("ahead_by", "needs_person"), [(0, False), (1, True), (5, True)])
def test_the_branch_rule_counts_only_commits_of_its_own(ahead_by, needs_person):
    fake = FakeGitHub(ahead_by=ahead_by)
    client = cast(GitHubClient, fake)
    assert implementer_intake.has_own_commits(client, REPO, MAIN_SHA, AHEAD_SHA) is needs_person
    assert fake.compared == [f"/repos/{REPO}/compare/{MAIN_SHA}...{AHEAD_SHA}"]


def branch_stop(fake: FakeGitHub) -> str | None:
    client = cast(GitHubClient, fake)
    return implementer_intake.existing_branch_stop(client, REPO, ISSUE, BRANCH, NOW)


def test_a_missing_branch_has_no_stop():
    fake = FakeGitHub(branch_sha=None, ahead_by=3)
    assert branch_stop(fake) is None
    assert fake.compared == []


@pytest.mark.parametrize(("ahead_by", "stop"), [(0, None), (2, implementer_intake.NEEDS_HUMAN)])
def test_an_existing_branch_is_compared_with_the_default_branch(ahead_by, stop):
    fake = FakeGitHub(branch_sha=AHEAD_SHA, ahead_by=ahead_by)
    assert branch_stop(fake) == stop
    assert fake.compared == [f"/repos/{REPO}/compare/main...{AHEAD_SHA}"]
    assert fake.writes == []


def test_a_branch_read_error_other_than_404_surfaces():
    branch_ref = f"/repos/{REPO}/git/ref/heads/{BRANCH}"
    fake = FakeGitHub(errors={("GET", branch_ref): http_error(500, branch_ref)})
    with pytest.raises(FetchError):
        branch_stop(fake)
