"""Why the merge-and-push script failed, for the job log (spec #1461, run 49617760090).

In run 49617760090 ``push-bundle`` exited 1 inside the push job's model step,
whose tool output the action hides, so its cause reached no log. A failed git
call now carries git's stderr; a subcommand that exits 1, or 2 where its work
directory exists, writes why to ``diagnostic.txt`` there; and ``outcome`` prints
that file, which the fix job's code can write, in the job log and the run
summary when no valid outcome is recorded.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess

import conflict_merge_gate
import conflict_merge_git
import conflict_merge_push as cmp
import pytest
from conflict_merge_git import GitError
from conflict_merge_workdir import DIAGNOSTIC_FILE, OUTCOME_FILE
from test_conflict_merge_push import (
    PR,
    PUSH_TOKEN,
    Checkout,
    FakePull,
    conflicted_checkout,
    submit_checkout,
)

# The token as git receives it: base64 of `x-access-token:<token>` in an http extraheader.
PUSH_TOKEN_BASIC = base64.b64encode(f"x-access-token:{PUSH_TOKEN}".encode()).decode()
GATE_LOG = "conflict_merge_gate.py: "


@pytest.fixture
def bundled(tmp_path, monkeypatch) -> Checkout:
    """The fix job's ready outcome and bundle; push-bundle runs outside the clone."""
    checkout = submit_checkout(conflicted_checkout(tmp_path, monkeypatch))
    assert checkout.bundle() == cmp.EXIT_OK
    monkeypatch.setenv("GH_TOKEN", PUSH_TOKEN)
    monkeypatch.chdir(tmp_path)
    return checkout


def test_a_failed_git_call_carries_gits_stderr_beside_its_message():
    with conflict_merge_git.empty_repository(), pytest.raises(GitError) as failed:
        conflict_merge_git.git("rev-parse", "--verify", "missing")
    # The message names the subcommand and its status alone, as before.
    assert str(failed.value) == "git rev-parse exited 128"
    assert "fatal: Needed a single revision" in failed.value.stderr


def test_a_failed_fetch_hides_the_tokens_header_in_gits_stderr(tmp_path, monkeypatch):
    """Git's trace2 prints the config values GIT_TRACE2_CONFIG_PARAMS names, the header too."""
    monkeypatch.setenv("GIT_TRACE2", "2")
    monkeypatch.setenv("GIT_TRACE2_CONFIG_PARAMS", "http.*")
    monkeypatch.setattr(conflict_merge_git, "GITHUB", f"{tmp_path}/")
    with conflict_merge_git.empty_repository(), pytest.raises(GitError) as failed:
        conflict_merge_git.fetch_branch("o/missing", "agent/x", "c" * 40, PUSH_TOKEN)
    assert str(failed.value) == "git fetch exited 128"
    assert "does not appear to be a git repository" in failed.value.stderr
    assert ".extraheader=<GIT_CONFIG_VALUE_0>" in failed.value.stderr
    assert PUSH_TOKEN_BASIC not in failed.value.stderr


def _diagnostic(checkout: Checkout) -> str:
    return (checkout.work_dir / DIAGNOSTIC_FILE).read_text(encoding="utf-8")


def test_a_failed_fetch_names_its_cause_in_the_diagnostic(
    bundled, tmp_path, monkeypatch, assert_exit_cause
):
    monkeypatch.setattr(conflict_merge_git, "GITHUB", f"{tmp_path}/missing/")
    monkeypatch.setenv("https_proxy", "http://proxy.invalid:3128")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")
    assert_exit_cause(bundled.push_bundle(FakePull(sha=bundled.head)), cmp.EXIT_FAILED)
    assert bundled.outcome()["outcome"] == cmp.READY
    first, second, names, heading, *stderr = _diagnostic(bundled).splitlines()
    assert first == "conflict_merge_push.py push-bundle failed: git fetch exited 128"
    assert second == "GH_TOKEN set: yes"
    # Names only: a value may be a credential.
    assert {"GIT_TERMINAL_PROMPT", "https_proxy"} <= set(names.split(": ", 1)[1].split(", "))
    assert "proxy.invalid" not in names
    assert heading.startswith("git's stderr")
    assert "does not appear to be a git repository" in "\n".join(stderr)
    assert len("\n".join(stderr)) <= 400


def test_the_diagnostic_never_holds_the_token(bundled, monkeypatch, assert_exit_cause):
    """Git can print the token's header and GH_TOKEN itself (GIT_TRACE2_ENV_VARS)."""
    real = conflict_merge_git.git_status

    def leaking(*args: str, env=None):
        if args[0] != "fetch":
            return real(*args, env=env)
        seen = {**os.environ, **(env or {})}
        printed = f"GH_TOKEN={seen['GH_TOKEN']}\nheader={seen['GIT_CONFIG_VALUE_0']}\nfatal: x\n"
        return subprocess.CompletedProcess(["git", *args], 128, "", printed)

    monkeypatch.setattr(conflict_merge_git, "git_status", leaking)
    assert_exit_cause(bundled.push_bundle(FakePull(sha=bundled.head)), cmp.EXIT_FAILED)
    text = _diagnostic(bundled)
    assert "fatal: x" in text
    for secret in (PUSH_TOKEN, PUSH_TOKEN_BASIC):
        assert secret not in text


def test_a_missing_token_says_so_without_git(bundled, monkeypatch, assert_exit_cause):
    monkeypatch.delenv("GH_TOKEN")
    assert_exit_cause(bundled.push_bundle(None), cmp.EXIT_FAILED)
    lines = _diagnostic(bundled).splitlines()
    assert lines[:2] == [
        "conflict_merge_push.py push-bundle failed: GH_TOKEN is not set",
        "GH_TOKEN set: no",
    ]
    assert not any(line.startswith("git's stderr") for line in lines)


