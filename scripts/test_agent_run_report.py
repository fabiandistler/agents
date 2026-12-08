"""Tests for agent_run_report.py: the report of one claude-code-action run."""

import json
import re
from pathlib import Path

import agent_run_report as report
import pytest


def _assistant(*tools: dict) -> dict:
    return {
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", **tool} for tool in tools]},
    }


def _write_execution(tmp_path: Path, messages) -> Path:
    path = tmp_path / "claude-execution-output.json"
    path.write_text(json.dumps(messages), encoding="utf-8")
    return path


def test_a_good_summary_passes_through_without_diagnosis():
    text, code = report.build_report("Issue #1\nPR opened", [{"type": "result", "result": "x"}])
    assert code == report.EXIT_OK
    assert text == "Issue #1\nPR opened\n"


def test_a_failed_summary_fails_and_is_diagnosed():
    messages = [
        _assistant({"name": "Bash", "input": {}}),
        {"type": "result", "result": "Claim 500"},
    ]
    text, code = report.build_report("RUN FAILED: claim (HTTP 500)\n", messages)
    assert code == report.EXIT_RUN_FAILED
    assert text.startswith("RUN FAILED: claim (HTTP 500)\n")
    assert "Claim 500" in text and "Bash x1" in text


def test_a_blank_summary_counts_as_missing():
    text, code = report.build_report("  \n", None)
    assert code == report.EXIT_RUN_FAILED
    assert "wrote no summary" in text
    assert "No execution file" in text


def test_background_subagents_are_counted_and_named():
    messages = [
        _assistant(
            {"name": "Agent", "input": {"run_in_background": True}},
            {"name": "Agent", "input": {"run_in_background": False}},
            {"name": "Task", "input": {"run_in_background": True}},
        ),
        {"type": "result", "result": "Waiting for the reviewers."},
    ]
    text, code = report.build_report(None, messages)
    assert code == report.EXIT_RUN_FAILED
    assert "Agent x2, Task x1" in text
    assert "2 tool call(s) ran in the background (Agent x1, Task x1)" in text
    assert "Waiting for the reviewers." in text


def test_a_background_bash_call_is_named_in_the_diagnosis():
    messages = [
        _assistant({"name": "Bash", "input": {"command": "x", "run_in_background": True}}),
        {"type": "result", "result": "Checks are running."},
    ]
    text, code = report.build_report(None, messages)
    assert code == report.EXIT_RUN_FAILED
    assert "1 tool call(s) ran in the background (Bash x1)" in text
    assert "headless run ends with the model's turn" in text


@pytest.mark.parametrize("bash_input", [{"run_in_background": False}, {}])
def test_a_foreground_bash_call_is_no_background_finding(bash_input):
    messages = [_assistant({"name": "Bash", "input": bash_input})]
    text, code = report.build_report(None, messages)
    assert code == report.EXIT_RUN_FAILED
    assert "Bash x1" in text
    assert "ran in the background" not in text


def test_tool_inputs_never_reach_the_report():
    secret_input = {"command": "echo ghs_secretvalue", "run_in_background": False}
    messages = [_assistant({"name": "Bash", "input": secret_input}), {"type": "result"}]
    text, _ = report.build_report(None, messages)
    assert "ghs_secretvalue" not in text
    assert "(none)" in text, "a result without text reads as no last message"


def test_the_last_message_is_capped():
    long_text = "x" * (report.MAX_LAST_MESSAGE + 50)
    text, _ = report.build_report(None, [{"type": "result", "result": long_text}])
    assert "[truncated]" in text
    assert "x" * (report.MAX_LAST_MESSAGE + 1) not in text


def test_an_absent_execution_file_reads_as_none(tmp_path):
    assert report.load_messages(tmp_path / "missing.json") is None
    assert report.load_messages(None) is None


UNREADABLE_CASES = [
    pytest.param(b"{not json", "not valid JSON (line 1, column 2)", id="corrupt-json"),
    pytest.param(b'{"a": 1}', "a JSON dict, not a list", id="non-list-json"),
    pytest.param(b"[\xff\xfe]", "not UTF-8 text (byte offset 1)", id="undecodable-bytes"),
]


@pytest.mark.parametrize(("content", "reason"), UNREADABLE_CASES)
def test_an_unreadable_execution_file_raises_with_its_reason(tmp_path, content, reason):
    broken = tmp_path / "broken.json"
    broken.write_bytes(content)
    with pytest.raises(report.UnreadableExecutionFile, match=re.escape(reason)):
        report.load_messages(broken)


@pytest.mark.parametrize("summary_text", [None, "RUN FAILED: tests red\n"])
@pytest.mark.parametrize(("content", "reason"), UNREADABLE_CASES)
def test_main_reports_an_unreadable_execution_file_distinctly(
    tmp_path, capsys, summary_text, content, reason
):
    summary = tmp_path / "run-summary.md"
    if summary_text is not None:
        summary.write_text(summary_text, encoding="utf-8")
    execution = tmp_path / "claude-execution-output.json"
    execution.write_bytes(content)
    output = tmp_path / "step-summary.md"
    argv = ["--summary", str(summary), "--execution-file", str(execution), "--output", str(output)]

    assert report.main(argv) == report.EXIT_RUN_FAILED

    text = output.read_text(encoding="utf-8")
    assert f"The execution file exists but cannot be read: {reason}." in text
    assert "No execution file" not in text
    assert "Traceback" not in capsys.readouterr().err


def test_main_still_reports_a_missing_execution_file(tmp_path):
    output = tmp_path / "step-summary.md"
    argv = [
        "--summary",
        str(tmp_path / "absent.md"),
        "--execution-file",
        str(tmp_path / "missing.json"),
        "--output",
        str(output),
    ]
    assert report.main(argv) == report.EXIT_RUN_FAILED
    text = output.read_text(encoding="utf-8")
    assert "No execution file: the model step did not start or did not finish." in text
    assert "cannot be read" not in text


