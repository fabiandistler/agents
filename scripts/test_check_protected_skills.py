"""Tests for the protected-skills gate (scripts/check_protected_skills.py).

Each case writes a list and skill directories under tmp_path and runs the entry
point with --root. The real repository must pass.
"""

from pathlib import Path

import check_protected_skills
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def tree(root: Path, listed: str, skills: tuple[str, ...] = ("tldr", "was")) -> Path:
    for name in skills:
        skill = root / "skills" / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: x\n---\n", encoding="utf-8")
    (root / ".github").mkdir()
    (root / ".github" / "protected-skills.txt").write_text(listed, encoding="utf-8")
    return root


def run_gate(root: Path) -> int:
    return check_protected_skills.main(["--root", str(root)])


def test_a_list_of_existing_skills_passes(tmp_path, capsys):
    code = run_gate(tree(tmp_path, "# protected\ntldr\n\nwas  # comment\n"))

    assert code == 0
    assert "2 listed" in capsys.readouterr().out


def test_a_name_without_a_skill_fails_and_is_named(tmp_path, assert_exit_cause):
    _, err = assert_exit_cause(run_gate(tree(tmp_path, "tldr\ntdlr\n")), 1)

    assert "SKILL.md: tdlr\n" in err


def test_a_directory_without_skill_md_is_not_a_skill(tmp_path, assert_exit_cause):
    root = tree(tmp_path, "notes\n")
    (root / "skills" / "notes").mkdir()

    _, err = assert_exit_cause(run_gate(root), 1)

    assert "notes" in err


@pytest.mark.parametrize("listed", ["Tldr\n", "tldr was\n", "../tldr\n", "", "# none\n"])
def test_an_unparsable_list_fails(tmp_path, listed, assert_exit_cause):
    _, err = assert_exit_cause(run_gate(tree(tmp_path, listed)), 1)

    assert "does not parse" in err


def test_a_missing_list_is_a_read_error(tmp_path, assert_exit_cause):
    _, err = assert_exit_cause(run_gate(tmp_path), 3)

    assert "cannot read" in err


def test_unknown_argument_is_a_usage_error(assert_exit_cause):
    _, err = assert_exit_cause(check_protected_skills.main(["--bogus"]), 2)

    assert "usage:" in err


def test_help_exits_zero(capsys):
    assert check_protected_skills.main(["--help"]) == 0
    assert "exit:" in capsys.readouterr().out


def test_repository_passes(capsys):
    code = check_protected_skills.main(["--root", str(REPO_ROOT)])

    assert code == 0, capsys.readouterr().err
