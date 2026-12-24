"""Guardrails for the job that pins a released audit finding (ADR-0020, #1606).

An audit finding's body is the implementer's contract only while it matches the
hash the workflow bot posted after a person released it. implementer.yml's
model-free `pin-release` job posts that hash with audit_release_pin.py, so it
must end before the called implementer reads the issue, and it must not hold
back any other issue.
"""

from __future__ import annotations

import subprocess

import audit_release_pin
import implementer_setup
import pytest
from agent_run_workflow_testkit import (
    IMPLEMENTER,
    REPO_ROOT,
    checkouts,
    named_step,
    step_path,
    workflow,
)
from factory_handoff import READY_FOR_AGENT
from implementer_contract import AUDIT_FINDING

PIN_RELEASE = "pin-release"


def job(name: str) -> dict:
    return workflow(IMPLEMENTER)["jobs"][name]


def clauses(condition: str, operator: str) -> list[str]:
    return [clause.strip() for clause in condition.split(operator)]


def test_only_a_persons_release_of_an_audit_finding_is_pinned():
    # The script checks the author, the state and the write access itself; this
    # filter keeps every other label event from taking a runner.
    assert clauses(job(PIN_RELEASE)["if"], "&&") == [
        f"github.event.label.name == '{READY_FOR_AGENT}'",
        "github.event.sender.type != 'Bot'",
        "github.event.issue.state == 'open'",
        f"contains(github.event.issue.labels.*.name, '{AUDIT_FINDING}')",
    ]


def test_the_implementer_waits_for_the_pin_and_stops_only_when_it_failed():
    implement = job(implementer_setup.IMPLEMENT_JOB)
    assert implement["needs"] == PIN_RELEASE
    not_cancelled, pinned_or_skipped = clauses(implement["if"], "&&")
    # Without a status function GitHub adds success(), which a skipped pin fails.
    # The called workflow's jobs need none: GitHub runs them once this job runs,
    # which its docs do not say (measured on 2026-12-24, run 51568702633).
    assert not_cancelled == "!cancelled()"
    assert clauses(pinned_or_skipped.strip("()"), "||") == [
        f"needs.{PIN_RELEASE}.result == '{result}'" for result in ("success", "skipped")
    ]


def test_the_pin_job_writes_only_issues_and_runs_no_model():
    pin = job(PIN_RELEASE)
    assert pin["permissions"] == {"contents": "read", "issues": "write"}
    assert pin["timeout-minutes"] <= 5
    (checkout,) = checkouts(pin)
    assert checkout["with"] == {"persist-credentials": False}
    uses = [step["uses"].split("@")[0] for step in pin["steps"] if "uses" in step]
    assert uses == ["actions/checkout", "actions/setup-python"]


@pytest.mark.parametrize(
    ("issue", "exit_code", "message"),
    [
        ("1579", audit_release_pin.EXIT_FAILED, "GITHUB_TOKEN is not set"),
        ("", audit_release_pin.EXIT_USAGE, "--issue"),
    ],
)
def test_the_script_accepts_the_pin_steps_command_line(tmp_path, issue, exit_code, message):
    """Run the step against this checkout; without a token it stops before any call."""
    step = named_step(job(PIN_RELEASE), "Pin the released text")
    assert step["env"] == {
        "GITHUB_TOKEN": "${{ github.token }}",
        "REPO": "${{ github.repository }}",
        "ISSUE": "${{ github.event.issue.number }}",
    }
    done = subprocess.run(  # noqa: S603 -- runs the workflow's own step.
        ["bash", "-e", "-c", step["run"]],  # noqa: S607 -- bash from PATH.
        cwd=REPO_ROOT,
        env={
            "GITHUB_TOKEN": "",
            "REPO": "owner/repo",
            "ISSUE": issue,
            "PATH": step_path(),
            "HOME": str(tmp_path),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == exit_code, done.stderr
    assert message in done.stderr
