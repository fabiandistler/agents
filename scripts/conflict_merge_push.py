#!/usr/bin/env python3
"""Merge-and-push CLI of the Conflict merge task (spec #1461, ADR-0040).

The ``fix`` job runs code the model edited and holds no token that can push.
``classify`` decides before any model run whether the merge needs the model;
the model resolves the merge a plain step started and ends with ``submit`` or
``give-up``. ``submit`` checks in code what the prompt asks: no marker or
unmerged path (a file still one side's counts until ``git add``) and no change
beyond the conflicted paths, the third failure final (``out-of-scope``); HEAD
and MERGE_HEAD still the gate's. It stages the resolution and records it; it
runs no check (run 49603865875). ``bundle``, a plain step after the model's
turn, repeats those checks, and a resolution changed after the last
``submit`` is final too. Then it runs the check command (red is final,
``checks-red``), commits and writes the commit to a git bundle. The work
directory lies where the model may write, so these checks guide the model and
bind nothing (ADR-0040, amended 2026-12-15).

The ``push`` job runs no repository code and trusts nothing from the ``fix``
job but a commit and notes it checks itself: ``push-bundle`` takes the gate's
values again and checks the commit's parents, scope and markers in an empty
repository; those checks and the pushed commit's CI are the binding ones.
It writes the commit's tree anew with its own message and identity, re-reads
the pull request, pushes without force and comments.

A subcommand that exits 1, or 2 where its work directory exists, records no
outcome but leaves a diagnostic there, which the report step prints: inside a
model step only the model reads stderr (run 49617760090).

Standard library only. Log and error lines name paths, SHAs and outcomes, never
file contents, notes or pull request text.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from typing import Protocol

from conflict_merge_checks import CHECK_LOG, run_checks
from conflict_merge_git import (
    BrokenMergeError,
    GitError,
    auto_merge,
    blocking_paths,
    commit_to_bundle,
    empty_repository,
    fetch_branch,
    git,
    marked_in_commit,
    merge_in_progress,
    nul_list,
    push_commit,
    recommit,
    refused_for_workflows,
    stage,
    unbundle,
)
from conflict_merge_policy import MERGE_IDENTITY, merge_message, resolution_comment
from conflict_merge_workdir import (
    BUNDLE_FILE,
    CHECKS_RED,
    CLEAN,
    CLOSED,
    DIAGNOSTIC_FILE,
    GIVE_UP_CATEGORIES,
    MOVED,
    OUT_OF_SCOPE,
    OUTCOME_FILE,
    OUTCOMES,
    PROTECTED_PATH,
    PUSH_REFUSED,
    PUSHED,
    READY,
    RESOLUTION_FILE,
    STATE_FILE,
    TARGET_ARGUMENTS,
    UNSURE,
    WORKFLOW_PERMISSION,
    Target,
    UsageError,
    count_scope_failure,
    load_ready,
    load_submission,
    load_target,
    path_notes,
    record,
    store_diagnostic,
    store_submission,
    store_target,
)
from factory_handoff import WORKFLOWS_DIR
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

# The App token cannot write workflows; the headless model cannot edit `.claude/`.
PROTECTED_PREFIXES = (f"{WORKFLOWS_DIR}/", ".claude/")
MAX_SCOPE_FAILURES = 3

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_RETRY = 3

HELP_EPILOG = f"""\
subcommands:
  classify     before the setup command: records moved, clean or unsure (a conflicted
               path under {", ".join(PROTECTED_PREFIXES)}), else writes the
               conflicted paths to WORK_DIR/{STATE_FILE} for the model.
  submit       the model: checks and stages its resolution, writes its tree and notes to
               WORK_DIR/{RESOLUTION_FILE}; runs no check, commits nothing.
  bundle       a plain step after the model: checks the submitted resolution again, runs
               --check-command, commits, writes WORK_DIR/{BUNDLE_FILE}, records {READY}.
               Does nothing after an outcome. Reads no token, pushes nothing.
  push-bundle  push job, WORK_DIR holding the fix job's {OUTCOME_FILE} and bundle: checks
               the commit in an empty repository, re-reads the pull request, pushes
               without force, and comments the notes after pushed.
  give-up      records unsure with a category: {", ".join(GIVE_UP_CATEGORIES)}.
