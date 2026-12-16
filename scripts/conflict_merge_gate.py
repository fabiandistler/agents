#!/usr/bin/env python3
"""The model-free gate of the Conflict merge task (spec #1461, ADR-0040).

`plan` lists the repository's open pull requests, or only the one `--pr`
names, and decides for each one `fix` or `skip`, with a reason, by
``conflict_merge_policy``. It reads the default branch, the open pull
requests, and the single pull request endpoint of each in-scope one,
re-reading those whose mergeability GitHub has not yet computed. For each
conflicted one it reads the comments (Rework's and its own
markers) and, on a `claude/` branch, the head commit. It writes nothing.
`decide --write` decides the same and posts the try marker on each picked
pull request before it prints the list the fix jobs read.

`receive` and `outcome` run in a fix or push leg, without a token: `receive`
checks the gate job's values before the leg uses them, as Rework's gate does,
and `outcome` reads the outcome file the leg's `conflict_merge_push.py` wrote,
and without a valid one prints the script's diagnostic.

Runs with GITHUB_TOKEN. Standard library only. Prints one JSON object; errors
name the API call and status, never pull request text.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import conflict_merge_policy as policy
import factory_github
from conflict_merge_checks import CHECK_LOG, check_failure
from conflict_merge_workdir import (
    CHECKS_RED,
    DIAGNOSTIC_FILE,
    OUTCOME_FILE,
    OUTCOMES,
    READY,
    TARGET_ARGUMENTS,
    diagnostic_lines,
)
from factory_handoff import is_conflict_merge_branch
from github_events import parse_timestamp
from implementer_setup import MODEL_PATTERN
from pr_cli import SHA_PATTERN, positive_int_argument, repo_argument, sha_argument
from pr_github import comment_entry
from pr_github_client import (
    FetchError,
    GitHubClient,
    MissingTokenError,
    ReadClient,
    get_json,
    paginate,
)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

HELP_EPILOG = (
    """\
stdout: plan and decide {"repository", "default_branch", "main_sha",
  "pull_requests": [{"number", "decision", "reason"}], "fixes": [{"number",
  "branch", "head_sha"}]}, one entry per open pull request, lowest number first;
  "fixes" is the list the fix jobs read.
decisions: fix (GitHub reports mergeable false with mergeable_state dirty, and
  no live skip applies; at most 3, lowest number first), skip (out of scope, no
  conflict, mergeability still unknown after the last re-read and logged on
  stderr, a claude/ head commit under 60 minutes old, a bot Rework round for
  the live head under 75 minutes old or a queued one, a bot try marker for
  this main commit, a bot hand-off marker for the live head, or over the cap).
plan and decide without --write write nothing. decide --write posts a try
marker comment on each picked pull request before it prints the list. Pull
requests whose mergeable is still null are re-read up to five times, about
two minutes in all.
--main SHA names the main commit to merge; default: the default branch's tip.
--pr N reads and decides only pull request N (a manual run), open or not.
"""
    + f"""\
receive (a leg, no token) prints the gate's values it checked as key=value lines
  for $GITHUB_OUTPUT: pr, branch, head, main, and model with --model.
outcome (a leg, no token) prints outcome=<outcome> from WORK_DIR/{OUTCOME_FILE}, empty
  when none is valid: missing, not this leg's, outside the closed list, or {READY}
  after push-bundle (--job push). --summary FILE gets one line, or RUN FAILED;
  after checks-red also why, from the outcome's "check" and the capped check log.
  Without a valid outcome it prints WORK_DIR/{DIAGNOSTIC_FILE}, capped, on stderr
  and in the summary, each line behind the file name.
exit codes: 0 decided; 1 GitHub API error; 2 usage error. receive and outcome
  exit 0, or 2 for a value they refuse.
env: GITHUB_TOKEN (plan and decide).

examples:
  conflict_merge_gate.py plan --repo owner/repo
  conflict_merge_gate.py decide --repo owner/repo --main "$GITHUB_SHA" --write
  conflict_merge_gate.py plan --repo owner/repo --pr 42
  GITHUB_TOKEN="$(gh auth token)" conflict_merge_gate.py plan --repo owner/repo
  conflict_merge_gate.py receive --repo owner/repo --pr 42 --branch agent/issue-7 \\
      --head <sha> --main <sha> --model opus --check-command="make check"
  conflict_merge_gate.py outcome --work-dir "$RUNNER_TEMP/conflict-merge" --job fix \\
      --pr 42 --head <sha> --main <sha> --summary "$RUNNER_TEMP/run-summary.md"
