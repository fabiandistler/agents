"""Tests for scripts/new_smells.py, which finds the design smells a branch added.

They run the real ruff from PATH against throwaway git repos and call the
detector through its interface.
"""

from __future__ import annotations

import re
from pathlib import Path

import new_smells
import pytest
import python_baseline
import yaml
from new_smells import Finding, NoForkPoint
from new_smells_testkit import (
    MANY_PARAMETERS,
    commit_all,
    complex_function,
    git,
    init_project,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
BROAD_EXCEPT = (
    "def load():\n    try:\n        return 1\n    except Exception:\n        return None\n"
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return init_project(tmp_path / "project")


def new_findings_of(repo: Path) -> list[Finding]:
    return new_smells.new_findings(repo, new_smells.python_changes(repo))


def append_to_legacy(repo: Path, code: str) -> None:
    legacy = repo / "legacy.py"
    legacy.write_text(legacy.read_text(encoding="utf-8") + "\n\n" + code, encoding="utf-8")


def test_a_smell_the_fork_point_had_is_dropped(repo):
    legacy = repo / "legacy.py"
    legacy.write_text(legacy.read_text(encoding="utf-8").replace("VALUE = 1", "VALUE = 2"))
    commit_all(repo, "touch legacy")

    assert new_findings_of(repo) == []


def test_a_message_that_changed_counts_as_new(repo):
    (repo / "legacy.py").write_text(complex_function(15) + "\n\nVALUE = 1\n", encoding="utf-8")

    (finding,) = new_findings_of(repo)

    assert (finding.rule, finding.file, finding.function) == ("C901", "legacy.py", "pick")
    assert "`pick` is too complex (16 > 12)" in finding.message


def test_a_finding_names_rule_file_function_and_location(repo):
    append_to_legacy(repo, MANY_PARAMETERS)
    commit_all(repo, "add bill")

    (finding,) = new_findings_of(repo)

    source_lines = (repo / "legacy.py").read_text(encoding="utf-8").splitlines()
    bill_line = source_lines.index("def bill(a, b, c, d, e, f, g):") + 1
    assert (finding.rule, finding.file, finding.function, finding.line) == (
        "PLR0913",
        "legacy.py",
        "bill",
        bill_line,
    )


def test_a_smell_in_a_method_is_named_by_class_and_method(repo):
    (repo / "loader.py").write_text(
        "class Loader:\n" + "".join(f"    {line}\n" for line in BROAD_EXCEPT.splitlines()),
        encoding="utf-8",
    )

    (finding,) = new_findings_of(repo)

    assert (finding.rule, finding.function) == ("BLE001", "Loader.load")


def test_a_smell_in_a_nested_function_is_named_by_the_innermost_one(repo):
    nested = "def outer():\n" + "".join(f"    {line}\n" for line in BROAD_EXCEPT.splitlines())
    (repo / "outer.py").write_text(nested, encoding="utf-8")

    (finding,) = new_findings_of(repo)

    assert finding.function == "outer.load"


def test_a_smell_outside_any_function_has_the_module_as_its_function(repo):
    (repo / "script.py").write_text(
        "try:\n    VALUE = 1\nexcept Exception:\n    VALUE = 0\n", encoding="utf-8"
    )

    (finding,) = new_findings_of(repo)

    assert finding.function == new_smells.OUTSIDE_FUNCTION


def test_the_function_name_does_not_move_with_the_line(repo):
    append_to_legacy(repo, MANY_PARAMETERS)
    (before,) = new_findings_of(repo)
    legacy = repo / "legacy.py"
    legacy.write_text("import os\n\n\n" + legacy.read_text(encoding="utf-8"), encoding="utf-8")

    (after,) = new_findings_of(repo)

    assert after.line == before.line + 3
    assert after.function == before.function


def test_a_renamed_file_keeps_its_old_smells_quiet(repo):
    git(repo, "mv", "legacy.py", "renamed.py")
    commit_all(repo, "rename")

    assert new_findings_of(repo) == []


def test_an_untracked_file_is_checked(repo):
    (repo / "fresh.py").write_text(BROAD_EXCEPT, encoding="utf-8")

    (finding,) = new_findings_of(repo)

    assert finding.file == "fresh.py"


def test_identical_ruff_findings_are_matched_one_for_one():
    ruff_finding = {
        "code": "PLR0913",
        "message": "Too many arguments in function definition (7 > 6)",
    }

    assert new_smells._introduced([ruff_finding, ruff_finding], [ruff_finding]) == [ruff_finding]


def test_a_checkout_without_a_default_branch_has_no_fork_point(tmp_path):
    lonely = tmp_path / "lonely"
    lonely.mkdir()
    git(lonely, "init", "-q", "-b", "agent/issue-1")
    (lonely / "a.py").write_text(MANY_PARAMETERS, encoding="utf-8")
    commit_all(lonely, "base")

    with pytest.raises(NoForkPoint, match="no default branch to compare against"):
        new_smells.python_changes(lonely)


def test_a_branch_without_history_in_common_has_no_fork_point(repo):
    git(repo, "switch", "-q", "--orphan", "unrelated")
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")
    commit_all(repo, "unrelated root")

    with pytest.raises(NoForkPoint, match="HEAD and main share no history"):
        new_smells.python_changes(repo)


def test_a_file_that_is_not_utf8_is_reported(repo):
    (repo / "latin1.py").write_bytes("NAME = 'Grüße'\n".encode("latin-1"))

    with pytest.raises(new_smells.DetectionError, match="latin1.py is not UTF-8"):
        new_findings_of(repo)


def test_a_syntax_error_is_left_to_lint_on_edit(repo):
    """Ruff reports invalid-syntax whatever --select says; it is no design smell."""
    (repo / "broken.py").write_text("def broken(:\n    pass\n", encoding="utf-8")

    assert new_findings_of(repo) == []


def test_a_file_ruff_excludes_is_not_checked(repo):
    (repo / "ruff.toml").write_text('extend-exclude = ["vendored.py"]\n', encoding="utf-8")
    (repo / "vendored.py").write_text(MANY_PARAMETERS, encoding="utf-8")

    assert new_findings_of(repo) == []


def test_a_user_level_ruff_config_does_not_change_the_thresholds(repo, tmp_path, monkeypatch):
    user_config = tmp_path / "xdg-config" / "ruff"
    user_config.mkdir(parents=True)
    (user_config / "ruff.toml").write_text(
        "[lint.pylint]\nmax-args = 9\n\n[lint.mccabe]\nmax-complexity = 30\n", encoding="utf-8"
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(user_config.parent))
    (repo / "bill.py").write_text(MANY_PARAMETERS, encoding="utf-8")

    (finding,) = new_findings_of(repo)

    assert finding.rule == "PLR0913"


def test_the_ruff_pin_matches_the_pre_commit_pin():
    """The detector's ruff and the commit hooks' ruff are one version, pinned twice."""
    requirements = (REPO_ROOT / "scripts" / "check_all.requirements.txt").read_text("utf-8")
    (pin,) = re.findall(r"^ruff==(\S+)$", requirements, re.MULTILINE)
    pre_commit = yaml.safe_load((REPO_ROOT / ".pre-commit-config.yaml").read_text("utf-8"))

    (rev,) = [
        entry["rev"]
        for entry in pre_commit["repos"]
        if entry["repo"] == "https://github.com/astral-sh/ruff-pre-commit"
    ]
    assert f"v{pin}" == rev


def test_current_findings_include_a_smell_the_fork_point_had(repo):
    (finding,) = new_smells.current_findings(repo, ["legacy.py"])

    assert (finding.rule, finding.file, finding.function) == ("C901", "legacy.py", "pick")
    assert new_findings_of(repo) == []


def test_current_findings_skip_a_path_that_is_not_a_file(repo):
    assert new_smells.current_findings(repo, ["gone.py"]) == []


def baseline_copy(tmp_path: Path, old: str, new: str) -> Path:
    """A copy of the canonical baseline instruction with old replaced by new once."""
    text = python_baseline.CANONICAL.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    copy = tmp_path / "30-python.md"
    copy.write_text(text.replace(old, new), encoding="utf-8")
    return copy


@pytest.mark.parametrize(("max_args", "flagged"), [(6, True), (7, False)])
def test_the_detector_follows_the_max_args_of_the_baseline_block(
    repo, tmp_path, monkeypatch, max_args, flagged
):
    baseline = baseline_copy(tmp_path, "max-args = 6", f"max-args = {max_args}")
    monkeypatch.setattr(python_baseline, "CANONICAL", baseline)
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")

    rules = [finding.rule for finding in new_findings_of(repo)]

    assert rules == (["PLR0913"] if flagged else [])


def test_the_detector_follows_the_max_complexity_of_the_baseline_block(repo, tmp_path, monkeypatch):
    baseline = baseline_copy(tmp_path, "max-complexity = 12", "max-complexity = 15")
    monkeypatch.setattr(python_baseline, "CANONICAL", baseline)

    assert new_smells.current_findings(repo, ["legacy.py"]) == []


@pytest.mark.parametrize(
    ("line", "key"),
    [
        ("max-complexity = 12\n", "tool.ruff.lint.mccabe.max-complexity"),
        ("max-args = 6\n", "tool.ruff.lint.pylint.max-args"),
        ("max-statements = 60\n", "tool.ruff.lint.pylint.max-statements"),
    ],
)
def test_a_baseline_block_without_a_threshold_names_the_key(repo, tmp_path, monkeypatch, line, key):
    monkeypatch.setattr(python_baseline, "CANONICAL", baseline_copy(tmp_path, line, ""))
    (repo / "new.py").write_text(MANY_PARAMETERS, encoding="utf-8")

    with pytest.raises(new_smells.DetectionError, match=f"sets no {re.escape(key)}"):
        new_findings_of(repo)


def test_a_file_without_the_baseline_block_makes_the_detector_raise(repo, tmp_path, monkeypatch):
    monkeypatch.setattr(
        python_baseline,
        "CANONICAL",
        baseline_copy(tmp_path, "<!-- python-project-baseline:start -->", ""),
    )

    with pytest.raises(new_smells.DetectionError, match="cannot read the smell thresholds"):
        new_smells.current_findings(repo, ["legacy.py"])


def test_the_canonical_baseline_sets_every_threshold():
    overrides = new_smells.threshold_overrides(python_baseline.CANONICAL)

    assert [override.split(" = ")[0] for override in overrides] == [
        "--config=lint.mccabe.max-complexity",
        "--config=lint.pylint.max-args",
        "--config=lint.pylint.max-statements",
    ]
