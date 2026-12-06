"""Guardrails for the review-retry sweep's workflows (ADR-0029).

review-retry.yml starts the sweep hourly, when a pr-review run completes and on
a manual run. The reusable factory-review-retry.yml sweeps at once; when a
reset lies ahead, one waiter sleeps until it is due and the sweep runs again.
The tests pin the triggers, the concurrency that keeps one waiter without ever
cancelling a writing sweep, a wait that fits one job, and the input that turns
the waiter off for a repository that pays for runner minutes.
"""

from __future__ import annotations

from datetime import timedelta

import review_retry
from agent_run_workflow_testkit import WORKFLOWS, single_job, workflow
from factory_handoff import REVIEW_RETRY_WORKFLOW, REVIEW_WORKFLOW

CALLER = WORKFLOWS / REVIEW_RETRY_WORKFLOW
FACTORY = WORKFLOWS / "factory-review-retry.yml"
# "Each job in a workflow can run for up to 6 hours" on GitHub-hosted runners
# (docs.github.com, Actions limits, checked 2026-12-06).
JOB_LIMIT_MINUTES = 360
WAIT_OUTPUT = "${{ needs.sweep.outputs.wait_seconds }}"


def jobs() -> dict:
    return workflow(FACTORY)["jobs"]


def test_a_completed_review_starts_the_sweep_beside_the_clock():
    triggers = workflow(CALLER)[True]  # PyYAML reads the bare `on` key as boolean True.
    assert set(triggers) == {"schedule", "workflow_run", "workflow_dispatch"}
    assert triggers["workflow_run"] == {
        "workflows": [workflow(WORKFLOWS / REVIEW_WORKFLOW)["name"]],
        "types": ["completed"],
    }
    assert triggers["schedule"], "the clock stays, for resets no waiter covers"
    assert triggers["workflow_dispatch"]["inputs"]["dry_run"]["default"] is True
    # Only a manual run may be dry: the clock and a completed review write.
    dry_run = single_job(CALLER)["with"]["dry_run"]
    assert dry_run == "${{ github.event_name == 'workflow_dispatch' && inputs.dry_run }}"
    # agents' runner minutes are free, so its own caller keeps the waiter.
    assert set(single_job(CALLER)["with"]) == {"dry_run"}


def test_the_sweep_runs_no_model_and_reads_no_payload_of_the_review_run():
    for path in (CALLER, FACTORY):
        text = path.read_text(encoding="utf-8")
        assert "github.event.workflow_run" not in text, path.name
        assert "claude-code-action" not in text and "CLAUDE_CODE_OAUTH_TOKEN" not in text


def test_a_waiter_replaces_the_last_one_but_never_cancels_a_writing_sweep():
    assert "concurrency" not in workflow(FACTORY), "a run-wide group would hold sweeps for a wait"
    sweep, waiter, at_reset = (jobs()[name] for name in ("sweep", "wait", "sweep-at-reset"))
    # A dry run writes nothing, so it never takes a writing sweep's place in the queue.
    assert sweep["concurrency"] == {
        "group": "${{ inputs.dry_run && 'review-retry-dry-run' || 'review-retry' }}",
        "cancel-in-progress": False,
    }
    assert at_reset["concurrency"] == {"group": "review-retry", "cancel-in-progress": False}
    # cancel-in-progress cancels only a sleep: the waiter's sweep is the next job.
    assert waiter["concurrency"] == {"group": "review-retry-wait", "cancel-in-progress": True}
    assert waiter["permissions"] == {}
    (sleep,) = waiter["steps"]
    assert sleep["env"] == {"WAIT_SECONDS": WAIT_OUTPUT}
    assert 'sleep "$WAIT_SECONDS"' in sleep["run"]


def test_only_a_writing_sweep_that_named_a_wait_starts_the_waiter():
    sweep, waiter, at_reset = (jobs()[name] for name in ("sweep", "wait", "sweep-at-reset"))
    (step,) = [step for step in sweep["steps"] if step.get("id") == "sweep"]
    assert ".wait_seconds" in step["run"] and "$GITHUB_OUTPUT" in step["run"]
    assert sweep["outputs"] == {"wait_seconds": "${{ steps.sweep.outputs.wait_seconds }}"}
    assert (waiter["needs"], waiter["if"]) == (
        "sweep",
        "needs.sweep.outputs.wait_seconds != '' && !inputs.dry_run && inputs.wait_for_reset",
    )
    assert at_reset["needs"] == "wait"
    assert at_reset["permissions"] == sweep["permissions"]
    assert 'review_retry.py" --repo "$GITHUB_REPOSITORY" --write' in at_reset["steps"][-1]["run"]


def test_a_caller_can_turn_off_the_waiter_and_its_sweep():
    inputs = workflow(FACTORY)[True]["workflow_call"]["inputs"]
    spec = inputs["wait_for_reset"]
    assert (spec["type"], spec["required"], spec["default"]) == ("boolean", False, True)
    waiter, at_reset = jobs()["wait"], jobs()["sweep-at-reset"]
    assert waiter["if"].endswith(" && inputs.wait_for_reset")
    # "If a job fails or is skipped, all jobs that need it are skipped unless the
    # jobs use a conditional expression that causes the job to continue"
    # (docs.github.com, jobs.<job_id>.needs, checked 2026-12-06): no `if` keeps the skip.
    assert at_reset["needs"] == "wait" and "if" not in at_reset
    after_wait = [name for name, job in jobs().items() if job.get("needs") in ("wait", ["wait"])]
    assert after_wait == ["sweep-at-reset"]


def test_the_longest_wait_fits_one_job_on_a_github_hosted_runner():
    longest = review_retry.MAX_WAIT // timedelta(minutes=1)

    assert longest < jobs()["wait"]["timeout-minutes"] < JOB_LIMIT_MINUTES