"""
)


@dataclass(frozen=True)
class Clock:
    """The gate's time: it waits before each re-read and dates the live skips."""

    sleep: Callable[[float], None]
    now: Callable[[], datetime]


def _number(pull: dict, path: str) -> int:
    number = pull.get("number")
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise FetchError(f"GitHub API returned a pull request without a number for GET {path}")
    return number


def _read_pull(client: ReadClient, repo: str, number: int) -> dict:
    path = f"/repos/{repo}/pulls/{number}"
    pull = get_json(client, path)
    if not isinstance(pull, dict) or pull.get("number") != number:
        raise FetchError(f"GitHub API returned a malformed pull request for GET {path}")
    return pull


def _main_tip(client: ReadClient, repo: str, branch: str) -> str:
    path = f"/repos/{repo}/branches/{branch}"
    payload = get_json(client, path)
    commit = payload.get("commit") if isinstance(payload, dict) else None
    sha = commit.get("sha") if isinstance(commit, dict) else None
    if not isinstance(sha, str) or not SHA_PATTERN.fullmatch(sha):
        raise FetchError(f"GitHub API returned a malformed branch for GET {path}")
    return sha


def _timestamp(value: object, path: str) -> datetime:
    malformed = FetchError(f"GitHub API returned a malformed time for GET {path}")
    if not isinstance(value, str):
        raise malformed
    try:
        return parse_timestamp(value)
    except ValueError as error:
        raise malformed from error


def _comments(client: ReadClient, repo: str, number: int) -> list[dict]:
    path = f"/repos/{repo}/issues/{number}/comments"
    return [
        {**comment_entry(item), "created_at": _timestamp(item.get("created_at"), path)}
        for item in paginate(client, path)
    ]


def _committed(client: ReadClient, repo: str, sha: str) -> datetime:
    path = f"/repos/{repo}/git/commits/{sha}"
    payload = get_json(client, path)
    committer = payload.get("committer") if isinstance(payload, dict) else None
    return _timestamp(committer.get("date") if isinstance(committer, dict) else None, path)


def _live_fix(
    client: ReadClient, repo: str, pull: dict, main_sha: str, now: datetime
) -> tuple[policy.PlanEntry, dict | None]:
    """The conflicted pull request's entry after the live skips, and its fix if it stays one."""
    number = pull["number"]
    head = pull.get("head")
    branch = head.get("ref") if isinstance(head, dict) else None
    head_sha = head.get("sha") if isinstance(head, dict) else None
    if (
        not isinstance(branch, str)
        or not is_conflict_merge_branch(branch)
        or not isinstance(head_sha, str)
        or not SHA_PATTERN.fullmatch(head_sha)
    ):
        raise FetchError(
            f"GitHub API returned a malformed head for GET /repos/{repo}/pulls/{number}"
        )
    committed = (
        _committed(client, repo, head_sha) if branch.startswith(policy.SESSION_PREFIX) else None
    )
    reason = policy.live_skip(
        branch,
        head_sha,
        main_sha,
        _comments(client, repo, number),
        now=now,
        head_committed=committed,
    )
    if reason is not None:
        return policy.PlanEntry(number, policy.SKIP, reason), None
    entry = policy.PlanEntry(number, policy.FIX, "GitHub reports a merge conflict")
    return entry, {"number": number, "branch": branch, "head_sha": head_sha}


def _settle(
    client: ReadClient,
    repo: str,
    candidates: list[int],
    *,
    sleep: Callable[[float], None],
    log: Callable[[str], None],
) -> tuple[dict[int, policy.PlanEntry], dict[int, dict]]:
    """Each candidate's mergeability entry, and the last read of each conflicted one.

    The first read of every candidate starts GitHub's computations in parallel;
    only those still `null` are read again, after each wait.
    """
    entries: dict[int, policy.PlanEntry] = {}
    conflicted: dict[int, dict] = {}
    pending = candidates
    for wait in (None, *policy.REREAD_WAITS):
        if not pending:
            break
        if wait is not None:
            sleep(wait)
        still = []
        for number in pending:
            pull = _read_pull(client, repo, number)
            found = policy.mergeability(pull)
            if found is None:
                still.append(number)
                continue
            entries[number] = found
            if found.decision == policy.FIX:
                conflicted[number] = pull
        pending = still
    for number in pending:
        log(f"pull request #{number}: mergeability unknown after the last read; skipped")
        entries[number] = policy.unknown(number)
    return entries, conflicted


