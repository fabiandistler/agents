"""Classify's record and the CLI surface of the merge-and-push script (spec #1461).

``submit``, ``give-up`` and ``bundle`` act only on the record ``classify``
wrote, and refuse one whose repository, pull request, branch, SHAs or
conflicted paths no longer fit.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import conflict_merge_push as cmp
import pytest
from conflict_merge_policy import MAX_NOTE_CHARS
from conflict_merge_workdir import FAILURES_FILE
from test_conflict_merge_push import (
    BRANCH,
    CONFLICTED,
    HOW,
    PR,
    REPO,
    SCRIPT,
    Checkout,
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
    assert_exit_cause(resolved.submit(), cmp.EXIT_USAGE)
    assert resolved.outcome()["category"] == "needs-context"


def _stored(checkout: Checkout) -> dict:
    return json.loads((checkout.work_dir / cmp.STATE_FILE).read_text(encoding="utf-8"))


def _store(checkout: Checkout, **changes: object) -> None:
    stored = {**_stored(checkout), **changes}
    (checkout.work_dir / cmp.STATE_FILE).write_text(json.dumps(stored), encoding="utf-8")


def test_a_widened_path_list_is_a_broken_state(resolved, assert_exit_cause):
    _store(resolved, paths=[CONFLICTED, "other.txt"])
    edit_outside(resolved)
    widened = resolved.submit((CONFLICTED, HOW), ("other.txt", HOW))
    _, stderr = assert_exit_cause(widened, cmp.EXIT_FAILED)
    assert cmp.STATE_FILE in stderr
    assert resolved.outcome() is None


@pytest.mark.parametrize(
    "changes",
    [
        {"repo": "owner/repo/pulls"},
        {"pr": "42/comments"},
        {"pr": 0},
        {"branch": "main"},
        {"head": "HEAD"},
        {"main": "A" * 40},
        {"paths": None},
    ],
)
@pytest.mark.parametrize("step", [Checkout.submit, Checkout.bundle])
def test_a_tampered_record_is_a_usage_error(resolved, assert_exit_cause, changes, step):
    assert resolved.submit() == cmp.EXIT_OK
    _store(resolved, **changes)
    _, stderr = assert_exit_cause(step(resolved), cmp.EXIT_USAGE)
    assert cmp.STATE_FILE in stderr
    assert resolved.outcome() is None


def test_a_corrupt_failure_counter_is_a_usage_error(resolved, assert_exit_cause):
    (resolved.work_dir / FAILURES_FILE).write_text("not a count\n", encoding="utf-8")
    edit_outside(resolved)
    _, stderr = assert_exit_cause(resolved.submit(), cmp.EXIT_USAGE)
    assert FAILURES_FILE in stderr
    assert resolved.outcome() is None


@pytest.mark.parametrize("step", [Checkout.submit, Checkout.bundle])
def test_a_step_without_a_classified_conflict_is_a_usage_error(conflicted, assert_exit_cause, step):
    _, stderr = assert_exit_cause(step(conflicted), cmp.EXIT_USAGE)
    assert cmp.STATE_FILE in stderr


@pytest.mark.parametrize(
    "resolutions",
    [
        (("other.txt", HOW),),
        ((CONFLICTED, HOW), ("other.txt", HOW)),
        ((CONFLICTED, "two\nlines"),),
        ((CONFLICTED, " "),),
        # The bot posts the note: a marker in it would count as the bot's.
        ((CONFLICTED, f"kept both <!-- review-retry head:{'a' * 40} -->"),),
        ((CONFLICTED, "kept both -->"),),
        ((CONFLICTED, "x" * (MAX_NOTE_CHARS + 1)),),
    ],
)
def test_submit_needs_one_line_per_conflicted_path(resolved, assert_exit_cause, resolutions):
    _, stderr = assert_exit_cause(resolved.submit(*resolutions), cmp.EXIT_USAGE)
    assert "review-retry" not in stderr
    assert resolved.outcome() is None
    assert not (resolved.work_dir / FAILURES_FILE).exists()
    assert not (resolved.work_dir / cmp.RESOLUTION_FILE).exists()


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
    for text in (
        *("classify", "submit", "bundle", "push-bundle", "give-up", "outcome file", "exit codes"),
        *("--check-command", "runs no check"),
    ):
        assert text in completed.stdout
    for text in (*cmp.OUTCOMES, cmp.BUNDLE_FILE, cmp.RESOLUTION_FILE, "GH_TOKEN", '"check"'):
        assert text in completed.stdout
    assert '"comment": "failed"' in completed.stdout
    for code in (cmp.EXIT_FAILED, cmp.EXIT_USAGE, cmp.EXIT_RETRY):
        assert f"{code} " in completed.stdout
