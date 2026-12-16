"""Tests for the model-free plan writer (scripts/pr_apply.py, scripts/pr_actions.py).

The public seam is ``apply_plan(plan, fake)``. Every test injects
``factory_github_fake.FakeGitHub``; none performs a network call.
"""

from __future__ import annotations

import re

import pr_apply
import pytest
from pr_apply_testkit import (
    ASSIGNEES_PATH,
    ISSUE_COMMENTS_PATH,
    ISSUE_LABELS_PATH,
    LABELS_PATH,
    MAINTAINER,
    NUMBER,
    REPO,
    REVIEWERS_PATH,
    apply_github,
    make_plan,
    only_result,
)
from pr_github_client import FetchError

# --- set_labels --------------------------------------------------------------


def test_set_labels_creates_each_label_then_adds_and_removes():
    fake = apply_github(labels=("risk:high",))
    plan = make_plan(
        [{"kind": "set_labels", "add": ["risk:low", "review:pass"], "remove": ["risk:high"]}]
    )

    result = only_result(pr_apply.apply_plan(plan, fake))

    assert result["kind"] == "set_labels"
    assert result["ok"] is True
    assert isinstance(result["detail"], str) and result["detail"]
    assert fake.writes() == [
        f"POST {LABELS_PATH}",
        f"POST {LABELS_PATH}",
        f"POST {ISSUE_LABELS_PATH}",
        f"DELETE {ISSUE_LABELS_PATH}/risk%3Ahigh",
    ]
    for name in ("risk:low", "review:pass"):
        assert re.fullmatch(r"[0-9a-f]{6}", fake.labels[name]["color"])
        assert fake.labels[name]["description"]
    assert fake.issues[NUMBER]["labels"] == ["risk:low", "review:pass"]


def test_the_result_names_the_labels_it_added_and_removed():
    plan = make_plan(
        [{"kind": "set_labels", "add": ["risk:low", "review:pass"], "remove": ["risk:high"]}]
    )

    result = only_result(pr_apply.apply_plan(plan, apply_github(labels=("risk:high",))))

    assert result["added"] == ["risk:low", "review:pass"]
    assert result["removed"] == ["risk:high"]


def test_a_failed_label_write_reports_only_the_labels_written_before_it():
    fake = apply_github(labels=("risk:high", "review:block", "needs-review"))
    fake.failures[f"DELETE {ISSUE_LABELS_PATH}/review%3Ablock"] = FetchError(
        "server error", status=500
    )
    plan = make_plan(
        [
            {
                "kind": "set_labels",
                "add": ["risk:low"],
                "remove": ["risk:high", "review:block", "needs-review"],
            }
        ]
    )

    result = only_result(pr_apply.apply_plan(plan, fake))

    assert result["ok"] is False
    assert result["added"] == ["risk:low"]
    assert result["removed"] == ["risk:high"]


def test_every_label_in_the_vocabulary_has_a_creation_entry():
    labels = [
        "risk:low",
        "risk:medium",
        "risk:high",
        "review:pass",
        "review:concerns",
        "review:block",
        "review:unavailable",
        "needs-review",
        "do-not-merge",
        "auto-merge:bot",
    ]
    fake = apply_github()

    result = only_result(
        pr_apply.apply_plan(make_plan([{"kind": "set_labels", "add": labels, "remove": []}]), fake)
    )

    assert result["ok"] is True
    assert fake.writes() == [f"POST {LABELS_PATH}"] * len(labels) + [f"POST {ISSUE_LABELS_PATH}"]
    assert list(fake.labels) == labels


def test_an_existing_label_is_not_an_error():
    fake = apply_github()
    fake.labels["risk:low"] = {"name": "risk:low"}

    result = only_result(
        pr_apply.apply_plan(
            make_plan([{"kind": "set_labels", "add": ["risk:low"], "remove": []}]), fake
        )
    )

    assert result["ok"] is True
    assert fake.writes() == [f"POST {LABELS_PATH}", f"POST {ISSUE_LABELS_PATH}"]


def test_a_failed_label_creation_stops_the_label_action():
    fake = apply_github(labels=("risk:high",))
    fake.failures[f"POST {LABELS_PATH}"] = FetchError("server error", status=500)

    result = only_result(
        pr_apply.apply_plan(
            make_plan([{"kind": "set_labels", "add": ["risk:low"], "remove": ["risk:high"]}]),
            fake,
        )
    )

    assert result["ok"] is False
    assert "500" in result["detail"]
    assert fake.writes() == [f"POST {LABELS_PATH}"]
    assert (result["added"], result["removed"]) == ([], [])


