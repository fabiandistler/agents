"""The claim's pre-check (#1475): the stops it makes before the model step, and the rest."""

from __future__ import annotations

import dataclasses
from datetime import timedelta
from typing import cast

import implementer_claim
import implementer_precheck
import pr_github_client
import pytest
from pr_github_client import GitHubClient
from test_implementer_claim import (
    AHEAD_SHA,
    BRANCH,
    ISSUE,
    OLD_SHA,
    OWN_WORKFLOW_REF,
    PULLS,
    QUEUE,
    QUEUE_WORKFLOW,
    REPO,
    RUN_ID,
    FakeGitHub,
    claim,
    http_error,
    pull_request,
    working_job,
)
from test_implementer_intake_gates import EARLIER, blocker
from test_implementer_session_claim import claim_comment

OPEN_BLOCKER = {3: blocker(3, state="open", state_reason=None)}


def gate_fake(gate: str) -> FakeGitHub:
    """A ticket that stops at ``gate``, or a ready one for ``ready``."""
    if gate == "pr-exists":
        return FakeGitHub(pulls=[pull_request(body=f"Closes #{ISSUE}")])
    if gate == "no-contract":
        return FakeGitHub(issue_author_association="NONE")
    if gate == "blocked":
        return FakeGitHub(issue_body="Blocked by #3", blocker_issues=OPEN_BLOCKER)
    if gate == "at-capacity":
        return FakeGitHub(jobs={RUN_ID: [working_job()], 4999: [working_job(EARLIER)]})
    if gate == "held-by-session":
        session = [claim_comment(timedelta(hours=1))]
        return FakeGitHub(branch_sha=OLD_SHA, ahead_by=0, issue_comments=session)
    if gate == "needs-human":
        return FakeGitHub(branch_sha=AHEAD_SHA, ahead_by=2)
    return FakeGitHub()


def precheck(
    fake: FakeGitHub, queue_workflow: str | None = QUEUE_WORKFLOW
) -> implementer_claim.ClaimOutcome | None:
    return implementer_precheck.precheck(
        cast(GitHubClient, fake), REPO, ISSUE, RUN_ID, queue_workflow=queue_workflow
    )


# The stop decision per gate, through the intake seam.


@pytest.mark.parametrize(
    ("gate", "stop"),
    [
        ("pr-exists", implementer_claim.ClaimOutcome("pr-exists", BRANCH, 7)),
        ("blocked", implementer_claim.ClaimOutcome("blocked", BRANCH, blockers=(3,))),
        ("at-capacity", implementer_claim.ClaimOutcome("at-capacity", BRANCH)),
    ],
)
def test_each_gate_stops_before_the_model_without_writes(gate, stop):
    fake = gate_fake(gate)
    assert precheck(fake) == stop
    # A ticket is parked only in a queue that is active.
    assert (QUEUE in fake.reads) == (gate != "pr-exists")
    assert fake.writes == []


def test_a_fresh_session_claim_on_an_empty_branch_stops_before_the_model():
    fake = gate_fake("held-by-session")
    assert precheck(fake) == implementer_claim.ClaimOutcome("held-by-session", BRANCH)
    assert precheck(fake, queue_workflow=None) == implementer_claim.ClaimOutcome(
        "held-by-session", BRANCH
    )
    assert fake.writes == []


@pytest.mark.parametrize("gate", ["ready", "no-contract", "needs-human"])
def test_a_ready_ticket_and_the_stops_that_write_go_on_to_the_claim(gate):
    # No contract: the claim comments and frees the label; needs-human hands to a person.
    fake = gate_fake(gate)
    assert precheck(fake) is None
    assert QUEUE not in fake.reads, "a run that parks nothing does not read the queue"
    assert fake.writes == []


@pytest.mark.parametrize("gate", ["pr-exists", "blocked", "at-capacity", "held-by-session"])
def test_a_stop_has_the_outcome_the_claim_would_give(gate):
    stop = precheck(gate_fake(gate))
    assert stop == dataclasses.replace(claim(gate_fake(gate)), contract=None)


