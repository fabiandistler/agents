#!/usr/bin/env python3
"""Coach the design smells a branch introduced: a Claude Code Stop hook.

`new_smells` finds the design smells (complexity, parameter count, function
length, broad except) the branch added since it forked from the default branch.
This hook hands them to `habit-mapper` (https://github.com/habit-hooks/habit-hooks),
which replaces each finding with a coaching guide that asks for the design fix
instead of the smallest change that silences the rule.

Exit 0: stop_hook_active is set, no changed Python file, or nothing new.
Exit 1: no fork point (a checkout without the default branch, such as the
factory's depth-1 rework checkout); the reason on stderr. Claude Code shows it
as a hook error and lets the agent stop, since the agent cannot repair it.
Exit 2: the guides, or what broke, on stderr. Claude Code then keeps the agent
working; on its next stop stop_hook_active is set and the hook lets it go.

Accepted findings: a design smell the team decided to keep (a spec mandates the
design) is recorded in `.habit-hooks/accepted-findings.json` at the repo root,
next to the habit-mapper config. The hook, not `new_smells`, reads it, because
accepting is a coaching decision. The file is optional:

    {"accepted": [{"rule": "PLR0913", "file": "scripts/build.py",
                   "function": "Builder.build", "reason": "the spec mandates the builder"}]}

An entry matches the findings of one rule in one function of one file, whatever
their line, so moving the function does not revive them. `function` is the
dotted name `new_smells.Finding` carries (`<module>` outside functions). Every
entry needs all four fields as non-empty strings and a rule from
`new_smells.SMELL_RULES`; otherwise the hook exits 2 naming the entry.

Source: forge pass 17.11.2026 on Thoughtworks Tech Radar Vol. 35, blip
"Habit Hooks" (Tools, Assess). Review: Todoist "Abbau-Review habit-on-stop",
28.12.2026.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
from pathlib import Path

import new_smells
from new_smells import DetectionError, Finding, NoForkPoint

EXIT_PASS = 0
EXIT_SKIP = 1  # non-blocking: Claude Code shows the error and lets the agent stop
EXIT_COACH = 2  # a Stop hook exiting 2 shows stderr to the agent and keeps it working

# Ruff code -> Habit Hooks smell, as in the python plugin's ruff.jq (1.5.0).
SMELL_OF_CODE = {
    "C901": "high-complexity",
    "PLR0913": "too-many-parameters",
    "PLR0915": "oversized-function",
    "BLE001": "swallowed-exception",
}
ACCEPTED_FINDINGS = Path(".habit-hooks") / "accepted-findings.json"
ACCEPTED_FIELDS = ("rule", "file", "function", "reason")
REQUIREMENTS = Path(__file__).resolve().parent / "check_all.requirements.txt"
PIP_INSTALL_HINT = "python3 -m pip install -r scripts/check_all.requirements.txt"
# Tool -> the requirement whose `uv tool install` puts that tool on PATH.
REQUIREMENT_OF_TOOL = {"ruff": "ruff", "habit-mapper": "habit-hooks[python]"}


class HookError(Exception):
    """A tool the hook itself needs is missing or broken; the message says which."""


def as_habit_findings(findings: list[Finding]) -> list[dict]:
    """Findings grouped into the findings array habit-mapper reads."""
    by_smell: dict[str, list[dict]] = {}
    for finding in findings:
        by_smell.setdefault(SMELL_OF_CODE[finding.rule], []).append(
            {
                "key": finding.file,
                "details": {
                    "file": finding.file,
                    "line": finding.line,
                    "column": finding.column,
                    "message": finding.message,
                    "source": f"ruff:{finding.rule}",
                },
            }
        )
    return [
        {"smell": smell, "language": "python", "details": {}, "issues": issues}
        for smell, issues in sorted(by_smell.items())
    ]


def coaching(repo: Path, findings: list[Finding]) -> str | None:
    """habit-mapper's guides for findings, or None when it lets them pass."""
    completed = new_smells.run_tool(
        ["habit-mapper"], repo, stdin=json.dumps(as_habit_findings(findings))
    )
    if completed.returncode == 0:
        return None
    if completed.returncode == 1:
        return completed.stdout.strip() or completed.stderr.strip()
    raise HookError(f"habit-mapper failed: {completed.stderr.strip() or completed.stdout.strip()}")


