"""A failed implementer run whose job GitHub never started is no attempt (#1459).

A sibling of test_implementer_queue_retry.py, whose fake and helpers it reuses.
"""

from __future__ import annotations

import implementer_queue
import pytest
from test_implementer_claim import http_error
from test_implementer_queue import REPO, dispatched_issue, run
from test_implementer_queue_retry import (
    AFTER_WINDOW,
    INSIDE_WINDOW,
    JOB_ID,
    LIMIT_LINE,
    annotation,
    failed_run,
    retry_fake,
    start,
)

BILLING_LINE = (
    "The job was not started because recent account payments have failed or your spending"
    " limit needs to be increased. Please check the 'Billing & plans' section in your settings"
)


def test_a_run_that_never_started_and_no_earlier_run_is_dispatched():
    fake = retry_fake(failed_run(12, 900), message=BILLING_LINE)
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 12
    assert outcome.skipped == []


def test_a_run_that_never_started_before_a_success_is_dispatched():
    fake = retry_fake(failed_run(12, 901), run(12), message=BILLING_LINE)
    start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 12


def test_a_run_that_never_started_after_a_started_failure_stays_run_failed():
    fake = retry_fake(failed_run(12, 901), failed_run(12, 900))
    fake.annotations[901] = [annotation(BILLING_LINE)]
    fake.annotations[900] = [annotation("Process completed with exit code 1.")]
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 13
    assert outcome.skipped == [implementer_queue.Skip(12, "run-failed")]


def test_a_run_that_never_started_after_a_usage_limit_failure_keeps_the_window():
    fake = retry_fake(failed_run(12, 901), failed_run(12, 900))
    fake.annotations[901] = [annotation(BILLING_LINE)]
    outcome = start(fake, INSIDE_WINDOW)
    assert outcome.skipped == [implementer_queue.Skip(12, "usage-limit")]


def test_a_run_that_never_started_does_not_spend_the_usage_limit_retry():
    """The usage-limit failure is newest; the earlier failure never started."""
    fake = retry_fake(failed_run(12, 901), failed_run(12, 900))
    fake.annotations[900] = [annotation(BILLING_LINE)]
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 12
    assert outcome.skipped == []


@pytest.mark.parametrize("status", [403, 404])
def test_an_unreadable_reason_keeps_run_failed(status):
    fake = retry_fake(failed_run(12, 900), message=BILLING_LINE)
    fake.errors[("GET", f"/repos/{REPO}/check-runs/{900 + JOB_ID}/annotations")] = http_error(
        status, "annotations"
    )
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 13
    assert outcome.skipped == [implementer_queue.Skip(12, "run-failed")]


def test_an_unreadable_earlier_reason_spends_the_usage_limit_retry():
    fake = retry_fake(failed_run(12, 901), failed_run(12, 900), message=LIMIT_LINE)
    fake.annotations[900] = [annotation(BILLING_LINE)]
    fake.errors[("GET", f"/repos/{REPO}/actions/runs/900/attempts/1/jobs")] = http_error(
        403, "jobs"
    )
    outcome = start(fake, AFTER_WINDOW)
    assert outcome.skipped == [implementer_queue.Skip(12, "run-failed")]


def test_a_configuration_error_without_the_not_started_line_stays_run_failed():
    """A job that never got a runner for another reason carries a different annotation."""
    message = "The workflow is not valid. Error calling workflow: requested 'checks: read'"
    fake = retry_fake(failed_run(12, 900), message=message)
    outcome = start(fake, AFTER_WINDOW)
    assert dispatched_issue(fake) == 13
    assert outcome.skipped == [implementer_queue.Skip(12, "run-failed")]