@pytest.mark.parametrize("gate", ["blocked", "at-capacity", "pr-exists"])
def test_without_a_queue_only_a_pull_request_stops_before_the_model(gate):
    # The claim frees the label of a blocked or at-capacity ticket without a queue.
    fake = gate_fake(gate)
    stop = precheck(fake, queue_workflow=None)
    assert (stop.outcome if stop else None) == ("pr-exists" if gate == "pr-exists" else None)
    assert QUEUE not in fake.reads, "a run that parks nothing does not read the queue"


@pytest.mark.parametrize("gate", ["blocked", "at-capacity"])
def test_an_inactive_queue_fails_as_in_the_claim(gate):
    fake = dataclasses.replace(gate_fake(gate), queue_state="disabled_inactivity")
    with pytest.raises(pr_github_client.FetchError, match="disabled_inactivity"):
        precheck(fake)


# The command line: the step output, the run summary and the RUN FAILED line.


def run_cli(monkeypatch, tmp_path, capsys, fake, queue_workflow=QUEUE_WORKFLOW):
    monkeypatch.setattr(implementer_precheck, "GitHubClient", lambda token: fake)
    monkeypatch.setenv("GITHUB_TOKEN", "job-token")
    monkeypatch.setenv("GITHUB_RUN_ID", str(RUN_ID))
    monkeypatch.setenv("GITHUB_WORKFLOW_REF", OWN_WORKFLOW_REF)
    summary = tmp_path / "run-summary.md"
    code = implementer_precheck.main(
        [
            *("--repo", REPO, "--issue", str(ISSUE), "--summary", str(summary)),
            *("--queue-workflow", queue_workflow),
        ]
    )
    return code, capsys.readouterr().out, summary


@pytest.mark.parametrize(
    ("gate", "outcome_line"),
    [
        ("pr-exists", "Ergebnis: pr-exists"),
        ("blocked", "Ergebnis: blocked (Blocker: #3)"),
        ("at-capacity", "Ergebnis: at-capacity"),
        ("held-by-session", "Ergebnis: held-by-session"),
    ],
)
def test_cli_stop_writes_the_step_output_and_the_run_summary(
    monkeypatch, tmp_path, capsys, gate, outcome_line
):
    code, out, summary = run_cli(monkeypatch, tmp_path, capsys, gate_fake(gate))
    assert code == implementer_precheck.EXIT_OK
    assert out == f"stop={gate}\n"
    lines = summary.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3, "the prompt's 3-line summary: issue, outcome, PR"
    assert lines[0].startswith(f"Issue #{ISSUE}")
    assert lines[1] == outcome_line
    assert lines[2] == ("PR: #7" if gate == "pr-exists" else "PR: keiner")
    assert not lines[0].startswith("RUN FAILED"), "a stop is no failed run"


@pytest.mark.parametrize(("gate", "queue"), [("ready", QUEUE_WORKFLOW), ("blocked", "")])
def test_cli_go_on_writes_an_empty_stop_and_no_summary(monkeypatch, tmp_path, capsys, gate, queue):
    code, out, summary = run_cli(monkeypatch, tmp_path, capsys, gate_fake(gate), queue)
    assert (code, out) == (implementer_precheck.EXIT_OK, "stop=\n")
    assert not summary.exists(), "the model writes the summary of a run that goes on"


def test_cli_failure_writes_the_line_that_turns_the_run_red(monkeypatch, tmp_path, capsys):
    fake = FakeGitHub(errors={("GET", PULLS): http_error(502, PULLS)})
    code, out, summary = run_cli(monkeypatch, tmp_path, capsys, fake)
    assert code == implementer_precheck.EXIT_FAILED
    assert out == ""
    assert summary.read_text(encoding="utf-8") == (
        f"RUN FAILED: claim pre-check (GitHub API returned 502 for {PULLS})\n"
    )
