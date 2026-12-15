#!/usr/bin/env python3
"""Merge-and-push CLI of the Conflict merge task (spec #1461, ADR-0040).

The ``fix`` job runs code the model edited and holds no token that can push.
``classify`` decides before any model run whether the merge needs the model;
the model resolves the merge a plain step started and ends with ``bundle`` or
``give-up``. ``bundle`` checks in code what the prompt asks: no marker or
unmerged path (a file still one side's counts until ``git add``) and no change
beyond the conflicted paths, the third failure final (``out-of-scope``); a
green check script (red is final, ``checks-red``); HEAD and MERGE_HEAD still
the gate's. Then it commits and writes the commit to a git bundle. ``bundle``
and ``give-up`` re-check classify's record; the record, the check script path
and the failure counter stay trusted, so the work directory must lie outside
what the model may write.

The ``push`` job runs no repository code and trusts nothing from the ``fix``
job but a commit and notes it checks itself: ``push-bundle`` takes the gate's
values again and checks the commit's parents and scope in an empty repository.
It writes the commit's tree anew with its own message and identity, re-reads
the pull request, pushes without force and comments.

Standard library only. Log and error lines name paths, SHAs and outcomes, never
file contents, notes or pull request text.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from conflict_merge_git import (
    GitError,
    auto_merge,
    changed_paths,
    empty_repository,
    fetch_branch,
    git,
    has_marker,
    merge_head,
    nul_list,
    one_sided,
    push_commit,
    recommit,
    unbundle,
)
from conflict_merge_policy import (
    MAX_NOTE_CHARS,
    MERGE_IDENTITY,
    is_resolution_note,
    merge_message,
    resolution_comment,
)
from factory_handoff import WORKFLOWS_DIR, is_conflict_merge_branch
from pr_cli import positive_int_argument, repo_argument, sha_argument
from pr_github_client import (
    FetchError,
    GitHubClient,
    MissingTokenError,
    ReadClient,
    Response,
    get_json,
)
from pr_labels import DO_NOT_MERGE

SCRIPT = "conflict_merge_push.py"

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

# The App token cannot write workflows; the headless model cannot edit `.claude/`.
PROTECTED_PREFIXES = (f"{WORKFLOWS_DIR}/", ".claude/")
MAX_SCOPE_FAILURES = 3

STATE_FILE = "conflicts.json"
OUTCOME_FILE = "outcome.json"
FAILURES_FILE = "scope-failures"
CHECK_LOG = "check.log"
BUNDLE_FILE = "merge.bundle"

# GitHub's refusal of a push that touches `.github/workflows/` without the
# workflows permission: "refusing to allow a GitHub App to create or update
# workflow `<path>` without `workflows` permission" (an OAuth App: `workflow` scope).
_WORKFLOW_REFUSAL = re.compile(r"refusing to allow an? .+ to create or update workflow")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_RETRY = 3

HELP_EPILOG = f"""\
subcommands:
  classify     before the setup command: records moved, clean or unsure (a conflicted
               path under {", ".join(PROTECTED_PREFIXES)}), else writes the
               conflicted paths to WORK_DIR/{STATE_FILE} for the model.
  bundle       fix job: checks the resolved merge, runs the check script, commits,
               writes WORK_DIR/{BUNDLE_FILE}, records {READY}. Reads no token, pushes nothing.
  push-bundle  push job, WORK_DIR holding the fix job's {OUTCOME_FILE} and bundle: checks
               the commit in an empty repository, re-reads the pull request, pushes
               without force, and comments the notes after pushed.
  give-up      records unsure with a category: {", ".join(GIVE_UP_CATEGORIES)}.
outcome file: WORK_DIR/{OUTCOME_FILE}, one per run (push-bundle replaces {READY}):
  "outcome", "pull_request", "head", "main", and where they apply "category",
  "paths", "commit", "resolutions". The check script logs to WORK_DIR/{CHECK_LOG}.
outcomes: {", ".join(OUTCOMES[:5])},
  {", ".join(OUTCOMES[5:])}.
stdout: one JSON object, the outcome or {{"outcome": null, "paths": [...]}}, with
  "retry": n after a retryable bundle failure.
