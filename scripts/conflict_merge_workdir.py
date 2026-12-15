"""The work directory of one Conflict merge leg (spec #1461, ADR-0040).

The fix leg's steps hand each other files in ``WORK_DIR``: classify's record
of the conflict, the resolution the model submitted for the plain ``bundle``
step, a count of scope failures, the bundle, and one outcome file per run
from the closed list of outcomes, which the push leg and the hand-off job
read again from the leg's artifact. A step that fails without an outcome
leaves a diagnostic for its job's report step. This module holds those
names, the gate's values a record carries (``Target``) and each record's
writer beside its reader; ``conflict_merge_push.py`` runs the steps. The
model may write anywhere in the work directory, so each reader checks what
it reads.

Standard library only. Log and error lines name files, SHAs and outcomes,
never notes; the diagnostic never holds a token.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from conflict_merge_policy import MAX_NOTE_CHARS, is_resolution_note
from factory_handoff import is_conflict_merge_branch
from pr_cli import positive_int_argument, repo_argument, sha_argument

# The closed list of outcomes (spec #1461, "Outcomes"). The first four end the
# fix; `ready` waits for push-bundle; the others hand the pull request to a person.
PUSHED = "pushed"
CLEAN = "clean"
MOVED = "moved"
CLOSED = "closed"
READY = "ready"
UNSURE = "unsure"
CHECKS_RED = "checks-red"
OUT_OF_SCOPE = "out-of-scope"
PUSH_REFUSED = "push-refused"
WORKFLOW_PERMISSION = "workflow-permission"
OUTCOMES = (
    PUSHED,
    CLEAN,
    MOVED,
    CLOSED,
    READY,
    UNSURE,
    CHECKS_RED,
    OUT_OF_SCOPE,
    PUSH_REFUSED,
    WORKFLOW_PERMISSION,
)

# Why an outcome is `unsure`: classify's own, then the ones the model may give.
PROTECTED_PATH = "protected-path"
GIVE_UP_CATEGORIES = ("conflicting-intent", "needs-context", "unreadable-file")

STATE_FILE = "conflicts.json"
RESOLUTION_FILE = "resolution.json"
OUTCOME_FILE = "outcome.json"
FAILURES_FILE = "scope-failures"
BUNDLE_FILE = "merge.bundle"
DIAGNOSTIC_FILE = "diagnostic.txt"

LOG = "conflict_merge_workdir.py"

# The diagnostic keeps the end of git's stderr, where git names the error.
MAX_GIT_STDERR = 400
# The fix job's code can write the diagnostic: the report step prints this much of it.
MAX_DIAGNOSTIC_BYTES = 2_000
MAX_DIAGNOSTIC_LINES = 20
# Beside GIT_*, the proxy variables git's curl reads; the diagnostic names them in any case.
PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY")


class UsageError(RuntimeError):
    """The work directory or the checkout does not fit the subcommand."""


@dataclass(frozen=True)
class Target:
    """The gate's values for one pull request, and classify's record of its conflict."""

    repo: str
    pr: int
    branch: str
    head: str
    main: str
    paths: tuple[str, ...] = ()

    def fields(self) -> dict:
        return {"pull_request": self.pr, "head": self.head, "main": self.main}


def _branch(value: str) -> str:
    if not is_conflict_merge_branch(value):
        raise argparse.ArgumentTypeError(
            "must be a branch under agent/, maintenance/ or claude/ with a safe name"
        )
    return value


# The type that checks each of the gate's values.
TARGET_ARGUMENTS = {
    "repo": repo_argument,
    "pr": positive_int_argument,
    "branch": _branch,
    "head": sha_argument,
    "main": sha_argument,
}


def record(work_dir: Path, outcome: str, target: Target, **extra: object) -> dict:
    """Write the run's outcome file; each subcommand first refuses a decided run."""
    payload = {"outcome": outcome, **target.fields(), **extra}
    (work_dir / OUTCOME_FILE).write_text(json.dumps(payload) + "\n", encoding="utf-8")
    print(f"{LOG}: outcome {outcome} for #{target.pr} at main {target.main}", file=sys.stderr)
    return payload


def store_target(work_dir: Path, target: Target) -> None:
    """Write classify's record of the conflict, for the model and the later steps."""
    (work_dir / STATE_FILE).write_text(json.dumps(target.__dict__) + "\n", encoding="utf-8")