def plan(
    client: ReadClient,
    repo: str,
    main_sha: str | None,
    *,
    clock: Clock,
    log: Callable[[str], None],
    only: int | None = None,
) -> dict:
    """Decide every open pull request; writes nothing.

    ``main_sha`` is the main commit to merge, main's tip when None. ``clock``
    waits between re-reads and dates the live skips; ``log`` reports each pull
    request still unknown; ``only`` names the one pull request to read
    instead of the open ones. The report's ``fixes`` is the fix jobs' list.
    """
    default_branch = factory_github.default_branch(client, repo)
    main_sha = main_sha or _main_tip(client, repo, default_branch)
    list_path = f"/repos/{repo}/pulls"
    entries: dict[int, policy.PlanEntry] = {}
    candidates: list[int] = []
    listed = (
        paginate(client, list_path, {"state": "open"})
        if only is None
        else [_read_pull(client, repo, only)]
    )
    for pull in listed:
        number = _number(pull, list_path)
        reason = policy.scope_skip(pull, repo, default_branch)
        if reason is None:
            candidates.append(number)
        else:
            entries[number] = policy.PlanEntry(number, policy.SKIP, reason)
    settled, conflicted = _settle(client, repo, candidates, sleep=clock.sleep, log=log)
    entries.update(settled)
    now = clock.now()
    fixes: dict[int, dict] = {}
    for number in sorted(conflicted):
        entries[number], fix = _live_fix(client, repo, conflicted[number], main_sha, now)
        if fix is not None:
            fixes[number] = fix
    decided = policy.cap(list(entries.values()))
    return {
        "repository": repo,
        "default_branch": default_branch,
        "main_sha": main_sha,
        "pull_requests": [entry.as_json() for entry in decided],
        "fixes": [fixes[entry.number] for entry in decided if entry.decision == policy.FIX],
    }


def post_try_markers(client: GitHubClient, report: dict) -> None:
    """Spend each picked pull request's try for the report's main commit.

    Runs before the report is printed, so the fix jobs never get a list
    whose tries were not recorded.
    """
    for fix in report["fixes"]:
        client.post(
            f"/repos/{report['repository']}/issues/{fix['number']}/comments",
            {"body": policy.try_comment(report["main_sha"], fix["head_sha"])},
        )


# The leg's values and the outcome file's fields that must hold them.
LEG_FIELDS = {"pr": "pull_request", "head": "head", "main": "main"}


def received(args: argparse.Namespace) -> list[str]:
    """The gate job's values as a leg takes them; argparse checked each one."""
    values = {"pr": args.pr, "branch": args.branch, "head": args.head, "main": args.main}
    values["model"] = args.model
    return [f"{name}={value}" for name, value in values.items() if value is not None]