def test_a_usage_error_writes_the_diagnostic_only_where_the_work_dir_exists(
    bundled, assert_exit_cause
):
    path = bundled.work_dir / OUTCOME_FILE
    path.write_text(json.dumps({**bundled.outcome(), "outcome": cmp.UNSURE}), encoding="utf-8")
    assert_exit_cause(bundled.push_bundle(FakePull(sha=bundled.head)), cmp.EXIT_USAGE)
    assert _diagnostic(bundled).startswith(
        f"conflict_merge_push.py push-bundle failed: {OUTCOME_FILE} holds no ready outcome\n"
    )
    missing = bundled.root / "no-work-dir"
    argv = ["give-up", "--work-dir", str(missing), "--category", "needs-context"]
    assert_exit_cause(cmp.main(argv), cmp.EXIT_USAGE)
    assert not missing.exists()


def test_a_recorded_outcome_writes_no_diagnostic(bundled):
    assert bundled.push_bundle(FakePull(sha=bundled.head)) == cmp.EXIT_OK
    assert not (bundled.work_dir / DIAGNOSTIC_FILE).exists()


HEAD, MAIN = "a" * 40, "b" * 40


def _no_outcome(tmp_path, capsys, failure: bytes | None) -> tuple[list[str], str]:
    """``outcome --job push`` after push-bundle recorded nothing: its log lines and summary."""
    work = tmp_path / "work"
    work.mkdir()
    ready = {"outcome": cmp.READY, "pull_request": PR, "head": HEAD, "main": MAIN}
    (work / OUTCOME_FILE).write_text(json.dumps(ready), encoding="utf-8")
    if failure is not None:
        (work / DIAGNOSTIC_FILE).write_bytes(failure)
    summary = tmp_path / "run-summary.md"
    argv = ["outcome", "--work-dir", str(work), "--job", "push", "--pr", str(PR)]
    argv += ["--head", HEAD, "--main", MAIN, "--summary", str(summary)]
    assert conflict_merge_gate.main(argv) == 0
    captured = capsys.readouterr()
    assert captured.out == "outcome=\n"
    return captured.err.splitlines(), summary.read_text(encoding="utf-8")


def test_no_outcome_prints_the_diagnostic_in_the_log_and_the_summary(tmp_path, capsys):
    failure = (
        b"conflict_merge_push.py push-bundle failed: git fetch exited 128\nGH_TOKEN set: yes\n"
    )
    log, summary = _no_outcome(tmp_path, capsys, failure)
    shown = [f"{DIAGNOSTIC_FILE}: {line}" for line in failure.decode().splitlines()]
    assert log == [
        f"{GATE_LOG}pull request #{PR}: push-bundle recorded no outcome",
        *(GATE_LOG + line for line in shown),
    ]
    first, second, blank, *block = summary.splitlines()
    assert first == "RUN FAILED: the conflict merge recorded no valid outcome"
    assert "push-bundle recorded no outcome" in second
    # An indented code block: Markdown renders the file's text as text.
    assert (blank, block) == ("", [f"    {line}" for line in shown])


def test_no_diagnostic_is_named_in_the_summary(tmp_path, capsys):
    log, summary = _no_outcome(tmp_path, capsys, None)
    assert len(log) == 1
    assert summary.splitlines()[2] == f"No `{DIAGNOSTIC_FILE}` in the work directory."


def test_the_diagnostic_starts_no_workflow_command(tmp_path, capsys):
    """The fix job's code can write the file: it must not command the runner from the log."""
    forged = [
        "::error::forged",
        "  ::add-mask::x",
        "a\r::warning::forged",
        "b\x1b[31m::notice::forged",
        "note ##[error]forged",
        "\u2028::error::forged",
    ]
    failure = ("\n".join(forged) + "\n" + "x" * 5000 + "\n" + "y\n" * 100).encode()
    log, summary = _no_outcome(tmp_path, capsys, failure)
    shown = [line.removeprefix(GATE_LOG) for line in log[1:]]
    assert all(line.startswith(f"{DIAGNOSTIC_FILE}: ") for line in shown)
    for line in [*log, *summary.splitlines()]:
        assert not line.lstrip().startswith("::"), line
        assert "##[" not in line and "\x1b" not in line
    assert len(shown) <= 20
    assert len("".join(shown)) <= 2_000 + 20 * len(f"{DIAGNOSTIC_FILE}: ")
    assert len(summary) < 3_000


def test_a_valid_outcome_prints_no_diagnostic(tmp_path, capsys):
    work = tmp_path / "work"
    work.mkdir()
    pushed = {"outcome": cmp.PUSHED, "pull_request": PR, "head": HEAD, "main": MAIN}
    (work / OUTCOME_FILE).write_text(json.dumps(pushed), encoding="utf-8")
    (work / DIAGNOSTIC_FILE).write_text("an earlier run's failure\n", encoding="utf-8")
    argv = ["outcome", "--work-dir", str(work), "--job", "push", "--pr", str(PR)]
    assert conflict_merge_gate.main([*argv, "--head", HEAD, "--main", MAIN]) == 0
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == (f"outcome={cmp.PUSHED}\n", "")


def test_help_names_the_diagnostic(capsys):
    for main in (cmp.main, conflict_merge_gate.main):
        with pytest.raises(SystemExit):
            main(["--help"])
        assert DIAGNOSTIC_FILE in capsys.readouterr().out
