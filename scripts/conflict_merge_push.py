#!/usr/bin/env python3
"""Merge-and-push CLI of the Conflict merge task's fix job (spec #1461, ADR-0040).

The fix job merges the gate's main commit into a conflicted bot pull request.
``classify`` runs on a checkout of the gate's head before any setup or model
run: ``moved`` if the checked-out tip is not the gate's head, ``clean`` if git
merges the main commit cleanly, ``unsure`` if a conflicted path lies where the
App token cannot write or the headless model cannot edit; otherwise it records
the conflicted paths and the run goes on. A plain step then starts the merge
(``git merge --no-ff --no-commit``) and the model resolves the conflicted files.

The model ends with ``push`` or ``give-up``. ``push`` checks in code what the
prompt asks: no conflict marker or unmerged path is left, and only conflicted
paths differ from git's automatic merge result. A failed check names the paths
and may be retried; the third failure is final (``out-of-scope``). It then runs
the check script (once more after a tool rewrote conflicted paths; red is final,
``checks-red``), reads the pull request again, commits with git's default merge
message and pushes without force to the pull request's branch only. The re-read
comes before the commit, so a GitHub API failure leaves the merge in progress
and ``push`` can run again.

``push`` and ``give-up`` re-check classify's record: the branch name and both
SHAs, and the conflicted paths against git's automatic merge. The record, the
check script path and the failure counter stay trusted, so the work directory
must lie outside what the model may write.

Every argument the push needs is recorded by ``classify`` in the work
directory, so the model passes only ``--work-dir``. The work directory receives
exactly one outcome file per run. Standard library only. Log and error lines
name paths, SHAs and outcomes, never file contents or pull request text.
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

from factory_handoff import WORKFLOWS_DIR, is_conflict_merge_branch
from pr_cli import positive_int_argument, repo_argument
from pr_github_client import FetchError, GitHubClient, MissingTokenError, ReadClient, get_json
from pr_labels import DO_NOT_MERGE

SCRIPT = "conflict_merge_push.py"

# The closed list of outcomes (spec #1461, "Outcomes"). The first four end the
# fix; the others hand the pull request to a person.
PUSHED = "pushed"
CLEAN = "clean"
MOVED = "moved"
CLOSED = "closed"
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
    UNSURE,
    CHECKS_RED,
    OUT_OF_SCOPE,
    PUSH_REFUSED,
    WORKFLOW_PERMISSION,
)
HANDOFF_OUTCOMES = (UNSURE, CHECKS_RED, OUT_OF_SCOPE, PUSH_REFUSED, WORKFLOW_PERMISSION)

# Why an outcome is `unsure`: classify's own, then the ones the model may give.
PROTECTED_PATH = "protected-path"
GIVE_UP_CATEGORIES = ("conflicting-intent", "needs-context", "unreadable-file")

# The App token cannot write workflows; the headless model cannot edit `.claude/`.
PROTECTED_PREFIXES = (f"{WORKFLOWS_DIR}/", ".claude/")
MAX_SCOPE_FAILURES = 3
REMOTE = "origin"
# The check script runs repository code the model just edited: it gets no token.
TOKEN_VARIABLES = ("GH_TOKEN", "GITHUB_TOKEN")
# No hook of the checkout runs: the model could plant one, and a hook the setup
# installed could rewrite the merge commit after the scope check.
NO_HOOKS = ("-c", "core.hooksPath=/dev/null")

STATE_FILE = "conflicts.json"
OUTCOME_FILE = "outcome.json"
FAILURES_FILE = "scope-failures"
CHECK_LOG = "check.log"

# A conflict marker at the start of a line: ours, the diff3 base, or theirs.
# `=======` alone is left out: it also underlines a Markdown heading.
_MARKER = re.compile(rb"^(?:<{7}|\|{7}|>{7})(?: |\r?$)", re.MULTILINE)
_SHA = re.compile(r"[0-9a-f]{40}")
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
  classify  on a checkout of the gate's head, before the setup command: records
            moved, clean or unsure (a conflicted path under {", ".join(PROTECTED_PREFIXES)}),
            or writes the conflicted paths to WORK_DIR/{STATE_FILE} for the model.
  push      after the model resolved the conflicted files of the merge in progress:
            checks, runs the check script, commits and pushes; records the outcome.
  give-up   records unsure with a category: {", ".join(GIVE_UP_CATEGORIES)}.

outcome file: WORK_DIR/{OUTCOME_FILE}, written once per run, a JSON object with
  "outcome", "pull_request", "head", "main", and "category" for unsure, "paths"
  for out-of-scope and a protected unsure, "commit" for pushed.
  The check script's output goes to WORK_DIR/{CHECK_LOG}.
outcomes: {", ".join(OUTCOMES[:5])},
  {", ".join(OUTCOMES[5:])}.
stdout: one JSON object, {{"outcome": ...}} once recorded; classify of a conflict
  {{"outcome": null, "paths": [...]}}; a retryable push failure {{"outcome": null,
  "retry": n, "paths": [...]}}.
exit codes: 0 outcome recorded, or classify found a conflict for the model;
  1 git or GitHub API failure, or a broken merge state (no outcome recorded;
  a GitHub API failure comes before the commit, so push may run again);
  2 usage error, also a work directory without classify's record or with an
  outcome already recorded; 3 push found a conflict marker, an unmerged path or a
  change outside the conflicted paths (named on stderr): fix them and run push
  again; the {MAX_SCOPE_FAILURES}rd such failure records {OUT_OF_SCOPE} and exits 0.
env: GH_TOKEN (push: the re-read of the pull request; the check script runs
  without GH_TOKEN and GITHUB_TOKEN). No git call runs a hook of the checkout.

examples:
  {SCRIPT} classify --work-dir "$RUNNER_TEMP/conflict-merge" --repo owner/repo \\
      --pr 42 --branch agent/issue-7 --head <sha> --main <sha> \\
      --check-script "$RUNNER_TEMP/check-command.sh"
  {SCRIPT} push --work-dir "$RUNNER_TEMP/conflict-merge"
  {SCRIPT} give-up --work-dir "$RUNNER_TEMP/conflict-merge" --category needs-context
"""


