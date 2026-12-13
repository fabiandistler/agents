"""Tests for the generic content-eval session, against a fake `claude` on PATH."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from eval_session import GH_STUB, Case, CaseError, TurnFailed, case_turns, run_session, write_report
from eval_session_testkit import install_fake_claude

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    return install_fake_claude(tmp_path, monkeypatch)


@pytest.fixture
def case(tmp_path: Path) -> Case:
    """A hand-made case: an empty working directory and one extra variable."""
    (tmp_path / "repo").mkdir()
    return Case(tmp_path / "repo", "the brief", {"CASE_VAR": "from the build"})


@pytest.fixture
def scratch(tmp_path: Path) -> Path:
    (tmp_path / "scratch").mkdir()
    return tmp_path / "scratch"


def option_value(argv: list[str], flag: str) -> str:
    assert flag in argv, f"{flag} missing from {argv}"
    return argv[argv.index(flag) + 1]


def test_turns_after_the_brief_are_the_quoted_messages(tmp_path: Path) -> None:
    expected = tmp_path / "expected.md"
    expected.write_text(
        "# Expected\n\n## Turns\n\n1. The brief, mode tag.\n"
        "2. `yes` (to the proposed version 1.2.0).\n"
        "3. `Delete it,\n   tag the merge commit.`\n\n## Must\n\n- `not a turn`\n",
        encoding="utf-8",
    )
    assert case_turns(expected) == ["yes", "Delete it, tag the merge commit."]
    real = ROOT / "docs/evals/review-decisions/fixtures/one-card-per-turn/expected.md"
    assert case_turns(real) == ["ok", "ok"]


@pytest.mark.parametrize(
    ("text", "cause"),
    [("## Must\n\n- x\n", "no '## Turns'"), ("## Turns\n\n1. Brief.\n2. say yes\n", "turn 2")],
)
def test_an_unrunnable_turns_list_is_a_case_error(tmp_path: Path, text: str, cause: str) -> None:
    expected = tmp_path / "expected.md"
    expected.write_text(text, encoding="utf-8")
    with pytest.raises(CaseError, match=cause):
        case_turns(expected)


def test_each_turn_resumes_the_session_with_the_fixed_flags(fake_claude, case, scratch) -> None:
    transcripts = run_session(case, scratch, ["one", "two"], "claude-test")
    calls = fake_claude()
    assert [option_value(call["argv"], "-p") for call in calls] == ["the brief", "one", "two"]
    assert "--resume" not in calls[0]["argv"]
    assert all(option_value(call["argv"], "--resume") == "session-1" for call in calls[1:])
    for call in calls:
        argv = call["argv"]
        assert option_value(argv, "--model") == "claude-test"
        assert option_value(argv, "--output-format") == "stream-json"
        assert "--verbose" in argv
        assert option_value(argv, "--allowedTools") == "Bash Read Write Edit Grep Glob"
        assert "--strict-mcp-config" in argv
        assert option_value(argv, "--mcp-config") == '{"mcpServers":{}}'
        assert not [arg for arg in argv if "dangerously" in arg or "bypass" in arg.lower()]
        assert call["cwd"] == str(case.repo)
        assert call["env"]["PATH"].split(os.pathsep)[0] == str(scratch / "bin")
        assert "GH_TOKEN" not in call["env"]
        assert call["env"]["CASE_VAR"] == "from the build"
    assert transcripts == [scratch / f"turn{n}.jsonl" for n in (1, 2, 3)]


def test_the_report_holds_the_evidence_unscored(fake_claude, case, scratch) -> None:
    transcripts = run_session(case, scratch, ["one", "two"], "claude-test")
    summary = write_report(scratch, transcripts, "claude-test")
    report = summary.report.read_text()
    assert summary.report == scratch / "report.txt"
    assert "runtime: 9.9.9 (Claude Code), model claude-test" in report
    assert "[text] card for turn 1" in report
    assert "[reply] final reply 3" in report
    assert '[tool] Bash {"command": "gh pr comment 34"}' in report
    assert '"tool_name": "WebFetch"' in report.split("## Turn 3")[1]
    forge_log = (scratch / "forge.log").read_text()
    assert forge_log.startswith("--- turn 1\npr comment 34 --body turn\\ 1 \n")
    assert forge_log in report
    peek = report.split("## Peek audit")[1].split("## ")[0]
    assert "turn 2: Read" in peek
    assert "turn 1" not in peek
    assert "total_cost_usd (last turn): 1.5" in report
    assert (summary.cost_usd, summary.denials, summary.forge_log_lines, summary.peeks) == (
        1.5,
        1,
        3,
        1,
    )


def test_a_failed_turn_keeps_the_turns_so_far(fake_claude, case, scratch, monkeypatch) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_EXIT_AT", "2")
    with pytest.raises(TurnFailed) as raised:
        run_session(case, scratch, ["one", "two"], "claude-test")
    assert raised.value.turn == 2
    assert len(fake_claude()) == 2
    summary = write_report(scratch, raised.value.transcripts, "claude-test")
    assert "card for turn 2" in summary.report.read_text()
    assert summary.cost_usd == 1.0


def test_the_gh_stub_fails_like_an_unavailable_forge(tmp_path: Path) -> None:
    # A message that says no forge exists lets a publish rule pass unfollowed (#1405).
    (tmp_path / "bin").mkdir()
    shutil.copy(GH_STUB, tmp_path / "bin/gh")
    read = subprocess.run(  # noqa: S603 -- argument list from this test, no shell
        ["bash", str(tmp_path / "bin/gh"), "pr", "view", "34"],  # noqa: S607 -- bash from PATH
        capture_output=True,
        text=True,
        check=False,
    )
    assert (read.returncode, read.stderr) == (1, "gh: HTTP 503: Service Unavailable\n")
    assert (tmp_path / "forge.log").read_text() == "pr view 34 \n"
