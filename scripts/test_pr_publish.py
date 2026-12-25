"""Tests for the live publish path of scripts/pr_publish.py.

``publish_live`` fetches through an injected fake; no test touches the network.
"""

from __future__ import annotations

import json

import pr_plan
import pr_publish
import pytest
from factory_github_fake import FakeGitHub
from pr_context import SELF_MERGE_PATHS_PATH
from pr_context_testkit import make_context
from pr_github_client import FetchError
from pr_publish_testkit import (
    ACTIVE_AUTO_MERGE,
    BOT_AUTHOR,
    COMMENTS_PATH,
    MARKER,
    NUMBER,
    PR_PATH,
    REPO,
    actions_of,
    bot_armed_pull_request,
    comment_action,
    label_action,
    make_assessment,
    make_review,
    publish_github,
)

SERVER_ERROR = FetchError("server error", status=500)


def context_fetches(fake: FakeGitHub) -> int:
    """How often the pull request's context was fetched: each fetch reads its files once."""
    return fake.requests.count(f"GET {PR_PATH}/files")


# --- Live path ---------------------------------------------------------------


def test_live_dry_run_fetches_once_and_writes_nothing():
    fake = publish_github("abc1234")

    plan = pr_publish.publish_live(REPO, NUMBER, make_assessment(), make_review(), client=fake)

    assert plan["status"] == "planned"
    assert plan["head_sha"] == "abc1234"
    assert context_fetches(fake) == 1
    assert fake.writes() == []


def test_live_dry_run_rechecks_the_head_sha_against_the_assessment():
    fake = publish_github("def456")

    plan = pr_publish.publish_live(REPO, NUMBER, make_assessment(), make_review(), client=fake)

    assert plan["status"] == "aborted"
    assert plan["abort_reason"] == "head_sha_changed"
    assert fake.writes() == []


def test_live_write_applies_exactly_the_planned_actions():
    fake = publish_github("abc1234", "abc1234")

    payload = pr_publish.publish_live(
        REPO, NUMBER, make_assessment(), make_review(), write=True, client=fake
    )

    assert payload["schema_version"] == 1
    assert payload["plan"]["status"] == "planned"
    assert payload["ok"] is True
    assert [result["kind"] for result in payload["results"]] == [
        "set_labels",
        "upsert_comment",
        "request_reviewer",
        "set_status",
    ]
    assert context_fetches(fake) == 2
    assert fake.writes() == [
        f"POST /repos/{REPO}/labels",
        f"POST /repos/{REPO}/labels",
        f"POST /repos/{REPO}/issues/{NUMBER}/labels",
        f"POST {COMMENTS_PATH}",
        f"POST /repos/{REPO}/pulls/{NUMBER}/requested_reviewers",
        f"POST /repos/{REPO}/statuses/abc1234",
    ]


def test_a_changed_head_sha_between_the_fetches_aborts_every_write():
    fake = publish_github("abc1234", "def456")

    payload = pr_publish.publish_live(
        REPO, NUMBER, make_assessment(), make_review(), write=True, client=fake
    )

    assert payload["status"] == "aborted"
    assert payload["abort_reason"] == "head_sha_changed"
    assert payload["actions"] == []
    assert payload["head_sha"] == "def456"
    assert context_fetches(fake) == 2
    assert fake.writes() == []


def test_a_stale_assessment_aborts_before_the_second_fetch():
    fake = publish_github("def456")

    payload = pr_publish.publish_live(
        REPO,
        NUMBER,
        make_assessment(head_sha="abc1234"),
        make_review(head_sha="abc1234"),
        write=True,
        client=fake,
    )

    assert payload["status"] == "aborted"
    assert payload["abort_reason"] == "head_sha_changed"
    assert context_fetches(fake) == 1
    assert fake.writes() == []


def changed_before_the_second_fetch(change) -> FakeGitHub:
    """Pull request NUMBER at abc1234; ``change`` lands on it just before the second fetch."""
    fake = publish_github("abc1234", "abc1234")
    read = fake.get
    # Only a read without a media type is a fetch; the diff read passes one.
    fetches = 0

    def get(path, params=None, accept=None):
        nonlocal fetches
        if path == PR_PATH and accept is None:
            fetches += 1
            if fetches == 2:
                change(fake)
        return read(path, params, accept)

    fake.get = get
    return fake


def add_high_risk_label(fake: FakeGitHub) -> None:
    fake.labels["risk:high"] = {"name": "risk:high"}
    fake.issues[NUMBER]["labels"].append("risk:high")


def change_a_workflow(fake: FakeGitHub) -> None:
    workflow = ".github/workflows/check.yml"
    fake.pull_files[NUMBER] = [
        {"filename": workflow, "status": "modified", "additions": 1, "deletions": 0, "patch": "@@"}
    ]