class GitError(RuntimeError):
    """A git command failed; the message names the subcommand and its exit status."""


class UsageError(RuntimeError):
    """The work directory does not fit the subcommand."""


class BrokenMergeError(RuntimeError):
    """The merge the push expects is no longer in progress."""


@dataclass(frozen=True)
class Target:
    """What classify verified, and what every later subcommand acts on."""

    repo: str
    pr: int
    branch: str
    head: str
    main: str
    check_script: str
    paths: tuple[str, ...] = ()

    def fields(self) -> dict:
        return {"pull_request": self.pr, "head": self.head, "main": self.main}


def _git_status(*args: str) -> subprocess.CompletedProcess[str]:
    """Run git with fixed arguments in the working directory, whatever its exit status.

    Every git call of this script goes through here: none rebases, none forces
    a push, and none runs a hook of the checkout.
    """
    return subprocess.run(  # noqa: S603 -- git with an argument list, no shell.
        ["git", *NO_HOOKS, *args],  # noqa: S607 -- git resolves from PATH.
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "GIT_LITERAL_PATHSPECS": "1"},
    )


def git(*args: str) -> str:
    """Run git and return its stdout; GitError names the subcommand when it fails."""
    completed = _git_status(*args)
    if completed.returncode != 0:
        raise GitError(f"git {args[0]} exited {completed.returncode}")
    return completed.stdout


def _nul_list(output: str) -> list[str]:
    return [entry for entry in output.split("\0") if entry]


