"""The caller's check script in the Conflict merge task (spec #1461, ADR-0040).

``conflict_merge_push.py bundle`` runs it over the staged resolution in the
fix job, after the scope checks and before the commit, and appends its output
to ``WORK_DIR/check.log``. The script runs code the model edited, so a change
it makes outside the conflicted paths, or a second rewrite, counts as red.
``run_checks`` returns why it was red, which ``bundle`` records in the outcome
file's ``check`` field.

The fix job's model runs ``bundle`` inside ``claude-code-action``, which hides
its output, so ``check_failure`` turns that reason and the log into the part
of the run summary that says what failed. It shows the check script's own
output alone, capped: the lines ``scripts/check_all.sh`` writes about a failure
(``FAIL <name>``, the indented detail under it, ``summary:``), or for another
check command the log's last lines.

Standard library only. The reason names paths and an exit status, never file
contents.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

from conflict_merge_git import auto_merge, changed_paths, git, nul_list, stage

CHECK_LOG = "check.log"
# The run summary stays short: at most this many log lines, each cut to this width.
MAX_EXCERPT_LINES = 40
MAX_LINE_CHARS = 200

FAIL_LINE = re.compile(r"FAIL \S")
SUMMARY_LINE = "summary:"
DETAIL_PREFIXES = (" ", "\t")


def run_checks(
    log: Path, check_script: str, head: str, main: str, paths: Sequence[str]
) -> str | None:
    """Run the check script, once more after it rewrote conflicted paths; why it is red, or None.

    A change outside the conflicted paths (written, staged or new), or a second
    rewrite, is red.
    """
    tree, _ = auto_merge(head, main)
    for attempt in (1, 2):
        with log.open("a", encoding="utf-8") as output:
            completed = subprocess.run(  # noqa: S603 -- bash runs the caller's check script.
                ["bash", check_script],  # noqa: S607 -- bash resolves from PATH.
                stdout=output,
                stderr=subprocess.STDOUT,
                check=False,
            )
        outside = sorted(changed_paths(tree) - set(paths))
        if outside:
            return f"the check script changed {', '.join(outside)}"
        rewritten = nul_list(git("diff", "--name-only", "-z"))
        if not rewritten:
            code = completed.returncode
            return f"the check script exited {code}" if code else None
        if attempt == 1:
            stage(rewritten)
    return f"the check script rewrote {', '.join(rewritten)}"


def _fail_blocks(lines: list[str]) -> tuple[list[list[str]], list[str]]:
    """Each ``FAIL`` line with the indented lines under it, and the ``summary:`` lines."""
    blocks: list[list[str]] = []
    summaries: list[str] = []
    in_block = False
    for line in lines:
        if FAIL_LINE.match(line):
            blocks.append([line])
            in_block = True
        elif in_block and line.startswith(DETAIL_PREFIXES):
            blocks[-1].append(line)
        else:
            in_block = False
            if line.startswith(SUMMARY_LINE):
                summaries.append(line)
    return blocks, summaries


def _failure_lines(blocks: list[list[str]], summaries: list[str]) -> list[str]:
    """Every ``FAIL`` and ``summary:`` line, and each block's last details within the cap.

    The end of a failing check's output names the failure; its start is setup.
    """
    per_block = max(MAX_EXCERPT_LINES - len(blocks) - len(summaries), 0) // len(blocks)
    shown: list[str] = []
    for fail, *details in blocks:
        shown.append(fail)
        if len(details) <= per_block:
            shown += details
        elif per_block:
            # The marker takes the place of one detail line.
            kept = details[len(details) - per_block + 1 :]
            shown += [f"  ({len(details) - len(kept)} lines omitted)", *kept]
    return [*shown, *summaries][:MAX_EXCERPT_LINES]


def _cut(line: str) -> str:
    return line if len(line) <= MAX_LINE_CHARS else line[:MAX_LINE_CHARS] + "…"


def _reason(recorded: object) -> str:
    """The outcome file's reason; code the model edited can write that file, so one line only."""
    if not isinstance(recorded, str) or len(recorded.splitlines()) != 1:
        return "no reason recorded"
    return _cut(recorded)


def check_failure(log: Path, reason: object) -> str:
    """The run summary's account of a red check: the recorded reason and the log's failure lines."""
    text = f"\nWhy the check was red: {_reason(reason)}.\n"
    if not log.is_file():
        return text + f"No {CHECK_LOG} was written.\n"
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    blocks, summaries = _fail_blocks(lines)
    if blocks:
        shown = _failure_lines(blocks, summaries)
        heading = f"The lines of `{CHECK_LOG}` that say what failed"
    else:
        shown = lines[-MAX_EXCERPT_LINES:]
        heading = f"The last {len(shown)} of {len(lines)} lines of `{CHECK_LOG}`"
    shown = [_cut(line) for line in shown]
    # A fence longer than any backtick run in the log, so the log cannot close it.
    fence = "`" * max([3, *(len(run) + 1 for line in shown for run in re.findall("`+", line))])
    body = "\n".join(shown)
    return f"{text}\n{heading} (the artifact holds all of it):\n\n{fence}\n{body}\n{fence}\n"