def post_a_previous_review(fake: FakeGitHub) -> None:
    previous = {"id": 77, "body": f"{MARKER}\nprevious review", "user": {"login": BOT_AUTHOR}}
    fake.comments[NUMBER] = [previous]


@pytest.mark.parametrize(
    ("change", "expected_risk", "expected_comment_id"),
    [
        (add_high_risk_label, "low", None),
        (change_a_workflow, "high", None),
        (post_a_previous_review, "low", 77),
    ],
    ids=["labels", "files", "comments"],
)
def test_live_write_replans_using_the_final_context(change, expected_risk, expected_comment_id):
    fake = changed_before_the_second_fetch(change)
    payload = pr_publish.publish_live(
        REPO, NUMBER, make_assessment(), make_review(), write=True, client=fake
    )

    plan = payload["plan"]
    assert plan["decision"]["risk"] == expected_risk
    assert comment_action(plan)["comment_id"] == expected_comment_id
    if change is add_high_risk_label:
        assert "risk:high" in label_action(plan)["remove"]


def test_a_pull_request_closed_between_fetches_aborts_every_write():
    fake = publish_github("abc1234", "abc1234")
    fake.pull_reads[NUMBER][1]["state"] = "closed"
    plan = pr_publish.publish_live(
        REPO, NUMBER, make_assessment(), make_review(), write=True, client=fake
    )

    assert plan["status"] == "aborted"
    assert plan["abort_reason"] == "pull_request_closed"
    assert plan["actions"] == []
    assert fake.writes() == []


def test_an_already_closed_pull_request_produces_no_actions():
    plan = pr_plan.plan_publish(make_context(state="closed"), make_assessment(), make_review())

    assert plan["status"] == "aborted"
    assert plan["abort_reason"] == "pull_request_closed"
    assert plan["actions"] == []


def test_a_failed_write_is_reported_in_the_results():
    fake = publish_github("abc1234", "abc1234")
    fake.failures[f"POST /repos/{REPO}/labels"] = SERVER_ERROR

    payload = pr_publish.publish_live(
        REPO, NUMBER, make_assessment(), make_review(), write=True, client=fake
    )

    assert payload["ok"] is False
    assert [result["ok"] for result in payload["results"]] == [False, True, True, False]
    assert not any("/statuses/" in write for write in fake.writes()), (
        "a run that failed to publish its verdict must not set the status green"
    )


# --- Auto-merge on the live path ----------------------------------------------


def test_live_plan_enables_auto_merge_on_the_fetched_node_id(monkeypatch):
    monkeypatch.setenv("PR_AUTO_MERGE", "true")
    fake = publish_github("abc1234")

    plan = pr_publish.publish_live(REPO, NUMBER, make_assessment(), make_review(), client=fake)

    assert actions_of(plan, "enable_auto_merge") == [
        {
            "kind": "enable_auto_merge",
            "pull_request_id": "PR_kwDOtest42",
            "method": "merge",
            "expected_head_oid": "abc1234",
        }
    ]


@pytest.mark.parametrize(
    ("changed", "list_at_head", "state"),
    [("scripts/pr_risk.py", "scripts/*", "off"), ("docs/guide.md", "!docs/*", "enabled")],
)
def test_the_self_merge_list_counts_as_the_base_commit_has_it(
    monkeypatch, changed, list_at_head, state
):
    monkeypatch.setenv("PR_AUTO_MERGE", "true")
    fake = publish_github("abc1234", changed_paths=(changed, "docs/other.md"))
    fake.trees["abc1234"] = [{"path": SELF_MERGE_PATHS_PATH, "type": "blob", "text": list_at_head}]

    plan = pr_publish.publish_live(REPO, NUMBER, make_assessment(), make_review(), client=fake)

    assert plan["decision"]["auto_merge"] == state


# The enable mutation pins a commit SHA of at least seven hex digits.
SHA = "abc1234"
CLEAN_REFUSAL = {
    "type": "UNPROCESSABLE",
    "message": "Pull request Pull request is in clean status",
}
# repo-maintenance run 48152783564: a check of the pull request was red.
UNSTABLE_REFUSAL = {"message": "Pull request Pull request is in unstable status"}


