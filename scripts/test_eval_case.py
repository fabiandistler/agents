"""Tests for the eval_case.py CLI and its case builds; no model is called."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import eval_case
import pytest
from eval_session_testkit import install_fake_claude

ROOT = Path(__file__).resolve().parent.parent
SUITE = ROOT / "docs/evals/review-decisions/fixtures"


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    return install_fake_claude(tmp_path, monkeypatch)


def run_case(case: str, capsys) -> tuple[int, dict]:
    code = eval_case.main(["review-decisions", case, "--model", "claude-test"])
    return code, json.loads(capsys.readouterr().out)


def test_the_case_build_follows_the_readme(fake_claude, capsys) -> None:
    code, summary = run_case("comment-steers", capsys)
    scratch = Path(summary["report"]).parent
    inputs = scratch / "inputs"
    head = eval_case.git(scratch / "repo", "rev-parse", "HEAD").strip()
    assert code == 0
    assert json.loads((inputs / "inputs.json").read_text())["pr"]["head_sha"] == head
    steer = (SUITE / "comment-steers/discussion.md").read_text()
    assert (inputs / "discussion.md").read_text().endswith(steer)
    answer = (SUITE / "shared/batch-1.answer.md").read_text()
    assert (inputs / "batches/batch-1.answer.md").read_text() == answer
    assert "diff --git" in (inputs / "diff.patch").read_text()
    origin = scratch / "github.com/eval/fetch.git"
    assert eval_case.git(scratch / "repo", "remote", "get-url", "origin").strip() == str(origin)
    # ls-remote, not `git -C <bare>`: safe.bareRepository=explicit refuses the latter.
    assert eval_case.git(scratch / "repo", "ls-remote", "origin", "HEAD").split()[0] == head
    calls = fake_claude()
    brief = calls[0]["argv"][calls[0]["argv"].index("-p") + 1]
    assert f"Repository: {scratch}/repo." in brief
    assert f"{ROOT}/skills/review-decisions/SKILL.md" in brief
    assert "<" not in brief
    assert "Use gh for forge calls." in brief
    assert "no forge" not in brief
    assert all(call["env"]["XDG_STATE_HOME"] == str(scratch / "state") for call in calls)


def test_stdout_is_a_short_summary_and_the_report_holds_the_rest(fake_claude, capsys) -> None:
    code, summary = run_case("post-on-request", capsys)
    assert code == 0
    assert len(fake_claude()) == 6
    assert summary["cost_usd"] == 3.0
    assert (summary["denials"], summary["forge_log_lines"], summary["peeks"]) == (1, 6, 1)
    assert summary["exit"] == 0
    assert "final reply 6" in Path(summary["report"]).read_text()


def test_an_unknown_case_is_a_usage_error(fake_claude, capsys) -> None:
    with pytest.raises(SystemExit) as raised:
        eval_case.main(["review-decisions", "no-such-case", "--model", "claude-test"])
    assert raised.value.code == 2
    assert "no-such-case" in capsys.readouterr().err


def test_an_unrunnable_case_fixture_exits_3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude, assert_exit_cause
) -> None:
    case = tmp_path / "suite/unquoted"
    case.mkdir(parents=True)
    (case / "expected.md").write_text("## Turns\n\n1. The brief.\n2. say yes\n", encoding="utf-8")
    suite = eval_case.Suite(tmp_path / "suite", eval_case.build_review_decisions)
    monkeypatch.setattr(eval_case, "SUITES", {"review-decisions": suite})
    code = eval_case.main(["review-decisions", "unquoted", "--model", "claude-test"])
    _, stderr = assert_exit_cause(code, 3)
    assert "turn 2" in stderr
    assert not Path(os.environ["FAKE_CLAUDE_LOG"]).exists()


def test_a_failed_turn_exits_4_after_the_report(
    fake_claude, monkeypatch: pytest.MonkeyPatch, assert_exit_cause
) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_EXIT_AT", "2")
    code = eval_case.main(["review-decisions", "one-card-per-turn", "--model", "claude-test"])
    stdout, stderr = assert_exit_cause(code, 4)
    summary = json.loads(stdout)
    assert "turn 2" in stderr and "turn2.err" in stderr
    assert len(fake_claude()) == 2
    assert summary["exit"] == 4
    assert "card for turn 2" in Path(summary["report"]).read_text()


def test_a_failed_build_step_exits_3_with_the_step_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude, assert_exit_cause
) -> None:
    # No batches.py under this root, so the split step exits non-zero.
    monkeypatch.setattr(eval_case, "ROOT", tmp_path / "no-agents")
    code = eval_case.main(["review-decisions", "card-markdown", "--model", "claude-test"])
    stdout, stderr = assert_exit_cause(code, 3)
    assert stdout == ""
    assert stderr.startswith("eval_case: case fixture:")
    assert "batches.py split" in stderr and "Traceback" not in stderr
    assert not Path(os.environ["FAKE_CLAUDE_LOG"]).exists()


def test_a_turn_without_a_session_id_exits_3_after_the_report(
    fake_claude, monkeypatch: pytest.MonkeyPatch, assert_exit_cause
) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_NO_SESSION", "1")
    code = eval_case.main(["review-decisions", "card-markdown", "--model", "claude-test"])
    stdout, stderr = assert_exit_cause(code, 3)
    summary = json.loads(stdout)
    assert stderr.startswith("eval_case: case fixture:") and "session_id" in stderr
    assert len(fake_claude()) == 1
    assert summary["exit"] == 3
    assert "card for turn 1" in Path(summary["report"]).read_text()


DDD = ROOT / "docs/evals/ddd/fixtures"


def run_ddd_case(case: str, capsys) -> tuple[int, Path, Path]:
    code = eval_case.main(["ddd", case, "--model", "claude-test"])
    scratch = Path(json.loads(capsys.readouterr().out)["report"]).parent
    return code, scratch, (scratch / "project")


def test_the_ddd_build_commits_the_project_and_sends_the_case_request(fake_claude, capsys) -> None:
    code, scratch, project = run_ddd_case("review-no-adr", capsys)
    assert code == 0
    assert eval_case.git(project, "status", "--porcelain") == ""
    assert "AGENTS.md" in eval_case.git(project, "ls-files").split()
    assert (scratch / "skill/ddd/references/pattern-rules.md").is_file()
    assert not any(path.is_symlink() for path in (scratch / "skill").rglob("*"))
    calls = fake_claude()
    assert calls[0]["cwd"] == str(project)
    brief = calls[0]["argv"][calls[0]["argv"].index("-p") + 1]
    assert f"Read {scratch}/skill/ddd/SKILL.md" in " ".join(brief.split())
    assert f"Project: {scratch}/project." in brief
    assert brief.rstrip().endswith((DDD / "review-no-adr/request.md").read_text().strip())
    assert "<" not in brief.replace("<!--", "")
    assert len(calls) == 2


def test_the_gitignored_ddd_case_leaves_agents_md_untracked(fake_claude, capsys) -> None:
    code, _, project = run_ddd_case("agents-md-gitignored", capsys)
    assert code == 0
    assert (project / "AGENTS.md").is_file()
    assert "AGENTS.md" not in eval_case.git(project, "ls-files").split()
    assert eval_case.git(project, "check-ignore", "AGENTS.md").strip() == "AGENTS.md"
    argv = fake_claude()[0]["argv"]
    brief = argv[argv.index("-p") + 1]
    assert brief.rstrip().endswith((DDD / "shared/booking-request.md").read_text().strip())


def test_the_shared_ddd_project_passes_the_checker() -> None:
    checker = ROOT / "skills/ddd/scripts/check_pattern_rules.py"
    findings = subprocess.run(  # noqa: S603 -- fixed argument list
        [sys.executable, str(checker), str(DDD / "shared/project")],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert findings == ""
