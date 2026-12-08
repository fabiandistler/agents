#!/usr/bin/env python3
"""Report one claude-code-action run on the job page and fail a failed run.

The agent-run workflows (the implementer and skill audit callers) ask the model to
write a short summary file. This script appends it to the step summary and
exits 1 when the summary is missing or starts with ``RUN FAILED``, so GitHub
notifies about the failed run. When the summary is missing and Claude reports
an error, the report uses a reason derived from the SDK result metadata. A
failed run prints one ``::error::`` command: GitHub turns it into a check
annotation, which the REST API serves and the step summary is not
(scripts/factory_failure.py reads it, ADR-0016).

A run that wrote no summary, or a failed one, also gets a diagnosis from the
action's execution file: the model's last message and a count of the tools it
called. Tool inputs, tool results and SDK error text can hold secrets, so they are
never printed.

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

FAILED_PREFIX = "RUN FAILED"
# The last message is model text from a public run page; a cap keeps one
# runaway answer from filling the summary.
MAX_LAST_MESSAGE = 3000
# The annotation is one line on a public run page and a dedupe key; a cap keeps
# a long summary line from swamping either.
MAX_ANNOTATION = 300
NO_SUMMARY_LINE = f"{FAILED_PREFIX}: the model step wrote no summary"
SDK_FAILURE_REASONS = {
    "error_during_execution": "Claude reported an execution error",
    "error_max_turns": "Claude reached its turn limit",
    "error_max_budget_usd": "Claude reached its spending limit",
    "error_max_structured_output_retries": "Claude exhausted its structured output retries",
}
API_FAILURE_REASONS = {
    401: "Claude API authentication failed",
    403: "Claude API permission denied",
    429: "Claude API rate limit",
    500: "Claude API internal error",
    529: "Claude API overloaded",
}

EXIT_OK = 0
EXIT_RUN_FAILED = 1
EXIT_USAGE = 2

HELP_EPILOG = """\
exit codes: 0 the run wrote a summary that does not start with RUN FAILED;
            1 the summary is missing or starts with RUN FAILED; 2 usage error.
stdout: on exit 1, one ::error:: line with the failure reason (capped).

examples:
  agent_run_report.py --summary "$RUNNER_TEMP/run-summary.md" \\
      --execution-file "$EXECUTION_FILE" --output "$GITHUB_STEP_SUMMARY"
  agent_run_report.py --summary run-summary.md --output -