def auto_merge(head: str, main: str) -> tuple[str, list[str]]:
    """Git's automatic merge of ``main`` into ``head``: its tree and its conflicted paths."""
    for commit in (head, main):
        git("rev-parse", "-q", "--verify", f"{commit}^{{commit}}")
    completed = _git_status(
        "merge-tree", "--write-tree", "--name-only", "-z", "--no-messages", head, main
    )
    listed = _nul_list(completed.stdout)
    if completed.returncode not in (0, 1) or not listed:
        raise GitError(f"git merge-tree exited {completed.returncode}")
    tree, *paths = listed
    return tree, sorted(set(paths))


def _sha(value: str, flag: str) -> str:
    if _SHA.fullmatch(value) is None:
        raise argparse.ArgumentTypeError(f"{flag} must be a full lowercase commit SHA")
    return value


def _branch(value: str) -> str:
    if not is_conflict_merge_branch(value):
        raise argparse.ArgumentTypeError(
            "must be a branch under agent/, maintenance/ or claude/ with a safe name"
        )
    return value


def _outcome_path(work_dir: Path) -> Path:
    return work_dir / OUTCOME_FILE


def record(work_dir: Path, outcome: str, target: Target, **extra: object) -> dict:
    """Write the run's one outcome file; a second one is a usage error."""
    payload = {"outcome": outcome, **target.fields(), **extra}
    try:
        with _outcome_path(work_dir).open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(payload) + "\n")
    except FileExistsError as error:
        raise UsageError(f"an outcome is already recorded in {OUTCOME_FILE}") from error
    print(f"{SCRIPT}: outcome {outcome} for #{target.pr} at main {target.main}", file=sys.stderr)
    return payload


