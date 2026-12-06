"""The release of the review gate without a review (ADR-0032, issue #1199).

Adding `human:released` re-evaluates `pr-review/verdict` (`pr_publish.py
--release`). The verdict is the head's own gated status, which publish set on
that commit; the release writes what publish would write, and only when that
releases a gated head. The workflow job is tested in test_pr_workflow_release.py.
"""

from __future__ import annotations

import json

import pr_cli
import pr_plan
import pr_publish
import pr_verdict_status
import pytest
from pr_context_testkit import file_entry, make_context
from pr_labels import HUMAN_RELEASED
from pr_publish_testkit import (
    MAINTAINER,
    NUMBER,
    REPO,
    FakeGitHub,
    actions_of,
    json_response,
    make_assessment,
    make_review,
    run_cli,
    write_calls,
)

HEAD_SHA = "0123456789abcdef0123456789abcdef01234567"
RUN_URL = "https://github.com/fabiandistler/agents/actions/runs/1"
BOT = {"login": "claude[bot]", "type": "Bot"}


def reach_context(released: bool, **overrides) -> dict:
    files = [file_entry("install.sh")]
    return make_context(head_sha=HEAD_SHA, files=files, human_released=released, **overrides)


def publish_status(verdict: str, *, released: bool) -> dict:
    """The status action publish plans for a reach-path review of HEAD_SHA."""
    review = make_review(head_sha=HEAD_SHA, verdict=verdict, risk="high")
    assessment = make_assessment(head_sha=HEAD_SHA, risk="high")
    plan = pr_plan.plan_publish(reach_context(released), assessment, review, status_url=RUN_URL)
    [action] = actions_of(plan, "set_status")
    return action


def listed(verdict: str, *, released: bool = False) -> dict:
    """That status as GitHub lists it on the head commit."""
    action = publish_status(verdict, released=released)
    return {key: action[key] for key in ("context", "state", "description")}


ERROR = {"context": pr_verdict_status.CONTEXT, "state": "error", "description": "x"}


@pytest.mark.parametrize("verdict", pr_verdict_status.GATED_VERDICTS)
def test_the_gate_status_names_its_verdict(verdict):
    assert pr_verdict_status.gated_verdict(listed(verdict)) == verdict


@pytest.mark.parametrize("status", [None, listed("concerns", released=True), listed("pass"), ERROR])
def test_any_other_status_holds_no_gated_verdict(status):
    assert pr_verdict_status.gated_verdict(status) is None


@pytest.mark.parametrize("verdict", pr_verdict_status.GATED_VERDICTS)
def test_a_release_sets_exactly_the_status_publish_would(verdict):
    plan = pr_plan.plan_release(reach_context(True), listed(verdict), RUN_URL)

    assert plan["actions"] == [publish_status(verdict, released=True)]
    assert plan["actions"][0]["state"] == "success"


@pytest.mark.parametrize(
    ("context", "status", "reason"),
    [
        (reach_context(True), None, "no_verdict_status"),
        (reach_context(True), listed("pass"), "not_gated"),
        (reach_context(True), ERROR, "not_gated"),
        (reach_context(False), listed("concerns"), "not_released"),
        (reach_context(True, state="closed"), listed("concerns"), "pull_request_closed"),
    ],
    ids=["review still running", "pass", "unavailable", "not released", "closed"],
)
def test_anything_but_a_released_gated_head_gets_no_write(context, status, reason):
    plan = pr_plan.plan_release(context, status)

    assert (plan["status"], plan["abort_reason"], plan["actions"]) == ("aborted", reason, [])


class StatusedPullRequest(FakeGitHub):
    """Also serves the head commit's pr-review/verdict status, or none."""

    verdict_status: dict | None = None

    def get(self, path: str, params: dict | None = None, accept: str | None = None):
        if path == f"/repos/{REPO}/commits/{HEAD_SHA}/status":
            return json_response({"statuses": [self.verdict_status] if self.verdict_status else []})
        return super().get(path, params, accept)


def released_pull_request(status: dict | None, actor: dict | None = None) -> FakeGitHub:
    fake = StatusedPullRequest([HEAD_SHA], labels=["review:concerns", HUMAN_RELEASED])
    fake.changed_paths = ["install.sh"]
    fake.events = [
        {
            "event": "labeled",
            "label": {"name": HUMAN_RELEASED},
            "actor": actor or {"login": MAINTAINER, "type": "User"},
            "created_at": "2026-01-01T11:00:00Z",
        }
    ]
    fake.verdict_status = status
    return fake


def test_the_maintainers_label_writes_the_green_status_and_nothing_else():
    fake = released_pull_request(listed("concerns"))

    payload = pr_publish.release_live(REPO, NUMBER, write=True, client=fake, status_url=RUN_URL)

    assert payload["ok"] is True
    [call] = write_calls(fake)
    assert (call["method"], call["path"]) == ("POST", f"/repos/{REPO}/statuses/{HEAD_SHA}")
    assert (call["payload"]["state"], call["payload"]["target_url"]) == ("success", RUN_URL)


@pytest.mark.parametrize(
    ("status", "actor", "reason"),
    [(listed("concerns"), BOT, "not_released"), (None, None, "no_verdict_status")],
    ids=["a bot's label", "review still running"],
)
def test_the_live_release_writes_nothing_else(status, actor, reason):
    fake = released_pull_request(status, actor)

    plan = pr_publish.release_live(REPO, NUMBER, write=True, client=fake)

    assert plan["abort_reason"] == reason
    assert write_calls(fake) == []


RELEASE_ARGS = ["--release", "--live", "--repo", REPO, "--pr", str(NUMBER)]


def test_cli_release_prints_the_plan_without_writing(capsys):
    fake = released_pull_request(listed("block"))

    assert pr_publish.main(RELEASE_ARGS, client=fake) == 0
    assert [action["state"] for action in json.loads(capsys.readouterr().out)["actions"]] == [
        "success"
    ]
    assert write_calls(fake) == []


@pytest.mark.parametrize(
    ("arguments", "cause"),
    [
        (["--release", "--repo", REPO, "--pr", "1"], "--release requires --live"),
        ([*RELEASE_ARGS, "--event", "labeled"], "--release takes no"),
        ([*RELEASE_ARGS, "--hold"], "--release takes no"),
    ],
)
def test_cli_release_usage_errors_name_their_cause(arguments, cause, assert_exit_cause):
    _, stderr = assert_exit_cause(run_cli(*arguments), pr_cli.EXIT_USAGE)
    assert cause in stderr