outcome file: WORK_DIR/{OUTCOME_FILE}, one per run (push-bundle replaces {READY}):
  "outcome", "pull_request", "head", "main", and where they apply "category",
  "paths", "commit", "resolutions", "check" (why {CHECKS_RED}), and
  "comment": "failed" when the comment after {PUSHED} failed. The check script
  logs to WORK_DIR/{CHECK_LOG}.
outcomes: {", ".join(OUTCOMES[:5])},
  {", ".join(OUTCOMES[5:])}.
stdout: one JSON object: the outcome, submit's record, {{"outcome": null}} after an
  outcome, or {{"outcome": null, "paths": [...]}}, with "retry": n after a
  retryable submit failure.
exit codes: 0 outcome recorded (also {PUSHED} with a failed comment), classify
    found a conflict, submit recorded the resolution, or bundle found an outcome;
  1 git or GitHub API failure, or a broken merge state: nothing recorded, so
    push-bundle may run again;
  2 usage error, also no record of classify or submit, an outcome already
    recorded, a corrupt failure counter, a bad --resolution, or no {READY}
    outcome for push-bundle;
  3 submit found a marker, an unmerged path (git add accepts a one-sided file)
    or a change outside the conflicted paths, named on stderr: fix them and run
    submit again; the {MAX_SCOPE_FAILURES}rd failure records {OUT_OF_SCOPE} and exits 0.
  On 1, and on 2 where WORK_DIR exists, WORK_DIR/{DIAGNOSTIC_FILE} says why: the error,
    the end of git's stderr, the names of the GIT_* and proxy variables set, and
    whether GH_TOKEN is set, never a token.
env: GH_TOKEN, read by push-bundle alone. No git call runs a hook.
examples:
  {SCRIPT} submit --work-dir "$RUNNER_TEMP/conflict-merge" \\
      --resolution notes.txt "kept both sides' lines"
  {SCRIPT} bundle --work-dir "$RUNNER_TEMP/conflict-merge" --check-command="make check"
  {SCRIPT} push-bundle --work-dir "$RUNNER_TEMP/conflict-merge" --repo owner/repo \\
      --pr 42 --branch agent/issue-7 --head <sha> --main <sha>
"""


class PushClient(ReadClient, Protocol):
    def post(self, path: str, payload: dict[str, object]) -> Response: ...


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
    store_target(work_dir, replace(target, paths=tuple(paths)))
    print(f"{SCRIPT}: {len(paths)} conflicted path(s) for #{target.pr}", file=sys.stderr)
    return {"outcome": None, "paths": paths}


# What blocks a commit of the resolution, in submit's and bundle's words.
BLOCKED = "conflict marker, unmerged path or change outside the conflicted paths"


def scope_failures(target: Target) -> list[str]:
    """The paths that block a bundle: a marker, an unmerged path, or a change out of scope."""
    merge_in_progress(target.head, target.main)
    tree, paths = auto_merge(target.head, target.main)
    if tuple(paths) != target.paths:
        raise BrokenMergeError(f"the paths in {STATE_FILE} differ from git's automatic merge")
    return blocking_paths(tree, paths)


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


def submit(work_dir: Path, notes: dict[str, str]) -> tuple[int, dict]:
    """The model's call: check and stage its resolution, and record it for ``bundle``."""
    target = load_target(work_dir)
    notes = path_notes(notes, target)
    blocking = scope_failures(target)
    if blocking:
        count = count_scope_failure(work_dir)
        print(
            f"{SCRIPT}: failure {count} of {MAX_SCOPE_FAILURES}: {BLOCKED}: {', '.join(blocking)}",
            file=sys.stderr,
        )
        if count >= MAX_SCOPE_FAILURES:
            return EXIT_OK, record(work_dir, OUT_OF_SCOPE, target, paths=blocking)
        return EXIT_RETRY, {"outcome": None, "retry": count, "paths": blocking}
    stage(target.paths)
    submitted = store_submission(work_dir, git("write-tree").strip(), notes)
    print(f"{SCRIPT}: resolution of #{target.pr} submitted for the bundle step", file=sys.stderr)
    return EXIT_OK, submitted