def load_target(work_dir: Path) -> Target:
    """Classify's record of a conflict; UsageError when there is none or the run is decided."""
    if (work_dir / OUTCOME_FILE).exists():
        raise UsageError(f"an outcome is already recorded in {OUTCOME_FILE}")
    try:
        stored = json.loads((work_dir / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise UsageError(f"no conflict recorded by classify in {STATE_FILE}") from error
    try:
        given: dict[str, Any] = {
            name: check(str(stored[name])) for name, check in TARGET_ARGUMENTS.items()
        }
        return Target(**given, paths=tuple(stored["paths"]))
    except (KeyError, TypeError, argparse.ArgumentTypeError) as error:
        raise UsageError(f"{STATE_FILE} is not a record that classify wrote") from error


def count_scope_failure(work_dir: Path) -> int:
    """Count one more scope failure of the run; the count so far."""
    counter = work_dir / FAILURES_FILE
    try:
        count = int(counter.read_text(encoding="utf-8")) + 1 if counter.exists() else 1
    except ValueError as error:
        raise UsageError(f"{FAILURES_FILE} does not hold a failure count") from error
    counter.write_text(f"{count}\n", encoding="utf-8")
    return count


def resolution_notes(notes: object) -> dict[str, str]:
    """``notes`` when it maps paths to notes the comment takes; UsageError otherwise."""
    if not isinstance(notes, dict) or not all(map(is_resolution_note, notes.values())):
        raise UsageError(
            f"each resolution note must be one line of 1 to {MAX_NOTE_CHARS} characters "
            "without <!-- or -->"
        )
    return notes


def path_notes(notes: object, target: Target) -> dict[str, str]:
    """``notes`` when they hold one note per conflicted path; UsageError otherwise."""
    checked = resolution_notes(notes)
    if set(checked) != set(target.paths):
        raise UsageError(f"give one --resolution per conflicted path: {', '.join(target.paths)}")
    return checked


def store_submission(work_dir: Path, tree: str, notes: dict[str, str]) -> dict:
    """Write the model's resolution: the tree it staged and its notes; a later one replaces it."""
    submitted = {"tree": tree, "resolutions": notes}
    (work_dir / RESOLUTION_FILE).write_text(json.dumps(submitted) + "\n", encoding="utf-8")
    return submitted


def load_submission(work_dir: Path, target: Target) -> tuple[str, dict[str, str]]:
    """The staged tree and the notes of the model's last submit; UsageError without one."""
    try:
        submitted = json.loads((work_dir / RESOLUTION_FILE).read_text(encoding="utf-8"))
        tree, notes = sha_argument(str(submitted["tree"])), submitted["resolutions"]
    except (OSError, ValueError, KeyError, TypeError, argparse.ArgumentTypeError) as error:
        raise UsageError(f"no resolution recorded by submit in {RESOLUTION_FILE}") from error
    return tree, path_notes(notes, target)


def load_ready(work_dir: Path) -> dict[str, str]:
    """The notes of bundle's ``ready`` outcome; UsageError for any other outcome."""
    try:
        ready = json.loads((work_dir / OUTCOME_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise UsageError(f"no outcome recorded in {OUTCOME_FILE}") from error
    if not isinstance(ready, dict) or ready.get("outcome") != READY:
        raise UsageError(f"{OUTCOME_FILE} holds no {READY} outcome")
    return resolution_notes(ready.get("resolutions"))


def _without_token(text: str) -> str:
    token = os.environ.get("GH_TOKEN")
    return text.replace(token, "<GH_TOKEN>") if token else text


def store_diagnostic(work_dir: Path, command: str, error: str, git_stderr: str) -> None:
    """Write why ``command`` ended without a record, for the report step to print.

    It names the GIT_* and proxy variables set, never their values, and whether
    GH_TOKEN is set; GH_TOKEN's value is hidden wherever it shows up.
    """
    names = [
        name
        for name in sorted(os.environ)
        if name.upper().startswith("GIT_") or name.upper() in PROXY_VARIABLES
    ]
    lines = [
        f"{command} failed: {_without_token(error)}",
        f"GH_TOKEN set: {'yes' if os.environ.get('GH_TOKEN') else 'no'}",
        f"GIT_* and proxy variables set: {', '.join(names) or 'none'}",
    ]
    stderr = _without_token(git_stderr).strip()
    if stderr:
        heading = f"git's stderr (at most its last {MAX_GIT_STDERR} characters):"
        lines += [heading, stderr[-MAX_GIT_STDERR:]]
    (work_dir / DIAGNOSTIC_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")


def diagnostic_lines(work_dir: Path) -> list[str]:
    """The diagnostic as lines a step may print; none without one.

    The fix job's code can write the file, so only its start is read, each
    unprintable character becomes ``?``, the runner's older ``##[`` command
    form is broken up, and each line starts with the file name: no line can
    start a workflow command (``::``).
    """
    path = work_dir / DIAGNOSTIC_FILE
    if not path.is_file():
        return []
    with path.open("rb") as diagnostic:
        text = diagnostic.read(MAX_DIAGNOSTIC_BYTES).decode("utf-8", errors="replace")
    lines = text.splitlines()[:MAX_DIAGNOSTIC_LINES]
    printable = ("".join(c if c.isprintable() else "?" for c in line) for line in lines)
    return [f"{DIAGNOSTIC_FILE}: " + line.replace("##[", "# #[") for line in printable]