exit codes: 0 outcome recorded, or classify found a conflict;
  1 git or GitHub API failure, or a broken merge state: nothing recorded, so
    push-bundle may run again (a failed comment keeps pushed);
  2 usage error, also no record of classify, an outcome already recorded, a
    corrupt failure counter, a bad --resolution, or no {READY} outcome for push-bundle;
  3 bundle found a marker, an unmerged path (git add accepts a one-sided file)
    or a change outside the conflicted paths, named on stderr: fix them and run
    bundle again; the {MAX_SCOPE_FAILURES}rd failure records {OUT_OF_SCOPE} and exits 0.
env: GH_TOKEN, read by push-bundle alone. No git call runs a hook.
examples:
  {SCRIPT} bundle --work-dir "$RUNNER_TEMP/conflict-merge" \\
      --resolution notes.txt "kept both sides' lines"
  {SCRIPT} push-bundle --work-dir "$RUNNER_TEMP/conflict-merge" --repo owner/repo \\
      --pr 42 --branch agent/issue-7 --head <sha> --main <sha>
"""


class UsageError(RuntimeError):
    """The work directory or the checkout does not fit the subcommand."""


class BrokenMergeError(RuntimeError):
    """The merge the push expects is no longer in progress."""


class PushClient(ReadClient, Protocol):
    def post(self, path: str, payload: dict[str, object]) -> Response: ...


@dataclass(frozen=True)
class Target:
    """The gate's values for one pull request, and classify's record of its conflict."""

    repo: str
    pr: int
    branch: str
    head: str
    main: str
    check_script: str = ""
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
    print(f"{SCRIPT}: outcome {outcome} for #{target.pr} at main {target.main}", file=sys.stderr)
    return payload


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
        return Target(**given, check_script=stored["check_script"], paths=tuple(stored["paths"]))
    except (KeyError, TypeError, argparse.ArgumentTypeError) as error:
        raise UsageError(f"{STATE_FILE} is not a record that classify wrote") from error


def classify(work_dir: Path, target: Target) -> dict:
    """Decide before any model run whether the merge needs the model."""
    work_dir.mkdir(parents=True, exist_ok=True)
    if (work_dir / OUTCOME_FILE).exists() or (work_dir / STATE_FILE).exists():
        raise UsageError(f"classify already ran for {work_dir.name}")
    if git("rev-parse", "HEAD").strip() != target.head:
        return record(work_dir, MOVED, target)
    _, paths = auto_merge(target.head, target.main)
    if not paths:
        return record(work_dir, CLEAN, target)
    protected = [path for path in paths if path.startswith(PROTECTED_PREFIXES)]
    if protected:
        return record(work_dir, UNSURE, target, category=PROTECTED_PATH, paths=protected)
    stored = {**target.__dict__, "paths": paths}
    (work_dir / STATE_FILE).write_text(json.dumps(stored) + "\n", encoding="utf-8")
    print(f"{SCRIPT}: {len(paths)} conflicted path(s) for #{target.pr}", file=sys.stderr)
    return {"outcome": None, "paths": paths}


def _merge_in_progress(target: Target) -> None:
    """BrokenMergeError unless HEAD is the gate's head and the merge of its main is in progress."""
    if git("rev-parse", "HEAD").strip() != target.head:
        raise BrokenMergeError("HEAD is no longer the gate's head; do not commit yourself")
    if merge_head() != target.main:
        raise BrokenMergeError(f"no merge of {target.main} is in progress")


def scope_failures(target: Target) -> list[str]:
    """The paths that block a bundle: a marker, an unmerged path, or a change out of scope."""
    _merge_in_progress(target)
    tree, paths = auto_merge(target.head, target.main)
    if tuple(paths) != target.paths:
        raise BrokenMergeError(f"the paths in {STATE_FILE} differ from git's automatic merge")
    allowed = set(paths)
    unmerged = set(nul_list(git("diff", "--name-only", "-z", "--diff-filter=U")))
    outside = changed_paths(tree) - allowed
    marked = {path for path in allowed if has_marker(path)}
    return sorted(outside | marked | one_sided(paths) | (unmerged - allowed))


def _count_failure(work_dir: Path) -> int:
    counter = work_dir / FAILURES_FILE
    try:
        count = int(counter.read_text(encoding="utf-8")) + 1 if counter.exists() else 1
    except ValueError as error:
        raise UsageError(f"{FAILURES_FILE} does not hold a failure count") from error
    counter.write_text(f"{count}\n", encoding="utf-8")
    return count