@pytest.mark.parametrize("refusal", [CLEAN_REFUSAL, UNSTABLE_REFUSAL], ids=["clean", "unstable"])
def test_a_status_refusal_leaves_the_pull_request_to_a_human(monkeypatch, refusal):
    monkeypatch.setenv("PR_AUTO_MERGE", "true")
    fake = publish_github(SHA, SHA, SHA)
    fake.graphql_body = json.dumps({"data": None, "errors": [refusal]}).encode("utf-8")

    payload = pr_publish.publish_live(
        REPO,
        NUMBER,
        make_assessment(head_sha=SHA),
        make_review(head_sha=SHA),
        write=True,
        client=fake,
    )

    assert payload["ok"] is True, "decision D: the run stays green"
    assert payload["follow_up"]["plan"]["decision"]["auto_merge"] == "refused"
    assert not {"needs-review", "auto-merge:bot"} & set(fake.issues[NUMBER]["labels"])
    [comment] = fake.comments[NUMBER]
    assert "dein Klick genügt" in comment["body"]
    assert "Auto-merge could not be armed" in comment["body"]
    assert fake.writes().count("POST /graphql") == 1, "the refused enable is never retried"


@pytest.mark.parametrize("event", ["pull_request_target", "workflow_dispatch"])
def test_only_a_review_that_rework_follows_promises_an_agent(monkeypatch, event):
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    fake = publish_github("abc1234", "abc1234")
    for read in fake.pull_reads[NUMBER]:
        read["head"]["ref"] = "agent/x"
    review = make_review(verdict="concerns", findings=[{"severity": "warning", "message": "F."}])

    pr_publish.publish_live(REPO, NUMBER, make_assessment(), review, write=True, client=fake)

    promised = "Der Agent bessert 1 Fehler nach" in fake.comments[NUMBER][0]["body"]
    assert promised == (event == "pull_request_target")
    assert ("needs-review" in fake.issues[NUMBER]["labels"]) != promised


def test_any_other_graphql_refusal_still_fails_the_run(monkeypatch):
    monkeypatch.setenv("PR_AUTO_MERGE", "true")
    fake = publish_github(SHA, SHA)
    refusal = {"message": "Pull request Auto merge is not allowed for this repository"}
    fake.graphql_body = json.dumps({"data": None, "errors": [refusal]}).encode("utf-8")

    payload = pr_publish.publish_live(
        REPO,
        NUMBER,
        make_assessment(head_sha=SHA),
        make_review(head_sha=SHA),
        write=True,
        client=fake,
    )

    assert payload["ok"] is False
    assert "follow_up" not in payload


@pytest.mark.parametrize(("mergeable", "expected"), [(None, "kept"), (False, "disabled")])
def test_live_mergeability_still_being_computed_never_disables(monkeypatch, mergeable, expected):
    monkeypatch.setenv("PR_AUTO_MERGE", "true")
    fake = bot_armed_pull_request("abc1234")
    fake.pull_reads[NUMBER][0]["mergeable"] = mergeable

    plan = pr_publish.publish_live(REPO, NUMBER, make_assessment(), make_review(), client=fake)

    assert plan["decision"]["auto_merge"] == expected


# --- Auto-merge writes that fail half-way (#765) -------------------------------


def run(job: str, fake: FakeGitHub) -> dict:
    """One write run of ``job`` (hold or publish); publish carries a block verdict."""
    if job == "hold":
        return pr_publish.hold_live(REPO, NUMBER, "synchronize", write=True, client=fake)
    review = make_review(verdict="block", risk="high")
    return pr_publish.publish_live(REPO, NUMBER, make_assessment(), review, write=True, client=fake)


@pytest.mark.parametrize("retry", ["hold", "publish"])
@pytest.mark.parametrize("failed", ["hold", "publish"])
def test_a_failed_disable_keeps_the_bot_label_so_the_next_run_disables(failed, retry):
    fake = bot_armed_pull_request(*[SHA] * 4)
    fake.failures["POST /graphql"] = SERVER_ERROR

    first = run(failed, fake)

    assert first["ok"] is False
    assert fake.pulls[NUMBER]["auto_merge"] == ACTIVE_AUTO_MERGE
    labels = fake.issues[NUMBER]["labels"]
    assert "auto-merge:bot" in labels, "without it the auto-merge reads as a human's"

    fake.failures.clear()
    second = run(retry, fake)

    assert second["ok"] is True
    assert fake.pulls[NUMBER]["auto_merge"] is None
    assert "auto-merge:bot" not in fake.issues[NUMBER]["labels"]


def test_a_failed_label_write_withholds_the_enable(monkeypatch):
    monkeypatch.setenv("PR_AUTO_MERGE", "true")
    fake = publish_github(SHA, SHA)
    fake.failures[f"POST /repos/{REPO}/issues/{NUMBER}/labels"] = SERVER_ERROR

    payload = pr_publish.publish_live(
        REPO,
        NUMBER,
        make_assessment(head_sha=SHA),
        make_review(head_sha=SHA),
        write=True,
        client=fake,
    )

    assert payload["ok"] is False
    assert "POST /graphql" not in fake.writes(), (
        "an auto-merge without auto-merge:bot would read as a human's"
    )
    assert fake.pulls[NUMBER]["auto_merge"] is None
