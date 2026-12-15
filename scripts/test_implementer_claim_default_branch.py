"""The claim follows the repository's default branch, not a hard-coded `main` (#1436).

Also the malformed repository and comparison payloads it reads for that.

A sibling of test_implementer_claim.py, which holds the fake and is near the
20,000-byte file cap.
"""

from __future__ import annotations

import implementer_claim
import pytest
from test_implementer_claim import (
    AHEAD_SHA,
    BRANCH,
    COMMENTS,
    CREATE_REF,
    MAIN_SHA,
    OLD_SHA,
    REPO,
    UPDATE_REF,
    FakeGitHub,
    claim,
)

TRUNK_SHA = "d" * 40


def trunk_repository(**fields) -> FakeGitHub:
    return FakeGitHub(default_branch="trunk", default_sha=TRUNK_SHA, **fields)


def test_a_new_claim_branches_from_the_default_branch_head():
    fake = trunk_repository()
    outcome = claim(fake)
    assert outcome.outcome == implementer_claim.CLAIMED
    assert fake.writes == [("POST", CREATE_REF, {"ref": f"refs/heads/{BRANCH}", "sha": TRUNK_SHA})]
    assert f"/repos/{REPO}/git/ref/heads/main" not in fake.reads


def test_a_branch_left_behind_without_own_commits_is_fast_forwarded_to_the_default_branch():
    fake = trunk_repository(branch_sha=OLD_SHA, ahead_by=0)
    assert claim(fake).outcome == implementer_claim.RECLAIMED
    assert fake.compared == [f"/repos/{REPO}/compare/{TRUNK_SHA}...{OLD_SHA}"]
    assert fake.writes == [("PATCH", UPDATE_REF, {"sha": TRUNK_SHA, "force": False})]


def test_a_branch_left_behind_with_own_commits_goes_to_a_person_naming_the_default_branch():
    fake = trunk_repository(branch_sha=AHEAD_SHA, ahead_by=2)
    assert claim(fake).outcome == implementer_claim.NEEDS_HUMAN
    assert fake.compared == [f"/repos/{REPO}/compare/{TRUNK_SHA}...{AHEAD_SHA}"]
    comment = next(write[2]["body"] for write in fake.writes if write[1] == COMMENTS)
    assert "not on `trunk`" in comment
    assert "`main`" not in comment


def test_a_main_repository_names_main_in_the_handoff():
    fake = FakeGitHub(branch_sha=AHEAD_SHA, ahead_by=1)
    assert claim(fake).outcome == implementer_claim.NEEDS_HUMAN
    assert "not on `main`" in fake.writes[0][2]["body"]
    assert MAIN_SHA in fake.compared[0]


@pytest.mark.parametrize(
    "payload", [{}, {"default_branch": ""}, []], ids=["missing", "empty", "list"]
)
def test_a_malformed_repository_is_an_api_error_before_any_write(payload):
    fake = FakeGitHub(canned_payloads={f"/repos/{REPO}": payload})
    with pytest.raises(implementer_claim.FetchError):
        claim(fake)
    assert fake.writes == []


def test_a_malformed_comparison_is_an_api_error():
    compare = f"/repos/{REPO}/compare/{MAIN_SHA}...{OLD_SHA}"
    fake = FakeGitHub(branch_sha=OLD_SHA, canned_payloads={compare: {"ahead_by": "many"}})
    with pytest.raises(implementer_claim.FetchError):
        claim(fake)
