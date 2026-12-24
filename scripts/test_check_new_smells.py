"""Tests for scripts/check_new_smells.py, the check that fails on an unaccepted new smell.

They run the real ruff from PATH against throwaway git repos, through the
script's main().
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import check_new_smells
import pytest
from new_smells_testkit import MANY_PARAMETERS, commit_all, complex_function, git, init_project

SOURCE_MARKER = "marker-that-must-not-be-printed"
BROAD_EXCEPT = "def load():\n    try:\n        return 1\n    except Exception:\n        return 0\n"
# PLR0915 starts at 61 statements (max-statements 60 in the baseline).
LONG_FUNCTION = "def long():\n" + "".join(f"    value_{n} = {n}\n" for n in range(62))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return init_project(tmp_path / "project")


def add_one_smell_per_rule(repo: Path) -> None:
    (repo / "added.py").write_text(
        f'MARKER = "{SOURCE_MARKER}"\n\n\n'
        + "\n\n".join(
            [complex_function(13).replace("pick", "branchy"), MANY_PARAMETERS, LONG_FUNCTION]
        )
        + "\n\n"
        + BROAD_EXCEPT,
        encoding="utf-8",
    )
    commit_all(repo, "add smells")


def accept(repo: Path, *entries: dict) -> None:
    (repo / ".habit-hooks").mkdir(exist_ok=True)
    (repo / ".habit-hooks" / "accepted-findings.json").write_text(
        json.dumps({"accepted": list(entries)}), encoding="utf-8"
    )


def entry(rule: str, file: str, function: str) -> dict:
    return {"rule": rule, "file": file, "function": function, "reason": "the spec mandates it"}


VALID_ENTRY = entry("PLR0913", "legacy.py", "bill")


def test_a_branch_without_new_smells_passes(repo, capsys):
    assert check_new_smells.main(["--root", str(repo)]) == check_new_smells.EXIT_PASS

    assert "new-smells: ok" in capsys.readouterr().out


def test_a_new_smell_of_each_rule_fails_naming_rule_file_and_function(repo, assert_exit_cause):
    add_one_smell_per_rule(repo)

    _, stderr = assert_exit_cause(
        check_new_smells.main(["--root", str(repo)]), check_new_smells.EXIT_FAIL
    )

    for rule, function in [
        ("C901", "branchy"),
        ("PLR0913", "bill"),
        ("PLR0915", "long"),
        ("BLE001", "load"),
    ]:
        assert f"new-smells: {rule} added.py:" in stderr
        assert f" in {function}: " in stderr
    assert SOURCE_MARKER not in stderr


def test_a_finding_an_entry_accepts_passes(repo):
    add_one_smell_per_rule(repo)
    accept(
        repo,
        entry("C901", "added.py", "branchy"),
        entry("PLR0913", "added.py", "bill"),
        entry("PLR0915", "added.py", "long"),
        entry("BLE001", "added.py", "load"),
    )

    assert check_new_smells.main(["--root", str(repo)]) == check_new_smells.EXIT_PASS


def test_an_accepted_finding_stays_accepted_when_its_function_moves(repo):
    accept(repo, entry("PLR0913", "new.py", "bill"))
    (repo / "new.py").write_text("import os\n\n\n" + MANY_PARAMETERS, encoding="utf-8")

    assert check_new_smells.main(["--root", str(repo)]) == check_new_smells.EXIT_PASS


def test_an_unaccepted_smell_still_fails_beside_an_accepted_one(repo, assert_exit_cause):
    add_one_smell_per_rule(repo)
    accept(repo, entry("PLR0913", "added.py", "bill"))

    _, stderr = assert_exit_cause(
        check_new_smells.main(["--root", str(repo)]), check_new_smells.EXIT_FAIL
    )

    assert "PLR0913" not in stderr
    assert "new-smells: C901 added.py:" in stderr


def test_an_entry_without_a_matching_finding_is_stale(repo, assert_exit_cause):
    accept(repo, entry("PLR0913", "legacy.py", "bill"))

    _, stderr = assert_exit_cause(
        check_new_smells.main(["--root", str(repo)]), check_new_smells.EXIT_FAIL
    )

    assert "stale accepted entry 1 (PLR0913 legacy.py bill)" in stderr


def test_an_entry_for_a_file_that_is_gone_is_stale(repo, assert_exit_cause):
    accept(repo, entry("PLR0913", "gone.py", "bill"))

    _, stderr = assert_exit_cause(
        check_new_smells.main(["--root", str(repo)]), check_new_smells.EXIT_FAIL
    )

    assert "stale accepted entry 1 (PLR0913 gone.py bill)" in stderr


def test_an_accepted_smell_that_is_already_merged_is_not_stale(repo):
    # legacy.py's `pick` has complexity 12 on main, so the fork-point filter
    # drops it from the branch's new findings; the entry still matches it.
    accept(repo, entry("C901", "legacy.py", "pick"))

    assert check_new_smells.main(["--root", str(repo)]) == check_new_smells.EXIT_PASS


def test_a_checkout_without_the_default_branch_skips(tmp_path, assert_exit_cause):
    lone = tmp_path / "lone"
    lone.mkdir()
    git(lone, "init", "-q", "-b", "work")
    (lone / "ruff.toml").write_text("", encoding="utf-8")
    (lone / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")
    commit_all(lone, "only commit")

    _, stderr = assert_exit_cause(
        check_new_smells.main(["--root", str(lone)]), check_new_smells.EXIT_SKIP
    )

    assert "new-smells: skipped: no default branch to compare against" in stderr


@pytest.mark.parametrize(
    ("invalid", "cause"),
    [
        (
            {field: value for field, value in VALID_ENTRY.items() if field != "reason"},
            "entry 1: reason is missing or not a non-empty string",
        ),
        (
            {**VALID_ENTRY, "reason": "  "},
            "entry 1: reason is missing or not a non-empty string",
        ),
        ({**VALID_ENTRY, "rule": "E501"}, "entry 1: rule is not one of C901, PLR0913"),
        ({**VALID_ENTRY, "reasn": "typo"}, "entry 1: unknown field reasn"),
        ("bill", "entry 1: must be an object"),
    ],
)
def test_an_invalid_accepted_entry_is_reported(repo, assert_exit_cause, invalid, cause):
    accept(repo, invalid)

    _, stderr = assert_exit_cause(
        check_new_smells.main(["--root", str(repo)]), check_new_smells.EXIT_BROKEN
    )

    assert cause in stderr


def test_the_entry_number_names_the_invalid_entry(repo, assert_exit_cause):
    accept(repo, VALID_ENTRY, {**VALID_ENTRY, "reason": ""})

    _, stderr = assert_exit_cause(
        check_new_smells.main(["--root", str(repo)]), check_new_smells.EXIT_BROKEN
    )

    assert "entry 2: reason is missing" in stderr


@pytest.mark.parametrize("content", ["{not json", '["accepted"]', '{"accepted": {}}'])
def test_a_malformed_accepted_findings_file_is_reported(repo, assert_exit_cause, content):
    (repo / ".habit-hooks").mkdir()
    (repo / ".habit-hooks" / "accepted-findings.json").write_text(content, encoding="utf-8")

    _, stderr = assert_exit_cause(
        check_new_smells.main(["--root", str(repo)]), check_new_smells.EXIT_BROKEN
    )

    assert ".habit-hooks/accepted-findings.json" in stderr


def test_a_missing_ruff_is_reported(repo, monkeypatch, assert_exit_cause):
    monkeypatch.setattr(shutil, "which", lambda _tool: None)

    _, stderr = assert_exit_cause(
        check_new_smells.main(["--root", str(repo)]), check_new_smells.EXIT_BROKEN
    )

    assert "new-smells: ruff is not on PATH" in stderr


def test_an_unknown_argument_is_a_usage_error(assert_exit_cause):
    _, stderr = assert_exit_cause(check_new_smells.main(["--bogus"]), check_new_smells.EXIT_BROKEN)

    assert "unknown argument: --bogus" in stderr
    assert "usage: check_new_smells.py" in stderr


def test_help_prints_the_usage(capsys):
    assert check_new_smells.main(["--help"]) == check_new_smells.EXIT_PASS

    assert "usage: check_new_smells.py" in capsys.readouterr().out