def _stage(paths: Sequence[str]) -> None:
    git("add", "-A", "--", *paths)
    if git("ls-files", "-u", "-z"):
        raise BrokenMergeError("unmerged index entries remain after staging the conflicted paths")


def run_checks(work_dir: Path, target: Target) -> bool:
    """Run the check script, once more after it rewrote conflicted paths; True when green.

    A change outside the conflicted paths (written, staged or new), or a second
    rewrite, is not green.
    """
    log = work_dir / CHECK_LOG
    tree, _ = auto_merge(target.head, target.main)
    for attempt in (1, 2):
        with log.open("a", encoding="utf-8") as output:
            completed = subprocess.run(  # noqa: S603 -- bash runs the caller's check script.
                ["bash", target.check_script],  # noqa: S607 -- bash resolves from PATH.
                stdout=output,
                stderr=subprocess.STDOUT,
                check=False,
            )
        outside = sorted(changed_paths(tree) - set(target.paths))
        if outside:
            print(f"{SCRIPT}: the check script changed {', '.join(outside)}", file=sys.stderr)
            return False
        rewritten = nul_list(git("diff", "--name-only", "-z"))
        if not rewritten:
            return completed.returncode == 0
        if attempt == 2:
            print(f"{SCRIPT}: the check script rewrote {', '.join(rewritten)}", file=sys.stderr)
            return False
        _stage(rewritten)
    return False


def pull_stop(client: ReadClient, target: Target) -> str | None:
    """``closed`` or ``moved`` when the live pull request must get nothing, else None."""
    pull = get_json(client, f"/repos/{target.repo}/pulls/{target.pr}")
    head = pull.get("head") if isinstance(pull, dict) else None
    if not isinstance(head, dict):
        raise FetchError(f"GitHub API returned a malformed pull request for #{target.pr}")
    labels = pull.get("labels")
    names = {label.get("name") for label in labels if isinstance(label, dict)} if labels else set()
    if pull.get("state") != "open" or pull.get("draft") is not False or DO_NOT_MERGE in names:
        return CLOSED
    if head.get("sha") != target.head or head.get("ref") != target.branch:
        return MOVED
    return None


def _resolutions(notes: object) -> dict[str, str]:
    """``notes`` when it maps paths to notes the comment takes; UsageError otherwise."""
    if not isinstance(notes, dict) or not all(map(is_resolution_note, notes.values())):
        raise UsageError(
            f"each resolution note must be one line of 1 to {MAX_NOTE_CHARS} characters "
            "without <!-- or -->"
        )
    return notes


def bundle(work_dir: Path, notes: dict[str, str]) -> tuple[int, dict]:
    target = load_target(work_dir)
    if set(_resolutions(notes)) != set(target.paths):
        raise UsageError(f"give one --resolution per conflicted path: {', '.join(target.paths)}")
    blocking = scope_failures(target)
    if blocking:
        count = _count_failure(work_dir)
        print(
            f"{SCRIPT}: failure {count} of {MAX_SCOPE_FAILURES}: conflict marker, unmerged "
            f"path or change outside the conflicted paths: {', '.join(blocking)}",
            file=sys.stderr,
        )
        if count >= MAX_SCOPE_FAILURES:
            return EXIT_OK, record(work_dir, OUT_OF_SCOPE, target, paths=blocking)
        return EXIT_RETRY, {"outcome": None, "retry": count, "paths": blocking}
    _stage(target.paths)
    if not run_checks(work_dir, target):
        return EXIT_OK, record(work_dir, CHECKS_RED, target)
    # The check script runs code the model edited: it may have moved HEAD or MERGE_HEAD.
    _merge_in_progress(target)
    git("commit", "--no-verify", "--no-edit", "-q")
    commit = git("rev-parse", "HEAD").strip()
    bundle_file = str(work_dir / BUNDLE_FILE)
    git("bundle", "create", bundle_file, "HEAD", f"^{target.head}", f"^{target.main}")
    return EXIT_OK, record(work_dir, READY, target, commit=commit, resolutions=notes)


