"""The check failure a checks-red run summary shows (spec #1461, run 49589387371).

``bundle`` logs the caller's check script to ``check.log`` and records why it
was red; the fix job's run summary shows that reason and the log lines that say
what failed, capped, so a person sees the cause from the run page alone.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from conflict_merge_checks import CHECK_LOG, MAX_EXCERPT_LINES, MAX_LINE_CHARS, check_failure

REASON = "the check script exited 1"


def _log(tmp_path: Path, lines: list[str]) -> Path:
    log = tmp_path / CHECK_LOG
    log.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    return log


def _fenced(summary: str) -> list[str]:
    """The lines inside the summary's one code fence."""
    lines = summary.splitlines()
    opening = next(index for index, line in enumerate(lines) if line.startswith("```"))
    closing = lines.index(lines[opening], opening + 1)
    return lines[opening + 1 : closing]


def test_a_check_all_log_shows_its_fail_lines_details_and_summary(tmp_path):
    log = _log(
        tmp_path,
        [
            "PASS frontmatter (2s)",
            "FAIL pytest (exit 1)",
            "  | FAILED scripts/test_x.py::test_y - AssertionError",
            "  | 1 failed, 300 passed",
            "PASS zizmor (1s)",
            "summary: 1 failed (pytest), 0 missing",
        ],
    )
    summary = check_failure(log, REASON)
    assert f"Why the check was red: `{REASON}`." in summary
    assert _fenced(summary) == [
        "FAIL pytest (exit 1)",
        "  | FAILED scripts/test_x.py::test_y - AssertionError",
        "  | 1 failed, 300 passed",
        "summary: 1 failed (pytest), 0 missing",
    ]


def test_long_fail_blocks_keep_every_fail_line_and_the_last_details(tmp_path):
    first = [f"  | first detail {n}" for n in range(60)]
    second = [f"  | second detail {n}" for n in range(60)]
    lines = ["FAIL pytest (exit 1)", *first, "FAIL bats (exit 1)", *second, "summary: 2 failed"]
    shown = _fenced(check_failure(_log(tmp_path, lines), REASON))
    assert len(shown) <= MAX_EXCERPT_LINES
    for kept in ("FAIL pytest (exit 1)", "FAIL bats (exit 1)", "summary: 2 failed"):
        assert kept in shown
    # The end of a failing check's output names the failure; the start is setup noise.
    assert first[-1] in shown and second[-1] in shown
    assert first[0] not in shown


def test_a_log_without_fail_lines_shows_its_last_lines(tmp_path):
    lines = [f"make: step {n}" for n in range(100)]
    summary = check_failure(_log(tmp_path, lines), REASON)
    assert f"last {MAX_EXCERPT_LINES} of 100 lines" in summary
    assert _fenced(summary) == lines[-MAX_EXCERPT_LINES:]


def test_long_lines_are_cut(tmp_path):
    (shown,) = _fenced(check_failure(_log(tmp_path, ["x" * 5000]), REASON))
    assert len(shown) <= MAX_LINE_CHARS + 1


def test_a_fence_in_the_log_does_not_end_the_code_block(tmp_path):
    lines = ["FAIL docs (exit 1)", "  | ````", "  | # heading", "summary: 1 failed"]
    assert _fenced(check_failure(_log(tmp_path, lines), REASON)) == lines


@pytest.mark.parametrize("reason", [None, 7, "two\nlines"])
def test_a_reason_the_bundle_step_did_not_write_is_not_shown(tmp_path, reason):
    summary = check_failure(_log(tmp_path, ["FAIL a (exit 1)"]), reason)
    assert "Why the check was red: no reason recorded." in summary
    assert "two" not in summary


def test_a_long_reason_is_cut(tmp_path):
    summary = check_failure(_log(tmp_path, ["FAIL a (exit 1)"]), "x" * 5000)
    (line,) = [line for line in summary.splitlines() if line.startswith("Why")]
    assert len(line) <= MAX_LINE_CHARS + 30


def test_a_missing_log_is_named(tmp_path):
    summary = check_failure(tmp_path / CHECK_LOG, REASON)
    assert f"No {CHECK_LOG} was written." in summary
    assert "```" not in summary


def test_a_block_with_a_budget_of_one_keeps_its_last_detail_line(tmp_path):
    # 19 blocks and a summary leave (40 - 19 - 1) // 19 == 1 detail line per block.
    lines = []
    for n in range(19):
        lines += [f"FAIL check{n} (exit 1)", f"  | setup {n}", f"  | check{n} failed here"]
    lines.append("summary: 19 failed")
    shown = _fenced(check_failure(_log(tmp_path, lines), REASON))
    for n in range(19):
        assert f"  | check{n} failed here" in shown
        assert f"  | setup {n}" not in shown
    assert not [line for line in shown if "omitted" in line]
    assert len(shown) <= MAX_EXCERPT_LINES


def test_the_omitted_marker_appears_when_the_budget_is_two(tmp_path):
    # (40 - 12 - 1) // 12 == 2: the marker and the last detail line.
    lines = []
    for n in range(12):
        lines += [f"FAIL check{n} (exit 1)", "  | a", "  | b", f"  | check{n} failed here"]
    lines.append("summary: 12 failed")
    shown = _fenced(check_failure(_log(tmp_path, lines), REASON))
    assert shown[:3] == ["FAIL check0 (exit 1)", "  (2 lines omitted)", "  | check0 failed here"]


def test_the_summary_line_survives_more_fail_lines_than_the_cap(tmp_path):
    lines = [f"FAIL check{n} (exit 1)" for n in range(MAX_EXCERPT_LINES + 10)]
    lines.append("summary: 50 failed")
    shown = _fenced(check_failure(_log(tmp_path, lines), REASON))
    assert len(shown) == MAX_EXCERPT_LINES
    assert shown[-1] == "summary: 50 failed"
    assert shown[0] == "FAIL check0 (exit 1)"


@pytest.mark.parametrize(
    ("reason", "shown"),
    [
        (
            "the check script changed [x](https://e.test)",
            "`the check script changed [x](https://e.test)`",
        ),
        ("the check script rewrote a`b", "`` the check script rewrote a`b ``"),
    ],
)
def test_the_reason_renders_as_inline_code(tmp_path, reason, shown):
    summary = check_failure(_log(tmp_path, ["FAIL a (exit 1)"]), reason)
    assert f"Why the check was red: {shown}." in summary
