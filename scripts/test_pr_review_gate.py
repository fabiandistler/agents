"""Tests for the review gate on reach paths (issue #1199).

A `concerns` or `block` verdict on a pull request that changes a reach path
keeps `pr-review/verdict` red until the maintainer adds `human:released`; a push
takes the label off. These tests cover the reach list (pr_risk.py), the status
(pr_verdict_status.py, pr_plan.py), the actor check (pr_release.py), the live
publish path (pr_publish.py) and the label removal on a push. None touches the
network.
"""

from __future__ import annotations

from datetime import datetime, timezone

import factory_github_fake
import pr_plan
import pr_publish
import pr_release
import pr_risk
import pr_verdict_status
import pytest
from pr_context_testkit import file_entry, make_context
from pr_labels import HUMAN_RELEASED
from pr_publish_testkit import (
    EVENTS_PATH,
    HEAD_PUSHED_AT,
    MAINTAINER,
    NUMBER,
    REPO,
    actions_of,
    make_assessment,
    make_review,
    publish_github,
)

HEAD_SHA = "0123456789abcdef0123456789abcdef01234567"
HEAD_TIME = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
AFTER_HEAD = "2026-01-01T11:00:00Z"

REACH_PATHS = [
    ".github/workflows/pr-review.yml",
    "scripts/pr_review_prompt.md",
    "scripts/pr_card_prompt.md",
    "scripts/pr_risk.py",
    "scripts/self_merge_paths.py",
    "scripts/pr_auto_merge.py",
    "install.sh",
    "scripts/install/links.sh",
    "instructions/always/20-coding-standards.md",
    "plugins/merge-guard/hooks/hooks.json",
    "plugins/secret-guard/scripts/guard.py",
    "scripts/pr_merge_guard.py",
    "scripts/release_label_guard.py",
    "scripts/merge_guard_hook.py",
    "scripts/secret_read_guard.py",
    "scripts/secret_paths.py",
    "scripts/opencode/pr-merge-guard.js",
    "scripts/opencode/secret-read-guard.js",
    "scripts/check_secret_argv.py",
]

OFF_REACH_PATHS = [
    "docs/guide.md",
    "scripts/opencode/other-plugin.js",
    "skills/tdd/SKILL.md",
    "scripts/pr_plan.py",
    "scripts/test_check_secret_argv.py",
    ".github/protected-skills.txt",
    "plugins/engineering/agents/reviewer.md",
]


def label_event(
    login: str, *, name: str = HUMAN_RELEASED, user_type: str = "User", at: str = AFTER_HEAD
) -> dict:
    return {
        "event": "labeled",
        "label": {"name": name},
        "actor": {"login": login, "type": user_type},
        "created_at": at,
    }


def maintainer_release(at: str = AFTER_HEAD) -> dict:
    return label_event(MAINTAINER, at=at)


def force_push(at: str) -> dict:
    return {"event": "head_ref_force_pushed", "actor": {"login": "someone-else"}, "created_at": at}


def gate_plan(paths: list[str], verdict: str, *, released: bool = False) -> dict:
    context = make_context(head_sha=HEAD_SHA, files=[file_entry(path) for path in paths])
    return pr_plan.plan_publish(
        {**context, "human_released": released},
        make_assessment(head_sha=HEAD_SHA, risk="high"),
        make_review(head_sha=HEAD_SHA, verdict=verdict, risk="high"),
    )


def status_of(plan: dict) -> dict:
    [action] = actions_of(plan, "set_status")
    return action


# --- Reach list --------------------------------------------------------------


@pytest.mark.parametrize("path", REACH_PATHS)
def test_each_listed_path_is_reach(path):
    decision = pr_risk.classify_pull_request(make_context(files=[file_entry(path)]))

    assert decision["reach"] is True
    assert decision["reach_paths"] == [path]


@pytest.mark.parametrize("path", OFF_REACH_PATHS)
def test_paths_off_the_list_are_not_reach(path):
    decision = pr_risk.classify_pull_request(make_context(files=[file_entry(path)]))

    assert decision["reach"] is False
    assert decision["reach_paths"] == []


def test_a_rename_out_of_a_reach_path_is_reach():
    entry = file_entry(
        "scripts/old_secret_argv.py",
        status="renamed",
        renamed_from="scripts/check_secret_argv.py",
    )

    decision = pr_risk.classify_pull_request(make_context(files=[entry]))

    assert decision["reach_paths"] == ["scripts/check_secret_argv.py"]


def test_an_unreadable_file_list_counts_as_reach():
    decision = pr_risk.classify_pull_request(make_context(files=[]))

    assert decision["reach"] is True, "a change that hides its paths must not skip the gate"


# --- Status ------------------------------------------------------------------