def test_a_missing_stale_label_is_not_an_error():
    fake = apply_github()

    result = only_result(
        pr_apply.apply_plan(
            make_plan([{"kind": "set_labels", "add": [], "remove": ["risk:high"]}]), fake
        )
    )

    assert result["ok"] is True
    assert fake.writes() == [f"DELETE {ISSUE_LABELS_PATH}/risk%3Ahigh"]


def test_a_failed_label_removal_fails_the_action():
    fake = apply_github(labels=("risk:high",))
    fake.failures[f"DELETE {ISSUE_LABELS_PATH}/risk%3Ahigh"] = FetchError(
        "server error", status=500
    )

    result = only_result(
        pr_apply.apply_plan(
            make_plan([{"kind": "set_labels", "add": [], "remove": ["risk:high"]}]), fake
        )
    )

    assert result["ok"] is False
    assert "500" in result["detail"]


def test_an_empty_label_change_makes_no_call():
    fake = apply_github()

    result = only_result(
        pr_apply.apply_plan(make_plan([{"kind": "set_labels", "add": [], "remove": []}]), fake)
    )

    assert result["ok"] is True
    assert fake.requests == []


# --- upsert_comment ----------------------------------------------------------


def test_existing_comment_is_updated_in_place():
    fake = apply_github()
    fake.comments[NUMBER] = [{"id": 7, "body": "old"}]
    plan = make_plan(
        [
            {
                "kind": "upsert_comment",
                "comment_id": 7,
                "marker": "<!-- pr-review-bot -->",
                "body": "new",
            }
        ]
    )

    result = only_result(pr_apply.apply_plan(plan, fake))

    assert result["kind"] == "upsert_comment"
    assert result["ok"] is True
    assert fake.writes() == [f"PATCH /repos/{REPO}/issues/comments/7"]
    assert fake.comments[NUMBER][0]["body"] == "new"


def test_a_new_comment_is_posted_to_the_pull_request():
    fake = apply_github()
    plan = make_plan(
        [
            {
                "kind": "upsert_comment",
                "comment_id": None,
                "marker": "<!-- pr-review-bot -->",
                "body": "hello",
            }
        ]
    )

    result = only_result(pr_apply.apply_plan(plan, fake))

    assert result["ok"] is True
    assert fake.writes() == [f"POST {ISSUE_COMMENTS_PATH}"]
    assert [comment["body"] for comment in fake.comments[NUMBER]] == ["hello"]


@pytest.mark.parametrize("comment_id", [0, -1, "7", True, 1.5])
def test_an_invalid_comment_id_is_rejected_before_any_call(comment_id):
    fake = apply_github()
    plan = make_plan(
        [{"kind": "upsert_comment", "comment_id": comment_id, "marker": "m", "body": "hello"}]
    )

    with pytest.raises(pr_apply.PlanError):
        pr_apply.apply_plan(plan, fake)

    assert fake.requests == []


@pytest.mark.parametrize("body", ["", "   ", None, 7])
def test_an_invalid_comment_body_is_rejected_before_any_call(body):
    fake = apply_github()
    plan = make_plan([{"kind": "upsert_comment", "comment_id": None, "marker": "m", "body": body}])

    with pytest.raises(pr_apply.PlanError):
        pr_apply.apply_plan(plan, fake)

    assert fake.requests == []


# --- Reviewer and assignee ---------------------------------------------------


def test_the_maintainer_is_requested_as_reviewer():
    fake = apply_github()
    plan = make_plan([{"kind": "request_reviewer", "login": MAINTAINER}])

    result = only_result(pr_apply.apply_plan(plan, fake))

    assert result["ok"] is True
    assert fake.writes() == [f"POST {REVIEWERS_PATH}"]
    assert fake.pulls[NUMBER]["requested_reviewers"] == [{"login": MAINTAINER}]


def test_the_maintainer_is_assigned_when_he_authored_the_pull_request():
    fake = apply_github()
    plan = make_plan([{"kind": "assign", "login": MAINTAINER}])

    result = only_result(pr_apply.apply_plan(plan, fake))

    assert result["ok"] is True
    assert fake.writes() == [f"POST {ASSIGNEES_PATH}"]
    assert fake.issues[NUMBER]["assignees"] == [{"login": MAINTAINER}]


