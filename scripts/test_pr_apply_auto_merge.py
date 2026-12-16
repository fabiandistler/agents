"""Tests for the auto-merge writes of scripts/pr_apply.py.

GitHub has no REST endpoint for auto-merge, so both actions resolve to one
GraphQL mutation each. Every test injects ``factory_github_fake.FakeGitHub``;
none touches the network.
"""

from __future__ import annotations

import json

import pr_apply
import pytest
from factory_github_fake import FakeGitHub
from pr_apply_testkit import NODE_ID, apply_github, make_plan, only_result
from pr_github_client import FetchError

HEAD_SHA = "0123456789abcdef0123456789abcdef01234567"
ENABLE = {
    "kind": "enable_auto_merge",
    "pull_request_id": NODE_ID,
    "method": "merge",
    "expected_head_oid": HEAD_SHA,
}
DISABLE = {"kind": "disable_auto_merge", "pull_request_id": NODE_ID}


def plan_with(action: dict) -> dict:
    return make_plan([action], head_sha=HEAD_SHA)


def refusing_github(errors: list[dict]) -> FakeGitHub:
    """GraphQL reports a refused mutation with HTTP 200 and an errors list."""
    fake = apply_github()
    fake.graphql_body = json.dumps({"data": None, "errors": errors}).encode("utf-8")
    return fake


def test_enable_sends_the_merge_commit_mutation_pinned_to_the_reviewed_head():
    fake = apply_github()

    result = only_result(pr_apply.apply_plan(plan_with(ENABLE), fake))

    assert result["ok"] is True
    assert result["detail"]
    assert fake.requests == ["POST /graphql"]
    assert fake.mutations == [
        {
            "name": "enablePullRequestAutoMerge",
            "variables": {
                "pullRequestId": NODE_ID,
                "mergeMethod": "MERGE",
                "expectedHeadOid": HEAD_SHA,
            },
        }
    ]


def test_disable_sends_the_disable_mutation_for_the_pull_request():
    fake = apply_github()

    result = only_result(pr_apply.apply_plan(plan_with(DISABLE), fake))

    assert result["ok"] is True
    assert fake.requests == ["POST /graphql"]
    assert fake.mutations == [
        {"name": "disablePullRequestAutoMerge", "variables": {"pullRequestId": NODE_ID}}
    ]


def test_a_graphql_error_fails_the_action_with_its_message():
    message = "Pull request Auto merge is not allowed for this repository"
    fake = refusing_github([{"message": message}])

    result = only_result(pr_apply.apply_plan(plan_with(ENABLE), fake))

    assert result["ok"] is False
    assert message in result["detail"]


# How GitHub refuses to arm auto-merge on a pull request it could merge right
# now (mergeStateStatus CLEAN): one error, "Pull request" written twice, type
# UNPROCESSABLE (gh CLI output and public reports; GitHub documents no code).
CLEAN_REFUSAL = {
    "type": "UNPROCESSABLE",
    "path": ["enablePullRequestAutoMerge"],
    "message": "Pull request Pull request is in clean status",
}
# The same refusal while a check of the pull request fails (mergeStateStatus
# UNSTABLE), from repo-maintenance run 48152783564.
UNSTABLE_REFUSAL = {**CLEAN_REFUSAL, "message": "Pull request Pull request is in unstable status"}


def test_a_successful_enable_reports_auto_merge_as_armed():
    result = only_result(pr_apply.apply_plan(plan_with(ENABLE), apply_github()))

    assert result["armed"] is True


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (CLEAN_REFUSAL, "already mergeable"),
        ({"message": CLEAN_REFUSAL["message"]}, "already mergeable"),
        (UNSTABLE_REFUSAL, "a failing check"),
        ({"message": UNSTABLE_REFUSAL["message"]}, "a failing check"),
    ],
    ids=["clean with type", "clean message only", "unstable with type", "unstable message only"],
)
def test_a_status_refusal_succeeds_without_arming(error, reason):
    fake = refusing_github([error])

    result = only_result(pr_apply.apply_plan(plan_with(ENABLE), fake))

    assert result["ok"] is True, "decision D: a refused enable is no failure"
    assert result["armed"] is False
    assert reason in result["detail"]


@pytest.mark.parametrize(
    ("action", "errors"),
    [
        (ENABLE, [CLEAN_REFUSAL, {"message": "Something else went wrong"}]),
        (ENABLE, [{**CLEAN_REFUSAL, "type": "FORBIDDEN"}]),
        (ENABLE, [{**CLEAN_REFUSAL, "message": "Pull request is in clean status, and more"}]),
        (ENABLE, [{**CLEAN_REFUSAL, "message": "Pull request Pull request is in blocked status"}]),
        (DISABLE, [CLEAN_REFUSAL]),
        (DISABLE, [UNSTABLE_REFUSAL]),
    ],
    ids=[
        "a second error",
        "another type",
        "another message",
        "another status",
        "clean on disable",
        "unstable on disable",
    ],
)
def test_anything_but_an_exact_status_refusal_still_fails(action, errors):
    fake = refusing_github(errors)

    result = only_result(pr_apply.apply_plan(plan_with(action), fake))

    assert result["ok"] is False
    assert "armed" not in result


def test_an_unreadable_graphql_response_fails_the_action():
    fake = apply_github()
    fake.graphql_body = b"<html>"

    result = only_result(pr_apply.apply_plan(plan_with(DISABLE), fake))

    assert result["ok"] is False


def test_an_http_error_fails_the_action():
    fake = apply_github()
    fake.failures["POST /graphql"] = FetchError("bad gateway", status=502)

    result = only_result(pr_apply.apply_plan(plan_with(ENABLE), fake))

    assert result["ok"] is False
    assert "502" in result["detail"]


@pytest.mark.parametrize(
    "action",
    [
        {**ENABLE, "method": "squash"},
        {**ENABLE, "method": "rebase"},
        {key: value for key, value in ENABLE.items() if key != "method"},
        {**ENABLE, "pull_request_id": ""},
        {key: value for key, value in ENABLE.items() if key != "pull_request_id"},
        {**ENABLE, "expected_head_oid": "fedcba9876543210fedcba9876543210fedcba98"},
        {key: value for key, value in ENABLE.items() if key != "expected_head_oid"},
        {**DISABLE, "pull_request_id": None},
    ],
    ids=[
        "squash",
        "rebase",
        "no method",
        "empty node id",
        "no node id",
        "head other than the plan's",
        "no expected head",
        "disable without node id",
    ],
)
def test_a_malformed_auto_merge_action_is_rejected_before_any_call(action):
    fake = apply_github()

    with pytest.raises(pr_apply.PlanError):
        pr_apply.apply_plan(
            make_plan([{"kind": "set_labels", "add": [], "remove": []}, action], head_sha=HEAD_SHA),
            fake,
        )

    assert fake.requests == []


def test_the_dry_run_shows_the_mutation_without_a_call():
    operations = pr_apply.resolve_operations(plan_with(ENABLE))

    assert [(operation.method, operation.path) for operation in operations] == [
        ("POST", "/graphql")
    ]
    assert operations[0].as_json()["payload"]["variables"]["mergeMethod"] == "MERGE"