def load_ready(work_dir: Path) -> dict[str, str]:
    """The notes of bundle's ``ready`` outcome; UsageError for any other outcome."""
    try:
        ready = json.loads((work_dir / OUTCOME_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise UsageError(f"no outcome recorded in {OUTCOME_FILE}") from error
    if not isinstance(ready, dict) or ready.get("outcome") != READY:
        raise UsageError(f"{OUTCOME_FILE} holds no {READY} outcome")
    return _resolutions(ready.get("resolutions"))


def _push_checked(
    bundle_file: Path, target: Target, noted: set[str], client: ReadClient, token: str
) -> tuple[str, dict]:
    """The outcome of pushing the bundle's commit, in an empty repository."""
    if fetch_branch(target.repo, target.branch, target.main, token) != target.head:
        return MOVED, {}
    commit = unbundle(bundle_file)
    if git("rev-list", "--parents", "-n", "1", commit).split()[1:] != [target.head, target.main]:
        print(f"{SCRIPT}: {commit} is not a merge of the head and the main commit", file=sys.stderr)
        return OUT_OF_SCOPE, {}
    tree, conflicted = auto_merge(target.head, target.main)
    changed = set(nul_list(git("diff", "--name-only", "-z", tree, commit, "--")))
    outside = sorted((changed - noted) | (noted ^ set(conflicted)))
    if outside:
        print(f"{SCRIPT}: {commit} is out of scope: {', '.join(outside)}", file=sys.stderr)
        return OUT_OF_SCOPE, {"paths": outside}
    # The fix job's code chose the commit's message and identity; keep its tree alone.
    message = merge_message(target.main, target.branch)
    commit = recommit(commit, [target.head, target.main], message, MERGE_IDENTITY)
    stop = pull_stop(client, target)
    if stop is not None:
        return stop, {}
    completed = push_commit(target.repo, commit, target.branch, token)
    if completed.returncode == 0:
        return PUSHED, {"commit": commit}
    if _WORKFLOW_REFUSAL.search(completed.stderr):
        return WORKFLOW_PERMISSION, {}
    return PUSH_REFUSED, {}


def push_bundle(work_dir: Path, target: Target, client: PushClient | None) -> dict:
    """Check the fix job's bundle, push its commit, and comment after ``pushed``."""
    notes = load_ready(work_dir)
    token = _token()
    client = client or GitHubClient(token)
    bundle_file = (work_dir / BUNDLE_FILE).resolve()
    with empty_repository():
        outcome, extra = _push_checked(bundle_file, target, set(notes), client, token)
    report = record(work_dir, outcome, target, **extra)
    if outcome == PUSHED:
        body = resolution_comment(target.main, extra["commit"], notes)
        client.post(f"/repos/{target.repo}/issues/{target.pr}/comments", {"body": body})
    return report


def _token() -> str:
    token = os.environ.get("GH_TOKEN")
    if not token:
        raise MissingTokenError("GH_TOKEN is not set")
    return token


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("classify", "bundle", "push-bundle", "give-up"):
        command = commands.add_parser(name)
        command.add_argument("--work-dir", type=Path, required=True, help="the run's work dir")
        if name in ("classify", "push-bundle"):
            for flag, check in TARGET_ARGUMENTS.items():
                command.add_argument(f"--{flag}", required=True, type=check)
    commands.choices["classify"].add_argument(
        "--check-script", required=True, help="the caller's check command as a bash script"
    )
    commands.choices["bundle"].add_argument(
        "--resolution", nargs=2, action="append", required=True, metavar=("PATH", "NOTE")
    )
    commands.choices["give-up"].add_argument(
        "--category", required=True, choices=GIVE_UP_CATEGORIES
    )
    return parser


def main(argv: list[str] | None = None, client: PushClient | None = None) -> int:
    args = _parser().parse_args(argv)
    code = EXIT_OK
    given = {name: value for name, value in vars(args).items() if name in TARGET_ARGUMENTS}
    try:
        if args.command == "classify":
            report = classify(args.work_dir, Target(**given, check_script=args.check_script))
        elif args.command == "bundle":
            code, report = bundle(args.work_dir, dict(args.resolution))
        elif args.command == "push-bundle":
            report = push_bundle(args.work_dir, Target(**given), client)
        else:
            target = load_target(args.work_dir)
            report = record(args.work_dir, UNSURE, target, category=args.category)
    except UsageError as error:
        print(f"{SCRIPT}: {error}", file=sys.stderr)
        return EXIT_USAGE
    except (GitError, BrokenMergeError, FetchError, OSError) as error:
        print(f"{SCRIPT}: {error}", file=sys.stderr)
        return EXIT_FAILED
    print(json.dumps(report))
    return code


if __name__ == "__main__":
    sys.exit(main())
