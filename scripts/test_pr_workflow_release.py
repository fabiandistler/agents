"""Structure tests for the release job of the PR review workflow (ADR-0032).

A person's `human:released` runs the model-free release instead of a review
(test_pr_review_release.py). Concurrency: each label has its own run-wide
group (test_pr_workflow.py), so a release run neither cancels nor is cancelled
by the review of the head; a second release label replaces the first run.
"""

from __future__ import annotations

import pytest
from pr_labels import HUMAN_RELEASED
from pr_workflow_testkit import (
    MODEL_KEY,
    job_env,
    job_named,
    load_workflow_text,
    needs_of,
    normalize,
    parse_workflow,
    run_containing,
)


@pytest.fixture(scope="module")
def release_job() -> dict:
    return job_named(parse_workflow(load_workflow_text()), "release")


def test_only_a_persons_release_label_starts_the_job(release_job):
    # Never on a manual run (no `labeled` action), so its write needs no dry-run guard.
    assert normalize(release_job.get("if")) == (
        "github.event.action == 'labeled' && "
        f"github.event.label.name == '{HUMAN_RELEASED}' && github.event.sender.type != 'Bot'"
    )
    assert needs_of(release_job) == set()
    assert "concurrency" not in release_job, "a group of its own could cancel a review"


def test_the_release_reads_as_assess_does_and_writes_only_statuses(release_job):
    assert release_job.get("permissions") == {
        "contents": "read",
        "pull-requests": "read",
        "issues": "read",
        "statuses": "write",
    }
    env = job_env({"jobs": {"release": release_job}}, "release")
    assert env.get("GITHUB_TOKEN") == "${{ secrets.GITHUB_TOKEN }}"
    assert MODEL_KEY not in env and "PR_AUTO_MERGE" not in env


def test_the_release_runs_the_review_free_publisher(release_job):
    command = run_containing(release_job, "scripts/pr_publish.py")
    assert normalize(command.replace("\\\n", " ")) == (
        'python3 "$RUNNER_TEMP/factory/scripts/pr_publish.py" --release --live '
        '--repo "${{ github.repository }}" --pr "$PR" --status-url "$RUN_URL" --write'
    )
