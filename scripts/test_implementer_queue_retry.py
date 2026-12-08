"""The implementer queue retries a run the usage limit failed, once, after the window (ADR-0035).

A sibling of test_implementer_queue.py, which holds the fake and is near the
20,000-byte file cap.
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field
from typing import cast

import implementer_queue
import pr_github_client
import pytest
from implementer_setup import DEFAULT_SETUP
from pr_github_client import GitHubClient
from test_implementer_claim import http_error, json_response
from test_implementer_queue import REPO, QueueFake, dispatched_issue, run, waiting

FAILED_AT = "2026-12-06T19:50:00Z"
ENDED = datetime.datetime(2026, 12, 6, 19, 50, tzinfo=datetime.timezone.utc)
AFTER_WINDOW = ENDED + datetime.timedelta(hours=5)
INSIDE_WINDOW = AFTER_WINDOW - datetime.timedelta(minutes=1)
LIMIT_LINE = "RUN FAILED: Claude API rate limit (HTTP 429)"
JOB_ID = 77


def failed_run(issue: int, run_id: int, conclusion: str = "failure") -> dict:
    return {**run(issue, conclusion=conclusion), "id": run_id, "updated_at": FAILED_AT}


def annotation(message: str) -> dict:
    return {"annotation_level": "failure", "message": message}


@dataclass
class RetryFake(QueueFake):
    """QueueFake plus a failed run's jobs and its failed job's check annotations."""

    annotations: dict[int, list[dict]] = field(default_factory=dict)

    def get(
        self, path: str, params: dict | None = None, accept: str | None = None
    ) -> pr_github_client.Response:
        jobs = re.fullmatch(rf"/repos/{REPO}/actions/runs/(\d+)/attempts/1/jobs", path)
        notes = re.fullmatch(rf"/repos/{REPO}/check-runs/(\d+)/annotations", path)
        if (jobs or notes) and ("GET", path) in self.errors:
            raise self.errors[("GET", path)]
        if jobs is not None:
            self.reads.append(path)
            job = {"id": int(jobs[1]) + JOB_ID, "name": "implement / implement"}
            job.update(conclusion="failure", steps=[{"name": "Report", "conclusion": "failure"}])
            return json_response({"total_count": 1, "jobs": [job]})
        if notes is not None:
            self.reads.append(path)
            later_page = (params or {}).get("page", 1) != 1
            run_id = int(notes[1]) - JOB_ID
            return json_response([] if later_page else self.annotations.get(run_id, []))
        return super().get(path, params, accept)


def retry_fake(*runs: dict, message: str = LIMIT_LINE) -> RetryFake:
    base = waiting(12, 13)
    fake = RetryFake(issues=base.issues, labelled=base.labelled, runs=list(runs))
    fake.annotations = {r["id"]: [annotation(message)] for r in runs if "id" in r}
    return fake


def start(fake: QueueFake, now: datetime.datetime) -> implementer_queue.QueueOutcome:
    return implementer_queue.start_next(
        cast(GitHubClient, fake), REPO, DEFAULT_SETUP, dry_run=False, now=now
    )


def test_a_usage_limit_failure_is_dispatched_again_after_the_window():
    fake = retry_fake(failed_run(12, 900), run(12))
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 12
    assert outcome.skipped == []


def test_a_usage_limit_failure_waits_inside_the_window():
    fake = retry_fake(failed_run(12, 900))
    outcome = start(fake, INSIDE_WINDOW)
    assert dispatched_issue(fake) == 13
    assert outcome.skipped == [implementer_queue.Skip(12, "usage-limit")]


def test_a_second_failure_after_the_retry_waits_for_a_person():
    """The retry is the newer run: once it fails too, the issue's retry is spent."""
    fake = retry_fake(failed_run(12, 901), failed_run(12, 900))
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 13
    assert outcome.skipped == [implementer_queue.Skip(12, "run-failed")]
    assert not [path for path in fake.reads if "/check-runs/" in path], "no read for a spent retry"


@pytest.mark.parametrize("between", ["skipped", "success"], ids=["skipped", "at-capacity"])
def test_a_failed_retry_is_spent_across_a_skipped_or_successful_run(between):
    """Another label's skipped run or an at-capacity stop between the two failures."""
    fake = retry_fake(failed_run(12, 901), run(12, conclusion=between), failed_run(12, 900))
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 13
    assert outcome.skipped == [implementer_queue.Skip(12, "run-failed")]


@pytest.mark.parametrize("earlier", ["cancelled", "timed_out"])
def test_an_earlier_cancelled_or_timed_out_run_does_not_spend_the_retry(earlier):
    """A run the concurrency group replaced or a person cancelled is no failed retry."""
    fake = retry_fake(failed_run(12, 901), run(12, conclusion=earlier))
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 12
    assert outcome.skipped == []


@pytest.mark.parametrize("status", [403, 404])
def test_an_unreadable_jobs_list_counts_as_run_failed_and_the_queue_goes_on(status):
    fake = retry_fake(failed_run(12, 900))
    fake.errors[("GET", f"/repos/{REPO}/actions/runs/900/attempts/1/jobs")] = http_error(
        status, "jobs"
    )
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 13
    assert outcome.skipped == [implementer_queue.Skip(12, "run-failed")]


def test_missing_annotations_count_as_run_failed():
    fake = retry_fake(failed_run(12, 900))
    fake.errors[("GET", f"/repos/{REPO}/check-runs/{900 + JOB_ID}/annotations")] = http_error(
        404, "annotations"
    )
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 13
    assert outcome.skipped == [implementer_queue.Skip(12, "run-failed")]


@pytest.mark.parametrize(
    "message",
    [
        "RUN FAILED: Claude API overloaded (HTTP 529)",
        "RUN FAILED: Claude reached its turn limit",
        "Process completed with exit code 1.",
    ],
    ids=["overloaded", "turn-limit", "other-error"],
)
def test_a_failure_for_any_other_reason_still_waits_for_a_person(message):
    fake = retry_fake(failed_run(12, 900), message=message)
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 13
    assert outcome.skipped == [implementer_queue.Skip(12, "run-failed")]


@pytest.mark.parametrize("conclusion", ["cancelled", "timed_out"])
def test_a_cancelled_or_timed_out_run_is_not_retried(conclusion):
    fake = retry_fake(failed_run(12, 900, conclusion))
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 13
    assert outcome.skipped == [implementer_queue.Skip(12, "run-failed")]


def test_unreadable_annotations_count_as_run_failed():
    """A caller that does not grant `checks: read` gets 403, and the issue waits as before."""
    fake = retry_fake(failed_run(12, 900))
    fake.errors[("GET", f"/repos/{REPO}/check-runs/{900 + JOB_ID}/annotations")] = http_error(
        403, "annotations"
    )
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 13
    assert outcome.skipped == [implementer_queue.Skip(12, "run-failed")]


def test_the_1232_case_a_limit_failure_with_an_empty_branch_is_dispatched():
    fake = retry_fake(failed_run(12, 900))
    fake.branches = {12}
    fake.ahead = {12: 0}
    start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 12