"""


class UnreadableExecutionFile(Exception):
    """The execution file exists but holds no readable message list."""


def load_messages(execution_file: Path | None) -> list[dict] | None:
    """Return the action's message list, or None when the step wrote no file.

    Raises UnreadableExecutionFile when the file exists but cannot be read as
    a JSON list. Its reason names the failure, never the file's content.
    """
    if execution_file is None or not execution_file.exists():
        return None
    try:
        messages = json.loads(execution_file.read_text(encoding="utf-8"))
    except UnicodeDecodeError as error:
        raise UnreadableExecutionFile(f"not UTF-8 text (byte offset {error.start})") from error
    except json.JSONDecodeError as error:
        raise UnreadableExecutionFile(
            f"not valid JSON (line {error.lineno}, column {error.colno})"
        ) from error
    except OSError as error:
        raise UnreadableExecutionFile(error.strerror or type(error).__name__) from error
    if not isinstance(messages, list):
        raise UnreadableExecutionFile(f"a JSON {type(messages).__name__}, not a list")
    return [message for message in messages if isinstance(message, dict)]


def last_message(messages: list[dict]) -> str | None:
    """The text of a successful final result, capped for the run summary."""
    result = _final_result(messages)
    if result.get("is_error") is True or not isinstance(result.get("result"), str):
        return None
    text = result["result"].strip()
    if len(text) > MAX_LAST_MESSAGE:
        text = text[:MAX_LAST_MESSAGE] + " [truncated]"
    return text


def tool_counts(messages: list[dict]) -> tuple[Counter, Counter]:
    """Count the model's tool calls by name, and those it ran in the background.

    Any tool can take ``run_in_background`` (a subagent, a long Bash command);
    in a headless run the end of the model's turn stops all of them.
    """
    counts: Counter = Counter()
    background: Counter = Counter()
    for message in messages:
        if message.get("type") != "assistant":
            continue
        content = (message.get("message") or {}).get("content") or []
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name = str(block.get("name", "?"))
            counts[name] += 1
            tool_input = block.get("input") or {}
            if isinstance(tool_input, dict) and tool_input.get("run_in_background") is True:
                background[name] += 1
    return counts, background


def _listing(counts: Counter) -> str:
    return ", ".join(f"{name} x{count}" for name, count in sorted(counts.items()))


def diagnosis(messages: list[dict] | None, unreadable_reason: str | None = None) -> str:
    if unreadable_reason is not None:
        return f"The execution file exists but cannot be read: {unreadable_reason}.\n"
    if messages is None:
        return "No execution file: the model step did not start or did not finish.\n"
    lines = []
    counts, background = tool_counts(messages)
    if counts:
        lines.append(f"Tool calls: {_listing(counts)}.")
    else:
        lines.append("Tool calls: none.")
    if background:
        lines.append(
            f"{background.total()} tool call(s) ran in the background "
            f"({_listing(background)}): a headless run ends with the model's turn, "
            "which stops them."
        )
    text = last_message(messages)
    lines.append("")
    lines.append("Model's last message:")
    lines.append("")
    lines.append(text if text else "(none)")
    return "\n".join(lines) + "\n"


def build_report(
    summary_text: str | None,
    messages: list[dict] | None,
    unreadable_reason: str | None = None,
) -> tuple[str, int]:
    """Return the step-summary text and the exit code for one run.

    ``unreadable_reason`` is set when the execution file exists but could not
    be read; ``messages`` is then None.
    """
    if summary_text is None or not summary_text.strip():
        report = _missing_summary_line(messages) + "\n\n" + diagnosis(messages, unreadable_reason)
        return report, EXIT_RUN_FAILED
    report = summary_text if summary_text.endswith("\n") else summary_text + "\n"
    if summary_text.lstrip().startswith(FAILED_PREFIX):
        return report + "\n" + diagnosis(messages, unreadable_reason), EXIT_RUN_FAILED
    return report, EXIT_OK


def error_annotation(summary_text: str | None, messages: list[dict] | None = None) -> str | None:
    """The one ``::error::`` command for a failed run, or None for a good one."""
    if summary_text is None or not summary_text.strip():
        line = _missing_summary_line(messages)
    elif summary_text.lstrip().startswith(FAILED_PREFIX):
        line = " ".join(summary_text.strip().splitlines()[0].split())
    else:
        return None
    if len(line) > MAX_ANNOTATION:
        line = line[:MAX_ANNOTATION] + " [truncated]"
    # Workflow-command data escaping; the line holds no CR or LF by now.
    return "::error::" + line.replace("%", "%25")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Report a claude-code-action run; exit 1 if it failed.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--summary", required=True, type=Path, help="the model's summary file")
    parser.add_argument(
        "--execution-file",
        default="",
        help="the action's execution_file output; empty when the step wrote none",
    )
    parser.add_argument(
        "--output", required=True, help="file to append the report to, or - for stdout"
    )
    args = parser.parse_args(argv)

    summary_text = args.summary.read_text(encoding="utf-8") if args.summary.is_file() else None
    execution_file = Path(args.execution_file) if args.execution_file else None
    unreadable_reason = None
    try:
        messages = load_messages(execution_file)
    except UnreadableExecutionFile as error:
        # A recovery path: the report still names the run's outcome and says
        # why the diagnosis is missing.
        messages, unreadable_reason = None, str(error)
    report, code = build_report(summary_text, messages, unreadable_reason)
    annotation = error_annotation(summary_text, messages)
    if annotation is not None:
        print(annotation)

    if args.output == "-":
        sys.stdout.write(report)
    else:
        with open(args.output, "a", encoding="utf-8") as handle:
            handle.write(report)
    return code


def _final_result(messages: list[dict]) -> dict:
    return next((message for message in reversed(messages) if message.get("type") == "result"), {})


def _missing_summary_line(messages: list[dict] | None) -> str:
    result = _final_result(messages or [])
    if result.get("is_error") is not True:
        return NO_SUMMARY_LINE
    subtype = result.get("subtype")
    if subtype == "success":
        # The SDK uses subtype success for a completed turn that ended on an API error.
        status = result.get("api_error_status")
        if type(status) is int and status in API_FAILURE_REASONS:
            reason = f"{API_FAILURE_REASONS[status]} (HTTP {status})"
        else:
            reason = "Claude API request failed"
    else:
        reason = "Claude reported an execution error"
        if isinstance(subtype, str):
            reason = SDK_FAILURE_REASONS.get(subtype, reason)
    return f"{FAILED_PREFIX}: {reason}"


if __name__ == "__main__":
    sys.exit(main())