@pytest.mark.parametrize("verdict", ["concerns", "block"])
def test_a_gated_verdict_on_a_reach_path_is_red(verdict):
    plan = gate_plan(["docs/guide.md", "scripts/check_secret_argv.py"], verdict)

    action = status_of(plan)
    assert action["state"] == "failure"
    assert HUMAN_RELEASED in action["description"]
    assert plan["decision"]["verdict_status"] == "failure"


@pytest.mark.parametrize("verdict", ["concerns", "block"])
def test_the_maintainers_release_turns_the_gate_green(verdict):
    action = status_of(gate_plan(["install.sh"], verdict, released=True))

    assert action["state"] == "success"
    assert "Released by the maintainer" in action["description"]


def test_a_pass_on_a_reach_path_is_green():
    assert status_of(gate_plan(["install.sh"], "pass"))["state"] == "success"


def test_a_concern_off_reach_paths_stays_advisory():
    assert status_of(gate_plan(["docs/guide.md"], "concerns"))["state"] == "success"


def test_an_unavailable_review_on_a_reach_path_stays_an_error():
    review = make_review(head_sha=HEAD_SHA, status="unavailable", verdict=None, risk="high")

    plan = pr_plan.plan_publish(
        make_context(head_sha=HEAD_SHA, files=[file_entry("install.sh")]),
        make_assessment(head_sha=HEAD_SHA, risk="high"),
        review,
    )

    assert status_of(plan)["state"] == "error"


@pytest.mark.parametrize(("verdict", "released"), [("concerns", False), ("block", True)])
def test_gate_descriptions_fit_the_writer_limit(verdict, released):
    action = status_of(gate_plan(["install.sh"], verdict, released=released))

    assert len(action["description"]) <= pr_verdict_status.MAX_DESCRIPTION


# --- Actor check -------------------------------------------------------------


@pytest.mark.parametrize(
    ("events", "released"),
    [
        ([], False),
        ([maintainer_release()], True),
        ([label_event("someone-else")], False),
        ([label_event(MAINTAINER, user_type="Bot")], False),
        ([label_event("claude[bot]", user_type="Bot")], False),
        ([maintainer_release(), label_event("claude[bot]", user_type="Bot")], False),
        ([label_event("someone-else"), maintainer_release()], True),
        ([label_event(MAINTAINER, name="review:rerun")], False),
        ([{**maintainer_release(), "event": "unlabeled"}], False),
    ],
)
def test_only_the_maintainers_latest_label_event_releases(events, released):
    assert pr_release.released_by_maintainer(events, HEAD_TIME) is released


@pytest.mark.parametrize(
    ("events", "released"),
    [
        # A release given before the head commit was pushed covers an earlier head.
        ([maintainer_release(at="2026-01-01T09:00:00Z")], False),
        ([maintainer_release(at=HEAD_PUSHED_AT)], False),
        # A force push after the release brings an older commit onto the head.
        ([maintainer_release(), force_push("2026-01-01T12:00:00Z")], False),
        ([force_push("2026-01-01T10:30:00Z"), maintainer_release()], True),
    ],
)
def test_a_release_covers_only_the_head_it_was_given_for(events, released):
    assert pr_release.released_by_maintainer(events, HEAD_TIME) is released


def test_a_release_event_without_a_time_fails():
    event = maintainer_release()
    del event["created_at"]

    with pytest.raises(pr_release.FetchError, match="created_at"):
        pr_release.released_by_maintainer([event], HEAD_TIME)


def test_no_label_fetches_no_events():
    fake = publish_github(HEAD_SHA)
    fake.events[NUMBER] = [maintainer_release()]

    head = pr_release.HeadBranch(repo=REPO, ref="fix/x", sha=HEAD_SHA)

    assert pr_release.fetch_human_released(fake, REPO, NUMBER, [], head) is False
    assert f"GET {EVENTS_PATH}" not in fake.requests


def activity_github(activities: list[dict]) -> factory_github_fake.FakeGitHub:
    """The release event, and ``activities`` as pushes to the head branch, newest first."""
    fake = factory_github_fake.FakeGitHub(repo=REPO)
    fake.events[NUMBER] = [maintainer_release()]
    fake.activity = [{"ref": "refs/heads/fix/x", **activity} for activity in activities]
    return fake


def fetch_release(activities: list[dict]) -> bool:
    head = pr_release.HeadBranch(repo=REPO, ref="fix/x", sha=HEAD_SHA)
    return pr_release.fetch_human_released(
        activity_github(activities), REPO, NUMBER, [HUMAN_RELEASED], head
    )