def bundle(work_dir: Path, check_command: str) -> dict:
    """The plain step after the model's turn: check what it submitted, run the check, commit."""
    if (work_dir / OUTCOME_FILE).exists():
        # give-up, submit's last failure or an earlier bundle decided the run.
        print(f"{SCRIPT}: an outcome is recorded already; nothing to bundle", file=sys.stderr)
        return {"outcome": None}
    target = load_target(work_dir)
    tree, notes = load_submission(work_dir, target)
    blocking = scope_failures(target)
    if not blocking:
        stage(target.paths)
        # Changed after the model's last submit, by the model or a process it left running.
        blocking = nul_list(git("diff", "--name-only", "-z", tree, git("write-tree").strip(), "--"))
    if blocking:
        print(
            f"{SCRIPT}: {BLOCKED}, or changed after submit: {', '.join(blocking)}", file=sys.stderr
        )
        return record(work_dir, OUT_OF_SCOPE, target, paths=blocking)
    red = run_checks(work_dir / CHECK_LOG, check_command, target.head, target.main, target.paths)
    if red is not None:
        return record(work_dir, CHECKS_RED, target, check=red)
    # The check command runs code the model edited: it may have moved HEAD or MERGE_HEAD.
    merge_in_progress(target.head, target.main)
    commit = commit_to_bundle(work_dir / BUNDLE_FILE, target.head, target.main, MERGE_IDENTITY)
    return record(work_dir, READY, target, commit=commit, resolutions=notes)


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
    # A marker counts, as in bundle: the fix job's code can skip that check.
    marked = set(marked_in_commit(commit, conflicted))
    outside = sorted((changed - noted) | (noted ^ set(conflicted)) | marked)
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
    if refused_for_workflows(completed):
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
        try:
            client.post(f"/repos/{target.repo}/issues/{target.pr}/comments", {"body": body})
        except FetchError as error:
            # The merge is on the branch already: record the missing comment for the hand-off.
            print(f"{SCRIPT}: the comment failed: {error}", file=sys.stderr)
            report = record(work_dir, outcome, target, **extra, comment="failed")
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
    for name in ("classify", "submit", "bundle", "push-bundle", "give-up"):
        command = commands.add_parser(name)
        command.add_argument("--work-dir", type=Path, required=True, help="the run's work dir")
        if name in ("classify", "push-bundle"):
            for flag, check in TARGET_ARGUMENTS.items():
                command.add_argument(f"--{flag}", required=True, type=check)
    commands.choices["submit"].add_argument(
        "--resolution", nargs=2, action="append", required=True, metavar=("PATH", "NOTE")
    )
    commands.choices["bundle"].add_argument(
        "--check-command", required=True, help="the caller's check command, run by bash"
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
            report = classify(args.work_dir, Target(**given))
        elif args.command == "submit":
            code, report = submit(args.work_dir, dict(args.resolution))
        elif args.command == "bundle":
            report = bundle(args.work_dir, args.check_command)
        elif args.command == "push-bundle":
            report = push_bundle(args.work_dir, Target(**given), client)
        else:
            target = load_target(args.work_dir)
            report = record(args.work_dir, UNSURE, target, category=args.category)
    except (UsageError, GitError, BrokenMergeError, FetchError, OSError) as error:
        print(f"{SCRIPT}: {error}", file=sys.stderr)
        if args.work_dir.is_dir():
            stderr = error.stderr if isinstance(error, GitError) else ""
            store_diagnostic(args.work_dir, f"{SCRIPT} {args.command}", str(error), stderr)
        return EXIT_USAGE if isinstance(error, UsageError) else EXIT_FAILED
    print(json.dumps(report))
    return code


if __name__ == "__main__":
    sys.exit(main())