def without_accepted(repo: Path, findings: list[Finding]) -> list[Finding]:
    """The findings no accepted-findings entry covers; raises HookError on a bad file."""
    path = repo / ACCEPTED_FINDINGS
    if not path.is_file():
        return findings
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HookError(f"{ACCEPTED_FINDINGS} is not valid UTF-8 JSON: {error}") from error
    entries = document.get("accepted") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        raise HookError(f'{ACCEPTED_FINDINGS} must be an object with an "accepted" list')
    accepted = set()
    for number, entry in enumerate(entries, start=1):
        where = f"{ACCEPTED_FINDINGS} entry {number}"
        if not isinstance(entry, dict):
            raise HookError(f"{where}: must be an object")
        for field in ACCEPTED_FIELDS:
            value = entry.get(field)
            if not isinstance(value, str) or not value.strip():
                raise HookError(f"{where}: {field} is missing or not a non-empty string")
        unknown_fields = sorted(set(entry) - set(ACCEPTED_FIELDS))
        if unknown_fields:
            raise HookError(f"{where}: unknown field {', '.join(unknown_fields)}")
        if entry["rule"] not in new_smells.SMELL_RULES:
            raise HookError(f"{where}: rule is not one of {', '.join(new_smells.SMELL_RULES)}")
        accepted.add((entry["rule"], entry["file"], entry["function"]))
    return [f for f in findings if (f.rule, f.file, f.function) not in accepted]


def install_hint(missing: list[str]) -> str:
    """A command that puts the missing tools on the PATH this hook searches.

    A pip install lands in whatever interpreter python3 is, whose scripts
    directory may not be on PATH; `uv tool install` puts each tool in uv's
    bin directory. The pins come from the requirements file, so the hint
    follows its updates.
    """
    if shutil.which("uv") is None:
        return PIP_INSTALL_HINT
    requirements = REQUIREMENTS.read_text(encoding="utf-8").splitlines()
    installs = []
    for tool in missing:
        requirement = REQUIREMENT_OF_TOOL[tool]
        pins = [line for line in requirements if line.startswith(f"{requirement}==")]
        if len(pins) != 1:
            raise HookError(f"{REQUIREMENTS.name} has no single {requirement}== pin")
        installs.append(f"uv tool install {shlex.quote(pins[0])}")
    return " && ".join(installs)


def run(event: dict, repo: Path) -> tuple[int, str]:
    if event.get("stop_hook_active"):
        return EXIT_PASS, ""
    try:
        changes = new_smells.python_changes(repo)
        if not changes.path_at_base:
            return EXIT_PASS, ""
        missing = [tool for tool in REQUIREMENT_OF_TOOL if shutil.which(tool) is None]
        if missing:
            return (
                EXIT_COACH,
                f"habit-on-stop: MISSING {', '.join(missing)}: {install_hint(missing)}",
            )
        findings = without_accepted(repo, new_smells.new_findings(repo, changes))
        guides = coaching(repo, findings) if findings else None
    except NoForkPoint as error:
        return EXIT_SKIP, f"habit-on-stop: skipped: {error}"
    except (DetectionError, HookError) as error:
        return EXIT_COACH, f"habit-on-stop: {error}"
    if guides is None:
        return EXIT_PASS, ""
    return EXIT_COACH, (
        "habit-on-stop: this branch added design smells. Fix the design each "
        "guide describes; do not silence the rule with noqa.\n\n" + guides
    )


def main() -> int:
    event = json.load(sys.stdin)
    start = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or Path.cwd())
    try:
        repo = new_smells.repository_root(start)
    except DetectionError as error:
        print(f"habit-on-stop: skipped: {error}", file=sys.stderr)
        return EXIT_SKIP
    code, message = run(event, repo)
    if message:
        print(message, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