def load_target(work_dir: Path) -> Target:
    """Classify's record of a conflict; UsageError when there is none or the run is decided."""
    if _outcome_path(work_dir).exists():
        raise UsageError(f"an outcome is already recorded in {OUTCOME_FILE}")
    try:
        stored = json.loads((work_dir / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise UsageError(f"no conflict recorded by classify in {STATE_FILE}") from error
    try:
        return Target(
            repo=stored["repo"],
            pr=stored["pr"],
            branch=_branch(stored["branch"]),
            head=_sha(stored["head"], "head"),
            main=_sha(stored["main"], "main"),
            check_script=stored["check_script"],
            paths=tuple(stored["paths"]),
        )
    except (KeyError, TypeError, argparse.ArgumentTypeError) as error:
        raise UsageError(f"{STATE_FILE} is not a record that classify wrote") from error


def classify(work_dir: Path, target: Target) -> dict:
    """Decide before any model run whether the merge needs the model."""
    work_dir.mkdir(parents=True, exist_ok=True)
    if _outcome_path(work_dir).exists() or (work_dir / STATE_FILE).exists():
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


def _has_marker(path: str) -> bool:
    file = Path(path)
    return file.is_file() and _MARKER.search(file.read_bytes()) is not None


def _changed_paths(tree: str) -> set[str]:
    """Paths whose worktree or index differs from ``tree``, and new untracked files."""
    return {
        *_nul_list(git("diff", "--name-only", "-z", tree, "--")),
        *_nul_list(git("diff", "--cached", "--name-only", "-z", tree, "--")),
        *_nul_list(git("ls-files", "--others", "--exclude-standard", "-z")),
    }


def scope_failures(target: Target) -> list[str]:
    """The paths that block a push: a marker, an unmerged path, or a change out of scope."""
    if git("rev-parse", "HEAD").strip() != target.head:
        raise BrokenMergeError("HEAD is no longer the gate's head; do not commit yourself")
    if _git_status("rev-parse", "-q", "--verify", "MERGE_HEAD").stdout.strip() != target.main:
        raise BrokenMergeError(f"no merge of {target.main} is in progress")
    tree, paths = auto_merge(target.head, target.main)
    if tuple(paths) != target.paths:
        raise BrokenMergeError(f"the paths in {STATE_FILE} differ from git's automatic merge")
    allowed = set(paths)
    unmerged = set(_nul_list(git("diff", "--name-only", "-z", "--diff-filter=U")))
    outside = _changed_paths(tree) - allowed
    marked = {path for path in allowed if _has_marker(path)}
    return sorted(outside | marked | (unmerged - allowed))


def _count_failure(work_dir: Path) -> int:
    counter = work_dir / FAILURES_FILE
    count = int(counter.read_text(encoding="utf-8")) + 1 if counter.exists() else 1
    counter.write_text(f"{count}\n", encoding="utf-8")
    return count


def _stage(paths: Sequence[str]) -> None:
    git("add", "-A", "--", *paths)
    if git("ls-files", "-u", "-z"):
        raise BrokenMergeError("unmerged index entries remain after staging the conflicted paths")


def run_checks(work_dir: Path, target: Target) -> bool:
    """Run the check script, once more after it rewrote conflicted paths; True when green.

    A change outside the conflicted paths (written, staged or new), or a second
    rewrite, is not green. The script runs without the GitHub token.
    """
    log = work_dir / CHECK_LOG
    tree, _ = auto_merge(target.head, target.main)
    check_env = {k: v for k, v in os.environ.items() if k not in TOKEN_VARIABLES}
    for attempt in (1, 2):
        with log.open("a", encoding="utf-8") as output:
            completed = subprocess.run(  # noqa: S603 -- bash runs the caller's check script.
                ["bash", target.check_script],  # noqa: S607 -- bash resolves from PATH.
                stdout=output,
                stderr=subprocess.STDOUT,
                check=False,
                env=check_env,
            )
        outside = sorted(_changed_paths(tree) - set(target.paths))
        if outside:
            print(f"{SCRIPT}: the check script changed {', '.join(outside)}", file=sys.stderr)
            return False
        rewritten = _nul_list(git("diff", "--name-only", "-z"))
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


def push_branch(target: Target) -> str:
    """Push HEAD to the pull request's branch without force; the outcome it gives."""
    completed = _git_status(
        "push",
        "--no-verify",
        "--porcelain",
        "--no-follow-tags",
        REMOTE,
        f"HEAD:refs/heads/{target.branch}",
    )
    if completed.returncode == 0:
        return PUSHED
    if _WORKFLOW_REFUSAL.search(completed.stderr):
        return WORKFLOW_PERMISSION
    return PUSH_REFUSED


def push(work_dir: Path, client: ReadClient | None) -> tuple[int, dict]:
    target = load_target(work_dir)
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
    stop = pull_stop(client or GitHubClient(_token()), target)
    if stop is not None:
        return EXIT_OK, record(work_dir, stop, target)
    git("commit", "--no-verify", "--no-edit", "-q")
    commit = git("rev-parse", "HEAD").strip()
    outcome = push_branch(target)
    extra = {"commit": commit} if outcome == PUSHED else {}
    return EXIT_OK, record(work_dir, outcome, target, **extra)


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
    for name in ("classify", "push", "give-up"):
        command = commands.add_parser(name)
        command.add_argument("--work-dir", type=Path, required=True, help="the run's work dir")
    classify_command = commands.choices["classify"]
    classify_command.add_argument("--repo", required=True, type=repo_argument, help="OWNER/REPO")
    classify_command.add_argument("--pr", required=True, type=positive_int_argument)
    classify_command.add_argument("--branch", required=True, type=_branch)
    classify_command.add_argument("--head", required=True, type=lambda v: _sha(v, "--head"))
    classify_command.add_argument("--main", required=True, type=lambda v: _sha(v, "--main"))
    classify_command.add_argument(
        "--check-script", required=True, help="the caller's check command as a bash script"
    )
    commands.choices["give-up"].add_argument(
        "--category", required=True, choices=GIVE_UP_CATEGORIES
    )
    return parser


def main(argv: list[str] | None = None, client: ReadClient | None = None) -> int:
    args = _parser().parse_args(argv)
    code = EXIT_OK
    try:
        if args.command == "classify":
            target = Target(
                args.repo, args.pr, args.branch, args.head, args.main, args.check_script
            )
            report = classify(args.work_dir, target)
        elif args.command == "push":
            code, report = push(args.work_dir, client)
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
