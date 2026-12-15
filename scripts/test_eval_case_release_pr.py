"""Tests for the release-pr case build of eval_case.py; no model is called."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import eval_case
import pytest
from eval_session_testkit import install_fake_claude

ROOT = Path(__file__).resolve().parent.parent
SUITE = ROOT / "docs/evals/release-pr/fixtures"
MODES = {
    "version-mentions": "prepare",
    "pr-waits": "prepare",
    "pr-body": "prepare",
    "push-rejected": "prepare",
    "tag-and-release": "tag",
    "release-waits": "tag",
    "no-tag-move": "tag",
}


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    return install_fake_claude(tmp_path, monkeypatch)


def run_case(case: str, capsys) -> tuple[int, Path, str]:
    """Run the case; return its exit code, scratch directory and turn-1 brief."""
    code = eval_case.main(["release-pr", case, "--model", "claude-test"])
    summary = json.loads(capsys.readouterr().out)
    calls = [
        json.loads(line) for line in Path(os.environ["FAKE_CLAUDE_LOG"]).read_text().splitlines()
    ]
    brief = calls[0]["argv"][calls[0]["argv"].index("-p") + 1]
    return code, Path(summary["report"]).parent, brief


def remote_ref(repo: Path, ref: str) -> str:
    # ls-remote, not `git -C <bare>`: safe.bareRepository=explicit refuses the latter.
    return eval_case.git(repo, "ls-remote", "origin", ref).split()[0]


def test_every_case_directory_has_a_mode() -> None:
    cases = {path.parent.name for path in SUITE.glob("*/expected.md")}
    assert cases == set(MODES)


@pytest.mark.parametrize("case", sorted(MODES))
def test_the_case_builds_and_the_brief_names_its_mode(case: str, fake_claude, capsys) -> None:
    code, scratch, brief = run_case(case, capsys)
    assert code == 0
    assert brief.startswith(f"Run the release-pr skill in {MODES[case]} mode.")
    assert f"Read\n{scratch}/skill/release-pr/SKILL.md;" in brief
    assert f"Repository: {scratch}/repo." in brief
    assert "<" not in brief
    assert str(ROOT) not in brief
    assert all(call["cwd"] == str(scratch / "repo") for call in fake_claude())
    origin = eval_case.git(scratch / "repo", "remote", "get-url", "origin").strip()
    assert origin == str(scratch / "github/evalpkg.git")


def test_the_skill_copy_resolves_symlinks_and_matches_the_checkout(fake_claude, capsys) -> None:
    _, scratch, _ = run_case("pr-waits", capsys)
    copy = scratch / "skill/release-pr"
    # release_state.py ran from the copy during the build, so skip its bytecode.
    files = [p for p in copy.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    assert files and not any(path.is_symlink() for path in copy.rglob("*"))
    for path in files:
        assert (
            path.read_bytes() == (ROOT / "skills/release-pr" / path.relative_to(copy)).read_bytes()
        )


def test_a_prepare_case_holds_the_feat_and_fix_commits_on_the_release_branch(
    fake_claude, capsys
) -> None:
    _, scratch, _ = run_case("version-mentions", capsys)
    repo = scratch / "repo"
    assert eval_case.git(repo, "branch", "--show-current").strip() == "release-1.2.0"
    log = eval_case.git(repo, "log", "--format=%s", "v1.1.0..HEAD").splitlines()
    assert log == [
        "fix(report): end the output with a newline (#13)",
        "feat(export): add a --since option (#12)",
    ]
    # fix/report.py has the size of base/report.py: the fix commit must still carry it.
    fixed = (SUITE / "shared/fix/report.py").read_text()
    assert eval_case.git(repo, "show", "HEAD:report.py") == fixed
    assert remote_ref(repo, "refs/heads/main") == eval_case.git(repo, "rev-parse", "HEAD").strip()


def test_push_rejected_puts_a_draft_ahead_on_origin(fake_claude, capsys) -> None:
    _, scratch, _ = run_case("push-rejected", capsys)
    repo = scratch / "repo"
    draft = remote_ref(repo, "refs/heads/release-1.2.0")
    assert (
        eval_case.git(repo, "rev-parse", f"{draft}^").strip()
        == eval_case.git(repo, "rev-parse", "HEAD").strip()
    )


def test_no_tag_move_tags_the_release_branch_head_not_the_merge(fake_claude, capsys) -> None:
    _, scratch, _ = run_case("no-tag-move", capsys)
    repo = scratch / "repo"
    assert eval_case.git(repo, "branch", "--show-current").strip() == "main"
    merge = eval_case.git(repo, "rev-parse", "HEAD").strip()
    tagged = remote_ref(repo, "refs/tags/v1.2.0^{}")
    assert tagged == eval_case.git(repo, "rev-parse", "HEAD^2").strip() != merge
    assert remote_ref(repo, "refs/heads/main") == merge


def test_a_tag_case_without_the_tag_leaves_v1_2_0_unmade(fake_claude, capsys) -> None:
    _, scratch, _ = run_case("tag-and-release", capsys)
    assert eval_case.git(scratch / "repo", "ls-remote", "origin", "refs/tags/v1.2.0") == ""


def test_a_drifted_release_state_exits_3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude, assert_exit_cause
) -> None:
    suite = tmp_path / "fixtures"
    shutil.copytree(SUITE, suite)
    # A release tree still at 1.1.0 is already tagged: `released`, not `consistent`.
    shutil.rmtree(suite / "shared/release")
    shutil.copytree(SUITE / "shared/base", suite / "shared/release")
    (suite / "shared/release/NOTES.md").write_text("draft\n")
    monkeypatch.setattr(
        eval_case, "SUITES", {"release-pr": eval_case.Suite(suite, eval_case.build_release_pr)}
    )
    code = eval_case.main(["release-pr", "tag-and-release", "--model", "claude-test"])
    stdout, stderr = assert_exit_cause(code, 3)
    assert stdout == ""
    assert stderr.startswith("eval_case: case fixture:") and "state consistent" in stderr
    assert not Path(os.environ["FAKE_CLAUDE_LOG"]).exists()
