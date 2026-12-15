"""The model's ``submit`` and the plain step's ``bundle`` (spec #1461, run 49603865875).

Run 49603865875 ended ``checks-red`` on a merge that CI and a plain shell
check green: the model ran the check command through its tool call inside
claude-code-action. Now the model's ``submit`` only checks and stages its
resolution and records it; ``bundle``, a plain step after the model's turn,
checks the same again, ends ``out-of-scope`` on a resolution that changed after
the model's last ``submit``, then runs the check command, commits and bundles.
"""

from __future__ import annotations

import json

import conflict_merge_push as cmp
import pytest
from test_conflict_merge_push import (
    CONFLICTED,
    HOW,
    PR,
    RESOLVED,
    Checkout,
    _git,
    _leftover_marker,
    _new_file,
    conflicted_checkout,
    edit_outside,
    resolve_checkout,
)

# Git ignores *.log in the throwaway repository, so the trace is out of scope.
CHECK_RAN = "check-ran.log"


@pytest.fixture
def resolved(tmp_path, monkeypatch) -> Checkout:
    checkout = resolve_checkout(conflicted_checkout(tmp_path, monkeypatch))
    checkout.set_check(f"echo ran >> {CHECK_RAN}")
    return checkout


@pytest.fixture
def submitted(resolved) -> Checkout:
    assert resolved.submit() == cmp.EXIT_OK
    return resolved


def _check_runs(checkout: Checkout) -> int:
    trace = checkout.clone / CHECK_RAN
    return len(trace.read_text(encoding="utf-8").splitlines()) if trace.exists() else 0


def _submission(checkout: Checkout) -> dict:
    return json.loads((checkout.work_dir / cmp.RESOLUTION_FILE).read_text(encoding="utf-8"))


def _nothing_bundled(checkout: Checkout) -> bool:
    return (
        _git(checkout.clone, "rev-parse", "HEAD") == checkout.head
        and not (checkout.work_dir / cmp.BUNDLE_FILE).exists()
        and checkout.remote_tip() == checkout.head
    )


def test_submit_records_the_staged_resolution_and_runs_no_check(resolved, capsys):
    assert resolved.submit() == cmp.EXIT_OK
    printed = json.loads(capsys.readouterr().out)
    assert _check_runs(resolved) == 0
    staged = _git(resolved.clone, "write-tree")
    assert _submission(resolved) == printed == {"tree": staged, "resolutions": {CONFLICTED: HOW}}
    # Staged, not committed: the merge stays in progress, and no outcome is recorded.
    assert _git(resolved.clone, "diff", "--name-only") == ""
    assert _git(resolved.clone, "rev-parse", "MERGE_HEAD") == resolved.main
    assert resolved.outcome() is None
    assert _nothing_bundled(resolved)


def test_bundle_runs_the_check_once_on_what_the_model_submitted(submitted):
    assert submitted.bundle() == cmp.EXIT_OK
    assert _check_runs(submitted) == 1
    assert submitted.outcome()["outcome"] == cmp.READY
    assert submitted.outcome()["resolutions"] == {CONFLICTED: HOW}
    assert _git(submitted.clone, "show", f"HEAD:{CONFLICTED}") + "\n" == RESOLVED
    # Decided: a second run leaves the outcome and the check alone.
    assert submitted.bundle() == cmp.EXIT_OK
    assert _check_runs(submitted) == 1
    assert submitted.outcome()["outcome"] == cmp.READY


def test_the_last_submit_counts(submitted):
    submitted.resolve("notes: second thoughts\n")
    assert submitted.submit((CONFLICTED, "kept main's line")) == cmp.EXIT_OK
    assert submitted.bundle() == cmp.EXIT_OK
    assert submitted.outcome()["resolutions"] == {CONFLICTED: "kept main's line"}
    assert _git(submitted.clone, "show", f"HEAD:{CONFLICTED}") == "notes: second thoughts"


def _changed_after_submit(checkout: Checkout) -> None:
    checkout.resolve("notes: changed after the last submit\n")


@pytest.mark.parametrize(
    ("break_it", "path"),
    [
        (_changed_after_submit, CONFLICTED),
        (edit_outside, "other.txt"),
        (_new_file, "extra.txt"),
        (_leftover_marker, CONFLICTED),
    ],
)
def test_a_change_after_the_last_submit_is_final_and_runs_no_check(
    submitted, capsys, break_it, path
):
    break_it(submitted)
    capsys.readouterr()
    assert submitted.bundle() == cmp.EXIT_OK
    assert submitted.outcome() == {
        "outcome": cmp.OUT_OF_SCOPE,
        "pull_request": PR,
        "head": submitted.head,
        "main": submitted.main,
        "paths": [path],
    }
    assert path in capsys.readouterr().err
    assert _check_runs(submitted) == 0
    assert _nothing_bundled(submitted)


def test_bundle_without_a_submitted_resolution_is_a_usage_error(resolved, assert_exit_cause):
    _, stderr = assert_exit_cause(resolved.bundle(), cmp.EXIT_USAGE)
    assert cmp.RESOLUTION_FILE in stderr
    assert resolved.outcome() is None
    assert _check_runs(resolved) == 0


def _give_up(checkout: Checkout) -> None:
    argv = ["give-up", "--work-dir", str(checkout.work_dir), "--category", "needs-context"]
    assert cmp.main(argv) == cmp.EXIT_OK


def _three_scope_failures(checkout: Checkout) -> None:
    edit_outside(checkout)
    assert [checkout.submit() for _ in range(3)] == [cmp.EXIT_RETRY, cmp.EXIT_RETRY, cmp.EXIT_OK]


@pytest.mark.parametrize(
    ("decide", "outcome"), [(_give_up, cmp.UNSURE), (_three_scope_failures, cmp.OUT_OF_SCOPE)]
)
def test_bundle_leaves_an_outcome_the_model_recorded(submitted, decide, outcome):
    decide(submitted)
    recorded = submitted.outcome()
    assert recorded["outcome"] == outcome
    assert submitted.bundle() == cmp.EXIT_OK
    assert submitted.outcome() == recorded
    assert _check_runs(submitted) == 0
    assert _nothing_bundled(submitted)


@pytest.mark.parametrize(
    ("changes", "cause"),
    [
        ({"tree": "HEAD"}, cmp.RESOLUTION_FILE),
        ({"tree": None}, cmp.RESOLUTION_FILE),
        ({"resolutions": None}, "resolution note"),
        ({"resolutions": {CONFLICTED: "two\nlines"}}, "resolution note"),
        ({"resolutions": {"other.txt": HOW}}, "one --resolution per conflicted path"),
    ],
)
def test_a_tampered_submission_is_a_usage_error(submitted, assert_exit_cause, changes, cause):
    path = submitted.work_dir / cmp.RESOLUTION_FILE
    path.write_text(json.dumps({**_submission(submitted), **changes}), encoding="utf-8")
    _, stderr = assert_exit_cause(submitted.bundle(), cmp.EXIT_USAGE)
    assert cause in stderr
    assert submitted.outcome() is None
    assert _check_runs(submitted) == 0


def test_a_head_moved_after_submit_is_a_broken_state(submitted, assert_exit_cause):
    _git(submitted.clone, "update-ref", "HEAD", "HEAD~1")
    _, stderr = assert_exit_cause(submitted.bundle(), cmp.EXIT_FAILED)
    assert "HEAD is no longer the gate's head" in stderr
    assert submitted.outcome() is None
    assert _check_runs(submitted) == 0
