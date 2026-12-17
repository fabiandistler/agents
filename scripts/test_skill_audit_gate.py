"""Tests for scripts/skill_audit_gate.py: one audit per half-month, manual runs always."""

import datetime
import subprocess
import sys
from pathlib import Path

import pytest
import skill_audit_gate
from factory_github_fake import FakeGitHub
from pr_github_client import FetchError

SCRIPT = Path(__file__).resolve().parent / "skill_audit_gate.py"
REPO = "fabiandistler/agents"
RUNS_PATH = f"/repos/{REPO}/actions/workflows/skill-audit.yml/runs"


def audit_runs(*runs: tuple[str, str], total_count: object = None) -> FakeGitHub:
    """Audit runs as ``(conclusion, created_at)``; ``total_count`` overrides the listing's count."""
    fake = FakeGitHub(repo=REPO)
    fake.runs["skill-audit.yml"] = [
        {"id": n, "status": "completed", "conclusion": conclusion, "created_at": created}
        for n, (conclusion, created) in enumerate(runs, start=1)
    ]
    if total_count is not None:
        fake.total_counts["workflow_runs"] = total_count
    return fake


def test_first_scheduled_run_of_the_half_month_is_due():
    # Neither a failed run this half nor a successful one in the last half counts.
    client = audit_runs(("failure", "2026-11-16T05:00:00Z"), ("success", "2026-11-08T05:00:00Z"))
    decision = skill_audit_gate.decide(client, REPO, "schedule", datetime.date(2026, 11, 22))
    assert decision.due is True
    assert decision.since == "2026-11-15"
    assert decision.successful_runs == 0
    assert client.requests == [f"GET {RUNS_PATH}"]


@pytest.mark.parametrize("today", [datetime.date(2026, 11, 23), datetime.date(2026, 11, 24)])
def test_catch_up_day_after_a_successful_run_is_not_due(today):
    client = audit_runs(("success", "2026-11-22T05:00:00Z"))
    decision = skill_audit_gate.decide(client, REPO, "schedule", today)
    assert decision.due is False
    assert decision.successful_runs == 1


def test_first_half_counts_from_the_first_of_the_month():
    client = audit_runs(("success", "2026-11-30T05:00:00Z"), ("success", "2026-12-08T05:00:00Z"))
    decision = skill_audit_gate.decide(client, REPO, "schedule", datetime.date(2026, 12, 10))
    assert decision.since == "2026-12-01"
    assert decision.successful_runs == 1


def test_manual_run_is_due_without_asking_github():
    client = audit_runs(*[("success", "2026-11-16T05:00:00Z")] * 5)
    decision = skill_audit_gate.decide(
        client, REPO, "workflow_dispatch", datetime.date(2026, 11, 22)
    )
    assert decision.due is True
    assert client.requests == []


def test_unexpected_payload_raises():
    with pytest.raises(FetchError):
        skill_audit_gate.decide(
            audit_runs(total_count="many"), REPO, "schedule", datetime.date(2026, 11, 22)
        )


def _run(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603 -- test runs the script under test with argv.
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_cli_without_token_exits_3(assert_exit_cause):
    result = _run("--repo", REPO, "--event", "schedule", env={"PATH": "/usr/bin:/bin"})
    _, stderr = assert_exit_cause(result, skill_audit_gate.EXIT_MISSING_TOKEN)
    assert "GITHUB_TOKEN" in stderr


def test_cli_rejects_a_bad_repo(assert_exit_cause):
    result = _run("--repo", "not a repo", "--event", "schedule")
    _, stderr = assert_exit_cause(result, skill_audit_gate.EXIT_USAGE)
    assert "--repo" in stderr


def test_cli_fetch_failure_exits_4(monkeypatch, assert_exit_cause):
    monkeypatch.setattr(
        skill_audit_gate, "GitHubClient", lambda token: audit_runs(total_count="many")
    )
    monkeypatch.setenv("GITHUB_TOKEN", "dummy")
    code = skill_audit_gate.main(["--repo", REPO, "--event", "schedule", "--date", "2026-11-22"])
    stdout, stderr = assert_exit_cause(code, skill_audit_gate.EXIT_FETCH_FAILED)
    assert stdout == ""
    assert "unexpected payload for skill-audit.yml runs" in stderr


def test_help_stays_short():
    result = _run("--help")
    assert result.returncode == 0
    assert len(result.stdout.splitlines()) <= 25
