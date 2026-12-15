"""The gate CLI's checks for one fix or push leg of the Conflict merge task (spec #1461).

`receive` checks the gate job's values before a leg uses them; `outcome` reads
the outcome file a leg's script wrote and turns it into a step output and the
run summary, with `RUN FAILED` when no valid outcome is recorded.
"""

from __future__ import annotations

import json

import conflict_merge_gate
import pytest
from conflict_merge_checks import CHECK_LOG
from conflict_merge_workdir import DIAGNOSTIC_FILE, OUTCOME_FILE

PR = 8
BRANCH = "agent/issue-8"
HEAD = "a" * 40
MAIN = "b" * 40
LEG = ["--pr", str(PR), "--head", HEAD, "--main", MAIN]
RECEIVED = [f"pr={PR}", f"branch={BRANCH}", f"head={HEAD}", f"main={MAIN}"]


def _receive(*extra: str) -> int:
    return conflict_merge_gate.main(
        ["receive", "--repo", "o/r", "--pr", str(PR), "--branch", BRANCH]
        + ["--head", HEAD, "--main", MAIN, *extra]
    )


def test_receive_prints_the_checked_values_for_the_step_outputs(capsys):
    assert _receive("--model", "opus", "--check-command=scripts/check_all.sh") == 0
    assert capsys.readouterr().out.splitlines() == [*RECEIVED, "model=opus"]


def test_receive_without_a_model_prints_the_gate_values_alone(capsys):
    assert _receive() == 0
    assert capsys.readouterr().out.splitlines() == RECEIVED


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--pr", "0"),
        ("--pr", "8/comments"),
        ("--branch", "feat/x"),
        ("--branch", "agent/x;rm"),
        ("--head", "HEAD"),
        ("--main", "B" * 40),
        ("--model", "opus --dangerously-skip-permissions"),
        ("--check-command", " \n"),
    ],
)
def test_receive_refuses_a_bad_value_naming_it(flag, value, assert_exit_cause):
    with pytest.raises(SystemExit) as stopped:
        _receive(f"{flag}={value}")
    _, stderr = assert_exit_cause(stopped.value.code, conflict_merge_gate.EXIT_USAGE)
    assert flag in stderr


def _record(work_dir, **fields: object) -> None:
    record = {"outcome": "ready", "pull_request": PR, "head": HEAD, "main": MAIN, **fields}
    work_dir.mkdir(exist_ok=True)
    (work_dir / OUTCOME_FILE).write_text(json.dumps(record) + "\n", encoding="utf-8")


def _outcome(tmp_path, capsys, job: str, *, summary: bool = True) -> tuple[list[str], str]:
    summary_file = tmp_path / "run-summary.md"
    argv = ["outcome", "--work-dir", str(tmp_path / "work"), "--job", job, *LEG]
    argv += ["--summary", str(summary_file)] if summary else []
    assert conflict_merge_gate.main(argv) == 0
    written = summary_file.read_text(encoding="utf-8") if summary_file.exists() else ""
    return capsys.readouterr().out.splitlines(), written


@pytest.mark.parametrize(
    ("job", "recorded"), [("fix", "ready"), ("fix", "checks-red"), ("push", "pushed")]
)
def test_a_valid_outcome_becomes_the_output_and_the_summary(tmp_path, capsys, job, recorded):
    _record(tmp_path / "work", outcome=recorded)
    outputs, summary = _outcome(tmp_path, capsys, job)
    assert outputs == [f"outcome={recorded}"]
    # checks-red adds why below this line.
    assert summary.splitlines()[0] == f"Conflict merge of main `{MAIN[:7]}` into #{PR}: {recorded}."


def test_a_checks_red_summary_shows_why_the_check_failed(tmp_path, capsys):
    """Run 49589387371 ended checks-red with no sign of why: the summary now shows it."""
    _record(tmp_path / "work", outcome="checks-red", check="the check script exited 1")
    lines = ["PASS lint (1s)", "FAIL pytest (exit 1)", "  | 1 failed", "summary: 1 failed"]
    (tmp_path / "work" / CHECK_LOG).write_text("\n".join(lines) + "\n", encoding="utf-8")
    _, summary = _outcome(tmp_path, capsys, "fix")
    first, *rest = summary.splitlines()
    assert first == f"Conflict merge of main `{MAIN[:7]}` into #{PR}: checks-red."
    assert "Why the check was red: `the check script exited 1`." in rest
    assert lines[1:] == [line for line in rest if line in lines]


def test_a_ready_summary_shows_no_check_output(tmp_path, capsys):
    _record(tmp_path / "work")
    (tmp_path / "work" / CHECK_LOG).write_text("PASS lint (1s)\n", encoding="utf-8")
    _, summary = _outcome(tmp_path, capsys, "fix")
    assert "PASS" not in summary


@pytest.mark.parametrize(
    ("job", "fields", "reason"),
    [
        ("fix", None, "no outcome file"),
        ("fix", {"pull_request": PR + 1}, "names another pull request or commit"),
        ("fix", {"head": MAIN}, "names another pull request or commit"),
        ("fix", {"main": HEAD}, "names another pull request or commit"),
        ("fix", {"outcome": "merged"}, "not in the closed list"),
        # push-bundle replaces ready: a ready outcome after it records nothing.
        ("push", {}, "push-bundle recorded no outcome"),
    ],
)
def test_no_valid_outcome_fails_the_run(tmp_path, capsys, job, fields, reason):
    if fields is not None:
        _record(tmp_path / "work", **fields)
    outputs, summary = _outcome(tmp_path, capsys, job)
    assert outputs == ["outcome="]
    first, second, third = summary.splitlines()
    assert first == "RUN FAILED: the conflict merge recorded no valid outcome"
    assert reason in second and f"#{PR}" in second
    assert third == f"No `{DIAGNOSTIC_FILE}` in the work directory."


def test_an_outcome_file_that_is_not_json_fails_the_run(tmp_path, capsys):
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / OUTCOME_FILE).write_text("{", encoding="utf-8")
    outputs, summary = _outcome(tmp_path, capsys, "fix")
    assert outputs == ["outcome="]
    assert summary.startswith("RUN FAILED:") and "not a JSON object" in summary


def test_without_a_summary_file_only_the_output_is_written(tmp_path, capsys):
    # The push leg asks first whether its fix leg is ready; a missing outcome
    # there is the fix leg's failure, reported by the fix leg.
    outputs, summary = _outcome(tmp_path, capsys, "fix", summary=False)
    assert (outputs, summary) == (["outcome="], "")


def test_help_documents_receive_and_outcome(capsys):
    with pytest.raises(SystemExit):
        conflict_merge_gate.main(["--help"])
    text = capsys.readouterr().out
    for word in ("receive", "outcome", "key=value", "RUN FAILED", OUTCOME_FILE):
        assert word in text