def test_a_release_is_bound_to_the_push_time_not_the_commit_date():
    # A commit backdated to before the release, pushed after it: the
    # committer date says 09:00, the push happened at 12:00.
    assert fetch_release([{"after": HEAD_SHA, "timestamp": "2026-01-01T12:00:00Z"}]) is False
    assert fetch_release([{"after": HEAD_SHA, "timestamp": HEAD_PUSHED_AT}]) is True


def test_the_latest_push_of_the_head_commit_counts():
    activities = [
        {"after": HEAD_SHA, "timestamp": "2026-01-01T12:00:00Z"},
        {"after": "f" * 40, "timestamp": "2026-01-01T10:30:00Z"},
        {"after": HEAD_SHA, "timestamp": HEAD_PUSHED_AT},
    ]

    assert fetch_release(activities) is False


def test_the_activity_query_names_the_head_branch():
    fake = activity_github([{"after": HEAD_SHA, "timestamp": HEAD_PUSHED_AT}])
    # A later push of the same commit to another branch, after the release:
    # read without the head branch, it would be taken as the head's push.
    other = {"after": HEAD_SHA, "ref": "refs/heads/other", "timestamp": "2026-01-01T12:00:00Z"}
    fake.activity.insert(0, other)
    head = pr_release.HeadBranch(repo=REPO, ref="fix/x", sha=HEAD_SHA)

    assert pr_release.fetch_human_released(fake, REPO, NUMBER, [HUMAN_RELEASED], head) is True


@pytest.mark.parametrize(
    ("activities", "cause"),
    [
        ([], "no push of the head commit"),
        ([{"after": "f" * 40, "timestamp": HEAD_PUSHED_AT}], "no push of the head commit"),
        ([{"after": HEAD_SHA}], "without 'timestamp'"),
        ([{"after": HEAD_SHA, "timestamp": "yesterday"}], "malformed 'timestamp'"),
    ],
)
def test_a_head_without_a_readable_push_fails(activities, cause):
    with pytest.raises(pr_release.FetchError, match=cause):
        fetch_release(activities)


def test_a_head_without_a_repository_fails():
    head = pr_release.HeadBranch(repo="", ref="fix/x", sha=HEAD_SHA)

    with pytest.raises(pr_release.FetchError, match="no head repository"):
        pr_release.fetch_human_released(activity_github([]), REPO, NUMBER, [HUMAN_RELEASED], head)


def test_a_malformed_release_flag_fails_the_context_check():
    context = {**make_context(), "human_released": "yes"}

    with pytest.raises(pr_plan.ArtifactError, match="human_released"):
        pr_plan.plan_publish(context, make_assessment(), make_review())


# --- Live publish ------------------------------------------------------------


def publish_gated(
    labels: list[str], events: list[dict], *, head_pushed_at: str = HEAD_PUSHED_AT
) -> dict:
    changed_paths = ("scripts/check_secret_argv.py",)
    fake = publish_github(HEAD_SHA, HEAD_SHA, labels=tuple(labels), changed_paths=changed_paths)
    fake.events[NUMBER] = events
    fake.activity[0]["timestamp"] = head_pushed_at
    return pr_publish.publish_live(
        REPO,
        NUMBER,
        make_assessment(head_sha=HEAD_SHA, risk="high"),
        make_review(head_sha=HEAD_SHA, verdict="concerns", risk="high"),
        client=fake,
    )


def test_publish_releases_on_the_maintainers_label():
    plan = publish_gated([HUMAN_RELEASED], [maintainer_release()])

    assert status_of(plan)["state"] == "success"


def test_publish_ignores_a_label_an_agent_set():
    plan = publish_gated([HUMAN_RELEASED], [label_event("claude[bot]", user_type="Bot")])

    assert status_of(plan)["state"] == "failure"


def test_publish_ignores_a_release_for_an_earlier_head_while_the_label_stays():
    # The hold did not take the label off after the push (Actions did not
    # start, or its label write failed): the release predates the new head.
    plan = publish_gated(
        [HUMAN_RELEASED], [maintainer_release()], head_pushed_at="2026-01-01T12:00:00Z"
    )

    assert status_of(plan)["state"] == "failure"


def test_publish_ignores_an_old_event_once_the_label_is_gone():
    plan = publish_gated([], [maintainer_release()])

    assert status_of(plan)["state"] == "failure"


# --- Push --------------------------------------------------------------------


def test_a_push_takes_the_release_off():
    context = make_context(labels=["risk:high", "review:concerns", HUMAN_RELEASED])

    plan = pr_plan.plan_hold(context, "synchronize")

    [removal] = actions_of(plan, "set_labels")
    assert set(removal["remove"]) == {"review:concerns", HUMAN_RELEASED}


def test_a_label_hold_keeps_the_release():
    context = make_context(labels=["review:concerns", HUMAN_RELEASED])

    plan = pr_plan.plan_hold(context, "labeled")

    assert actions_of(plan, "set_labels") == []