def test_main_appends_to_the_output_and_returns_the_exit_code(tmp_path):
    summary = tmp_path / "run-summary.md"
    summary.write_text("Audit done: 0 error\n", encoding="utf-8")
    output = tmp_path / "step-summary.md"
    output.write_text("earlier step\n", encoding="utf-8")
    code = report.main(["--summary", str(summary), "--execution-file", "", "--output", str(output)])
    assert code == report.EXIT_OK
    assert output.read_text(encoding="utf-8") == "earlier step\nAudit done: 0 error\n"


def test_main_fails_without_a_summary_file(tmp_path):
    execution = _write_execution(tmp_path, [{"type": "result", "result": "Ended early."}])
    output = tmp_path / "step-summary.md"
    code = report.main(
        [
            "--summary",
            str(tmp_path / "absent.md"),
            "--execution-file",
            str(execution),
            "--output",
            str(output),
        ]
    )
    assert code == report.EXIT_RUN_FAILED
    assert "Ended early." in output.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("sdk_fields", "reason"),
    [
        ({"subtype": "success"}, "Claude API request failed"),
        (
            {"subtype": "success", "api_error_status": 429},
            "Claude API rate limit (HTTP 429)",
        ),
        (
            {"subtype": "success", "api_error_status": "private provider input"},
            "Claude API request failed",
        ),
        ({"subtype": "error_max_turns"}, "Claude reached its turn limit"),
    ],
)
def test_missing_summary_reports_a_safe_sdk_failure(tmp_path, capsys, sdk_fields, reason):
    execution = _write_execution(
        tmp_path,
        [
            {
                "type": "result",
                "is_error": True,
                "result": "private provider result",
                "errors": ["private provider errors"],
                **sdk_fields,
            }
        ],
    )
    output = tmp_path / "step-summary.md"
    code = report.main(
        [
            "--summary",
            str(tmp_path / "absent.md"),
            "--execution-file",
            str(execution),
            "--output",
            str(output),
        ]
    )
    assert code == report.EXIT_RUN_FAILED
    assert capsys.readouterr().out == f"::error::RUN FAILED: {reason}\n"
    text = output.read_text(encoding="utf-8")
    assert text.startswith(f"RUN FAILED: {reason}\n")
    assert "private provider" not in text


@pytest.mark.parametrize("missing_flag", ["--summary", "--output"])
def test_main_rejects_a_missing_required_flag_and_writes_nothing(
    tmp_path, assert_exit_cause, missing_flag
):
    summary = tmp_path / "run-summary.md"
    summary.write_text("Audit done: 0 error\n", encoding="utf-8")
    output = tmp_path / "step-summary.md"
    output.write_text("earlier step\n", encoding="utf-8")
    flags = {"--summary": str(summary), "--output": str(output)}
    del flags[missing_flag]
    argv = [part for flag, value in flags.items() for part in (flag, value)]

    with pytest.raises(SystemExit) as exit_info:
        report.main(argv)

    stdout, stderr = assert_exit_cause(exit_info.value.code, report.EXIT_USAGE)
    assert stdout == ""
    assert missing_flag in stderr
    assert output.read_text(encoding="utf-8") == "earlier step\n"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["run-summary.md", "step-summary.md"]


@pytest.mark.parametrize(
    ("summary_text", "expected"),
    [
        ("RUN FAILED: claim (HTTP 500)\nmore\n", "::error::RUN FAILED: claim (HTTP 500)"),
        ("  RUN FAILED:   tabs\tand  spaces\n", "::error::RUN FAILED: tabs and spaces"),
        ("RUN FAILED: 100% broken", "::error::RUN FAILED: 100%25 broken"),
        (None, f"::error::{report.NO_SUMMARY_LINE}"),
        (" \n", f"::error::{report.NO_SUMMARY_LINE}"),
    ],
)
def test_a_failed_run_gets_one_single_line_error_annotation(summary_text, expected):
    assert report.error_annotation(summary_text) == expected


def test_a_good_run_gets_no_error_annotation():
    assert report.error_annotation("Issue #1\nPR opened\n") is None


def test_the_error_annotation_is_capped():
    annotation = report.error_annotation("RUN FAILED: " + "x" * report.MAX_ANNOTATION)
    assert annotation is not None and annotation.endswith(" [truncated]")
    assert len(annotation) == len("::error::") + report.MAX_ANNOTATION + len(" [truncated]")


@pytest.mark.parametrize(
    ("summary_text", "code", "error_lines"),
    [
        ("Audit done: 0 error\n", report.EXIT_OK, []),
        ("RUN FAILED: tests red\n", report.EXIT_RUN_FAILED, ["::error::RUN FAILED: tests red"]),
        (None, report.EXIT_RUN_FAILED, [f"::error::{report.NO_SUMMARY_LINE}"]),
    ],
)
def test_main_prints_exactly_one_error_line_only_for_a_failed_run(
    tmp_path, capsys, summary_text, code, error_lines
):
    summary = tmp_path / "run-summary.md"
    if summary_text is not None:
        summary.write_text(summary_text, encoding="utf-8")
    output = tmp_path / "step-summary.md"
    argv = ["--summary", str(summary), "--execution-file", "", "--output", str(output)]

    assert report.main(argv) == code

    # EXIT_RUN_FAILED is exempt from the stderr cause: its ::error:: line on
    # stdout becomes a check annotation that factory_failure.py reads (ADR-0016).
    stdout = capsys.readouterr().out.splitlines()
    assert stdout == error_lines
    assert "::error::" not in output.read_text(encoding="utf-8")