def leg_record(work_dir: Path, leg: dict, job: str) -> tuple[dict | None, str]:
    """The leg's recorded outcome file, or None and why no valid one is recorded.

    ``leg`` holds the gate's pull request, head and main; a record for another
    one is not this leg's. push-bundle replaces ``ready``, so in the push job
    ``ready`` means it recorded nothing.
    """
    try:
        recorded = json.loads((work_dir / OUTCOME_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, f"no outcome file {OUTCOME_FILE}"
    except ValueError:
        recorded = None
    if not isinstance(recorded, dict):
        return None, f"{OUTCOME_FILE} is not a JSON object"
    if {name: recorded.get(field) for name, field in LEG_FIELDS.items()} != leg:
        return None, f"{OUTCOME_FILE} names another pull request or commit"
    outcome = recorded.get("outcome")
    if outcome not in OUTCOMES:
        return None, f"the outcome in {OUTCOME_FILE} is not in the closed list"
    if job == "push" and outcome == READY:
        return None, "push-bundle recorded no outcome"
    return recorded, ""


def leg_outcome(work_dir: Path, leg: dict, job: str) -> tuple[str | None, str]:
    """The leg's recorded outcome, or None and why no valid one is recorded."""
    recorded, reason = leg_record(work_dir, leg, job)
    return (recorded["outcome"] if recorded is not None else None), reason


def run_summary(leg: dict, recorded: dict | None, reason: str, work_dir: Path) -> str:
    """The run summary; a ``RUN FAILED`` first line makes the report step fail the job.

    After ``checks-red`` it also shows why, from the outcome file and the check log.
    """
    if recorded is not None:
        outcome = recorded["outcome"]
        line = f"Conflict merge of main `{leg['main'][:7]}` into #{leg['pr']}: {outcome}.\n"
        if outcome != CHECKS_RED:
            return line
        return line + check_failure(work_dir / CHECK_LOG, recorded.get("check"))
    # An indented code block: Markdown shows the untrusted text as text.
    shown = "".join(f"    {line}\n" for line in diagnostic_lines(work_dir))
    return (
        "RUN FAILED: the conflict merge recorded no valid outcome\n"
        f"Pull request #{leg['pr']}, main `{leg['main'][:7]}`: {reason}.\n"
    ) + (f"\n{shown}" if shown else f"No `{DIAGNOSTIC_FILE}` in the work directory.\n")


def _log(message: str) -> None:
    print(f"conflict_merge_gate.py: {message}", file=sys.stderr)


def _model(value: str) -> str:
    if not MODEL_PATTERN.fullmatch(value):
        raise argparse.ArgumentTypeError("must be a model alias or ID")
    return value


def _check_command(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("must not be empty")
    return value


def _leg_parsers(commands: argparse._SubParsersAction) -> None:
    """`receive` and `outcome`, the checks one fix or push leg runs."""
    receive = commands.add_parser("receive", help="check the gate's values in a leg")
    for flag, check in TARGET_ARGUMENTS.items():
        receive.add_argument(f"--{flag}", required=True, type=check)
    receive.add_argument("--model", type=_model, help="the caller's model input")
    receive.add_argument("--check-command", type=_check_command, help="the caller's input")
    outcome = commands.add_parser("outcome", help="read a leg's outcome file")
    outcome.add_argument("--work-dir", type=Path, required=True, help="the leg's work dir")
    outcome.add_argument("--job", required=True, choices=("fix", "push"))
    for flag in LEG_FIELDS:
        outcome.add_argument(f"--{flag}", required=True, type=TARGET_ARGUMENTS[flag])
    outcome.add_argument("--summary", type=Path, help="write the run summary to FILE")


def _leg(args: argparse.Namespace) -> int:
    if args.command == "receive":
        print("\n".join(received(args)))
        return EXIT_OK
    leg = {name: getattr(args, name) for name in LEG_FIELDS}
    recorded, reason = leg_record(args.work_dir, leg, args.job)
    if args.summary is not None:
        summary = run_summary(leg, recorded, reason, args.work_dir)
        args.summary.write_text(summary, encoding="utf-8")
    if recorded is None:
        _log(f"pull request #{args.pr}: {reason}")
        for line in diagnostic_lines(args.work_dir):
            _log(line)
    print(f"outcome={recorded['outcome'] if recorded is not None else ''}")
    return EXIT_OK


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Decide which bot pull requests the Conflict merge task fixes.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, summary in (
        ("plan", "list the open pull requests with fix or skip; writes nothing"),
        ("decide", "decide as plan; with --write, post the try markers first"),
    ):
        command = commands.add_parser(
            name,
            help=summary,
            epilog=HELP_EPILOG,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        command.add_argument("--repo", required=True, type=repo_argument, help="OWNER/REPO")
        command.add_argument("--main", type=sha_argument, help="main commit SHA (default: the tip)")
        command.add_argument(
            "--pr", type=positive_int_argument, help="only this pull request (manual run)"
        )
        if name == "decide":
            command.add_argument(
                "--write", action="store_true", help="post a try marker on each picked pull request"
            )
    _leg_parsers(commands)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command in ("receive", "outcome"):
        return _leg(args)
    try:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            raise MissingTokenError("GITHUB_TOKEN is not set")
        client = GitHubClient(token)
        report = plan(
            client,
            args.repo,
            args.main,
            clock=Clock(time.sleep, lambda: datetime.now(tz=timezone.utc)),
            log=_log,
            only=args.pr,
        )
        if getattr(args, "write", False):
            post_try_markers(client, report)
    except FetchError as error:
        print(json.dumps({"action": "failed", "reason": str(error)}))
        print(f"conflict_merge_gate.py: {error}", file=sys.stderr)
        return EXIT_FAILED
    print(json.dumps(report))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
