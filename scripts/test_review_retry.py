"""Tests for scripts/review_retry.py: what the sweep re-runs, its cap and its writes (ADR-0029)."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
import review_retry
from factory_github_fake import FakeGitHub
from factory_handoff import (
    REVIEW_LIMIT,
    REVIEW_RETRY,
    REVIEW_STICKY,
    WORKFLOW_BOT_LOGIN,
    format_marker,
)
from pr_github_client import FetchError, Response

REPO = "fabiandistler/agents"
HEAD, OTHER = "a" * 40, "b" * 40
NOW = datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc)
PAST, FUTURE, NOW_MINUTE = "2026-12-05T14:59Z", "2026-12-05T19:50Z", "2026-12-05T15:00Z"
STICKY = format_marker(REVIEW_STICKY)
COMMENTS = f"/repos/{REPO}/issues/1/comments"
DISPATCH = f"/repos/{REPO}/actions/workflows/pr-review.yml/dispatches"


def pull(number=1, head=HEAD, draft=False, repo=REPO, label="review:unavailable") -> dict:
    head_payload = {"sha": head, "repo": {"full_name": repo}}
    return {"number": number, "draft": draft, "labels": [{"name": label}], "head": head_payload}


def comment(body: str, author: str = WORKFLOW_BOT_LOGIN) -> dict:
    return {"id": 7, "body": body, "author": author, "author_association": "NONE"}


def sticky(head=HEAD, limit="5-hour", resets=PAST, author=WORKFLOW_BOT_LOGIN) -> dict:
    marker = format_marker(REVIEW_LIMIT, head=head, limit=limit, resets=resets)
    return comment(f"{STICKY}\nReview unavailable.\n{marker}", author)


def retried(head=HEAD) -> dict:
    return comment(format_marker(REVIEW_RETRY, head=head))


def choose(pull_payload: dict, comments: list[dict]) -> review_retry.Choice:
    return review_retry.choose(pull_payload, comments, REPO, NOW)


def test_a_head_whose_reset_is_a_minute_past_is_retried():
    choice = choose(pull(), [sticky(), retried(OTHER)])

    assert (choice.action, choice.reason) == ("retry", f"the 5-hour limit reset at {PAST}")


TWO = sticky()["body"] + "\n" + sticky(limit="weekly")["body"]
MALFORMED = comment(f"{STICKY}\n<!-- review-limit head:{HEAD} limit:5-hour -->")
SKIPS = {
    "draft": (pull(draft=True), [sticky()], "the pull request is a draft"),
    "fork": (pull(repo="someone/agents"), [sticky()], "the head branch is in another repository"),
    "no-comment": (pull(), [], "no review comment by the workflow bot"),
    "quoted": (pull(), [sticky(author="someone")], "no review comment by the workflow bot"),
    "other-cause": (pull(), [comment(STICKY)], "the review names no usage limit"),
    "malformed": (pull(), [MALFORMED], "the usage-limit marker is malformed"),
    "two-markers": (pull(), [comment(TWO)], "the review comment holds 2 usage-limit markers"),
    "head-changed": (pull(head=OTHER), [sticky()], "the review was for another head"),
    "retried": (pull(), [sticky(), retried()], "this head was already re-run once"),
    "unknown": (pull(), [sticky(limit="weekly", resets="unknown")], "the reset time is unknown"),
    "reset-ahead": (pull(), [sticky(resets=FUTURE)], "the retry waits until 2026-12-05T19:51Z"),
    "reset-now": (pull(), [sticky(resets=NOW_MINUTE)], "the retry waits until 2026-12-05T15:01Z"),
}


@pytest.mark.parametrize(("pull_payload", "comments", "reason"), SKIPS.values(), ids=SKIPS.keys())
def test_anything_unclear_is_skipped_with_its_reason(pull_payload, comments, reason):
    choice = choose(pull_payload, comments)

    assert (choice.action, choice.reason) == ("skip", reason)


def test_a_sweep_retries_at_most_three_earliest_reset_first():
    resets = {1: "14:40", 2: "14:10", 3: "14:30", 4: "14:20", 5: "14:00"}
    choices = [choose(pull(n), [sticky(resets=f"2026-12-05T{t}Z")]) for n, t in resets.items()]

    capped = review_retry.cap(choices)

    assert [choice.pr for choice in capped if choice.action == "retry"] == [5, 2, 4]
    over = [(choice.pr, choice.reason) for choice in capped if choice.action == "skip"]
    assert over == [(pr, "over the cap of 3 retries per sweep") for pr in (3, 1)]


def waits(*resets: str) -> int | None:
    choices = [choose(pull(n), [sticky(resets=r)]) for n, r in enumerate(resets, start=1)]
    return review_retry.wait_seconds(choices, NOW)


def test_the_wait_runs_until_the_earliest_reset_ahead_is_a_minute_past():
    # 16:00 is due at 16:01, 61 minutes after NOW; a due retry is no wait.
    assert waits(FUTURE, "2026-12-05T16:00Z", PAST) == 61 * 60


@pytest.mark.parametrize(
    ("resets", "seconds"),
    [
        pytest.param(["2026-12-05T20:39Z"], 340 * 60, id="due-in-5h40m-fits-the-job"),
        pytest.param(["2026-12-05T20:40Z"], None, id="later-is-left-to-the-clock"),
        pytest.param([PAST], None, id="nothing-ahead"),
        pytest.param([], None, id="nothing-unavailable"),
    ],
)
def test_a_wait_must_fit_one_job_on_a_github_hosted_runner(resets, seconds):
    assert waits(*resets) == seconds


def unavailable_review(failing: str = "", resets: str = PAST) -> FakeGitHub:
    """One unavailable and one passed pull request on ``main``; the write ``failing`` gets a 403."""
    fake = FakeGitHub(repo=REPO, refs={"main": HEAD}, login=WORKFLOW_BOT_LOGIN)
    for number, label in ((1, "review:unavailable"), (2, "review:pass")):
        fake.add_issue(number, (label,))
        fake.pulls[number] = {**pull(number, label=label), "state": "open"}
    fake.add_comment(1, {**sticky(resets=resets), "user": {"login": WORKFLOW_BOT_LOGIN}})
    if failing:
        fake.failures[f"POST {failing}"] = FetchError(
            f"GitHub API returned 403 for POST {failing}", status=403
        )
    return fake


def test_a_retry_posts_its_marker_before_the_dispatch():
    fake = unavailable_review()

    assert review_retry.main(["--repo", REPO, "--write"], client=fake, now=NOW) == 0

    assert fake.writes() == [f"POST {COMMENTS}", f"POST {DISPATCH}"]
    assert fake.comments[1][-1]["body"].startswith(format_marker(REVIEW_RETRY, head=HEAD))
    assert fake.dispatches == [
        {"workflow": "pr-review.yml", "ref": "main", "inputs": {"pr": "1", "dry_run": "false"}}
    ]


def test_a_dry_run_only_plans(capsys):
    fake = unavailable_review()

    assert review_retry.main(["--repo", REPO], client=fake, now=NOW) == 0

    output = json.loads(capsys.readouterr().out)
    assert [(entry["pr"], entry["action"]) for entry in output["pull_requests"]] == [(1, "retry")]
    assert output["wait_seconds"] is None
    assert fake.writes() == []


def test_a_sweep_names_the_wait_for_a_reset_ahead(capsys):
    fake = unavailable_review(resets=FUTURE)

    assert review_retry.main(["--repo", REPO, "--write"], client=fake, now=NOW) == 0

    output = json.loads(capsys.readouterr().out)
    assert output["wait_seconds"] == (4 * 60 + 51) * 60
    assert fake.writes() == []


@pytest.mark.parametrize(
    ("failing", "paths"), [(COMMENTS, [COMMENTS]), (DISPATCH, [COMMENTS, DISPATCH])]
)
def test_a_failed_write_fails_the_sweep_and_never_doubles_a_run(
    capsys, assert_exit_cause, failing, paths
):
    fake = unavailable_review(failing)

    code = review_retry.main(["--repo", REPO, "--write"], client=fake, now=NOW)

    _, stderr = assert_exit_cause(code, review_retry.EXIT_FAILED)
    assert "403" in stderr
    assert fake.writes() == [f"POST {path}" for path in paths]


@pytest.mark.parametrize("repository", [{}, {"default_branch": None}, {"default_branch": ""}])
def test_a_missing_default_branch_fails_the_sweep_without_a_write(
    capsys, assert_exit_cause, monkeypatch, repository
):
    fake = unavailable_review()
    serve = fake.get

    def get_repository_payload(path, params=None, accept=None):
        if path == f"/repos/{REPO}":
            fake.requests.append(f"GET {path}")
            payload = {"full_name": REPO, **repository}
            return Response(status=200, body=json.dumps(payload).encode("utf-8"))
        return serve(path, params, accept)

    monkeypatch.setattr(fake, "get", get_repository_payload)

    code = review_retry.main(["--repo", REPO, "--write"], client=fake, now=NOW)

    _, stderr = assert_exit_cause(code, review_retry.EXIT_FAILED)
    assert "malformed repository" in stderr
    assert fake.writes() == [], "no marker and no dispatch to a branch named 'None'"


def test_a_bad_repository_is_a_usage_error(assert_exit_cause):
    with pytest.raises(SystemExit) as stopped:
        review_retry.main(["--repo", "not-a-repo"])

    assert_exit_cause(stopped.value.code, review_retry.EXIT_USAGE)
