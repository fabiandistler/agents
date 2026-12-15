"""Classify's record and the CLI surface of the merge-and-push script (spec #1461).

``push`` and ``give-up`` act only on the record ``classify`` wrote, and refuse
one whose branch, SHAs or conflicted paths no longer match git.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import conflict_merge_push as cmp
import pytest
from test_conflict_merge_push import (
    BRANCH,
    CONFLICTED,
    PR,
    REPO,
    SCRIPT,
    Checkout,
    FakePull,
    conflicted_checkout,
    edit_outside,
    resolve_checkout,
)


@pytest.fixture
def conflicted(tmp_path, monkeypatch) -> Checkout:
    return conflicted_checkout(tmp_path, monkeypatch)


@pytest.fixture
def resolved(conflicted) -> Checkout:
    return resolve_checkout(conflicted)


def test_a_conflict_records_its_paths_for_the_model(conflicted, capsys):
    assert conflicted.classify() == cmp.EXIT_OK
    assert json.loads(capsys.readouterr().out) == {"outcome": None, "paths": [CONFLICTED]}
    assert conflicted.outcome() is None
    stored = json.loads((conflicted.work_dir / cmp.STATE_FILE).read_text(encoding="utf-8"))
    assert (stored["paths"], stored["branch"], stored["head"]) == (
        [CONFLICTED],
        BRANCH,
        conflicted.head,
    )


def test_give_up_records_unsure_with_its_category(resolved, capsys, assert_exit_cause):
    argv = ["give-up", "--work-dir", str(resolved.work_dir), "--category", "needs-context"]
    assert cmp.main(argv) == cmp.EXIT_OK
    assert json.loads(capsys.readouterr().out)["category"] == "needs-context"
    assert resolved.outcome()["outcome"] == cmp.UNSURE
    assert resolved.remote_tip() == resolved.head
    # Exactly one outcome file per run.
    assert_exit_cause(cmp.main(argv), cmp.EXIT_USAGE)
    assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_USAGE)
    assert resolved.outcome()["category"] == "needs-context"


def _stored(checkout: Checkout) -> dict:
    return json.loads((checkout.work_dir / cmp.STATE_FILE).read_text(encoding="utf-8"))


def _store(checkout: Checkout, **changes: object) -> None:
    stored = {**_stored(checkout), **changes}
    (checkout.work_dir / cmp.STATE_FILE).write_text(json.dumps(stored), encoding="utf-8")


def test_a_widened_path_list_is_a_broken_state(resolved, assert_exit_cause):
    _store(resolved, paths=[CONFLICTED, "other.txt"])
    edit_outside(resolved)
    _, stderr = assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_FAILED)
    assert cmp.STATE_FILE in stderr
    assert resolved.outcome() is None
    assert resolved.remote_tip() == resolved.head


@pytest.mark.parametrize(
    "changes",
    [{"branch": "main"}, {"head": "HEAD"}, {"main": "A" * 40}, {"paths": None}],
)
def test_a_tampered_record_is_a_usage_error(resolved, assert_exit_cause, changes):
    _store(resolved, **changes)
    _, stderr = assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_USAGE)
    assert cmp.STATE_FILE in stderr
    assert resolved.remote_tip() == resolved.head


def test_a_corrupt_failure_counter_is_a_usage_error(resolved, assert_exit_cause):
    (resolved.work_dir / cmp.FAILURES_FILE).write_text("not a count\n", encoding="utf-8")
    edit_outside(resolved)
    _, stderr = assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_USAGE)
    assert cmp.FAILURES_FILE in stderr
    assert resolved.outcome() is None
    assert resolved.remote_tip() == resolved.head


def test_push_without_a_classified_conflict_is_a_usage_error(conflicted, assert_exit_cause):
    _, stderr = assert_exit_cause(conflicted.push(FakePull(sha=conflicted.head)), cmp.EXIT_USAGE)
    assert cmp.STATE_FILE in stderr


def test_a_second_classify_is_a_usage_error(conflicted, assert_exit_cause):
    assert conflicted.classify() == cmp.EXIT_OK
    assert_exit_cause(conflicted.classify(), cmp.EXIT_USAGE)


@pytest.mark.parametrize(
    "extra",
    [
        ["--branch", "feat/x", "--head", "a" * 40, "--main", "b" * 40],
        ["--branch", BRANCH, "--head", "A" * 40, "--main", "b" * 40],
        ["--branch", BRANCH, "--head", "a" * 40, "--main", "main"],
    ],
)
def test_bad_arguments_are_a_usage_error(tmp_path, assert_exit_cause, extra):
    completed = subprocess.run(  # noqa: S603 -- a fixed interpreter and this repository's script.
        [
            sys.executable,
            str(SCRIPT),
            "classify",
            *("--work-dir", str(tmp_path / "work"), "--repo", REPO, "--pr", str(PR)),
            *extra,
            *("--check-script", "check.sh"),
        ],
        cwd=tmp_path,
        env={"PATH": os.environ.get("PATH", "")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert_exit_cause(completed, cmp.EXIT_USAGE)
    assert not (tmp_path / "work").exists()


def test_help_documents_subcommands_outcome_file_and_exit_codes():
    completed = subprocess.run(  # noqa: S603 -- a fixed interpreter and this repository's script.
        [sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, check=True
    )
    for text in ("classify", "push", "give-up", "outcome file", "exit codes", *cmp.OUTCOMES):
        assert text in completed.stdout
    assert "persist-credentials: false" in completed.stdout
    assert cmp.__doc__ is not None and "persist-credentials: false" in cmp.__doc__
    for code in (cmp.EXIT_FAILED, cmp.EXIT_USAGE, cmp.EXIT_RETRY):
        assert f"{code} " in completed.stdout