@pytest.mark.parametrize("kind", ["request_reviewer", "assign"])
@pytest.mark.parametrize("login", ["octocat", "Fabiandistler", "", None, 7])
def test_anyone_but_the_maintainer_is_rejected_before_any_call(kind, login):
    fake = apply_github()
    plan = make_plan(
        [
            {"kind": "set_labels", "add": ["risk:low"], "remove": []},
            {"kind": kind, "login": login},
        ]
    )

    with pytest.raises(pr_apply.PlanError):
        pr_apply.apply_plan(plan, fake)

    assert fake.requests == []


# --- Fail closed -------------------------------------------------------------


@pytest.mark.parametrize(
    "action",
    [
        {"kind": "approve"},
        {"kind": "request_changes"},
        {"kind": "close"},
        {"kind": "merge_pull_request"},
        {"kind": "merge"},
        {},
    ],
)
def test_an_unsupported_action_is_rejected_before_any_call(action):
    fake = apply_github()
    plan = make_plan([{"kind": "set_labels", "add": ["risk:low"], "remove": []}, action])

    with pytest.raises(pr_apply.PlanError):
        pr_apply.apply_plan(plan, fake)

    assert fake.requests == []


def test_an_aborted_plan_applies_nothing():
    fake = apply_github()
    plan = make_plan(
        [{"kind": "set_labels", "add": ["risk:low"], "remove": []}],
        status="aborted",
        abort_reason="head_sha_changed",
    )

    assert pr_apply.apply_plan(plan, fake) == []
    assert fake.requests == []


def test_every_action_yields_one_result_and_a_failure_does_not_stop_the_next():
    fake = apply_github()
    fake.failures[f"POST {LABELS_PATH}"] = FetchError("server error", status=500)
    plan = make_plan(
        [
            {"kind": "set_labels", "add": ["risk:low"], "remove": []},
            {"kind": "upsert_comment", "comment_id": None, "marker": "m", "body": "hello"},
            {"kind": "request_reviewer", "login": MAINTAINER},
        ]
    )

    results = pr_apply.apply_plan(plan, fake)

    assert [result["kind"] for result in results] == [
        "set_labels",
        "upsert_comment",
        "request_reviewer",
    ]
    assert [result["ok"] for result in results] == [False, True, True]
    assert f"POST {ISSUE_COMMENTS_PATH}" in fake.writes()
    assert f"POST {REVIEWERS_PATH}" in fake.writes()


# --- Plan validation ---------------------------------------------------------


@pytest.mark.parametrize(
    "plan",
    [
        [],
        "plan",
        {"schema_version": 2, "repo": REPO, "number": NUMBER, "status": "planned", "actions": []},
        {
            "schema_version": 1,
            "repo": "not-a-repo",
            "number": NUMBER,
            "status": "planned",
            "actions": [],
        },
        {"schema_version": 1, "repo": REPO, "number": 0, "status": "planned", "actions": []},
        {"schema_version": 1, "repo": REPO, "number": True, "status": "planned", "actions": []},
        {"schema_version": 1, "repo": REPO, "number": NUMBER, "status": "weird", "actions": []},
        {"schema_version": 1, "repo": REPO, "number": NUMBER, "status": "planned", "actions": {}},
        {
            "schema_version": 1,
            "repo": REPO,
            "number": NUMBER,
            "status": "planned",
            "actions": ["x"],
        },
        {"schema_version": 1, "repo": REPO, "number": NUMBER, "status": "planned"},
    ],
)
def test_a_malformed_plan_is_rejected_before_any_call(plan):
    fake = apply_github()

    with pytest.raises(pr_apply.PlanError):
        pr_apply.apply_plan(plan, fake)

    assert fake.requests == []


@pytest.mark.parametrize(
    "action",
    [
        {"kind": "set_labels", "add": "risk:low", "remove": []},
        {"kind": "set_labels", "add": [""], "remove": []},
        {"kind": "set_labels", "add": ["risk:critical"], "remove": []},
        {"kind": "set_labels", "add": ["risk:low"], "remove": ["risk:low"]},
        {"kind": "set_labels", "add": ["risk:low"]},
    ],
)
def test_a_malformed_label_action_is_rejected_before_any_call(action):
    fake = apply_github()

    with pytest.raises(pr_apply.PlanError):
        pr_apply.apply_plan(make_plan([action]), fake)

    assert fake.requests == []
