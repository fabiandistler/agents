#!/usr/bin/env python3
"""The model-free gate of the Conflict merge task (spec #1461, ADR-0040).

`plan` lists the repository's open pull requests and decides for each one
`fix` or `skip`, with a reason, by ``conflict_merge_policy``. It reads the
default branch, the open pull requests, and the single pull request endpoint
of each in-scope one, re-reading those whose mergeability GitHub has not yet
computed. It writes nothing.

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

import conflict_merge_policy as policy
from pr_cli import repo_argument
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

HELP_EPILOG = """\
stdout: plan {"repository", "default_branch", "pull_requests": [{"number",
  "decision", "reason"}]}, one entry per open pull request, lowest number first.
decisions: fix (GitHub reports mergeable false with mergeable_state dirty),
  skip (out of scope, no conflict, or mergeability still unknown after the
  last re-read; an unknown one is also logged on stderr).
plan reads only and writes nothing. It re-reads pull requests whose mergeable
is still null up to five times, about two minutes in all.
exit codes: 0 decided; 1 GitHub API error; 2 usage error.
env: GITHUB_TOKEN.

examples:
  conflict_merge_gate.py plan --repo owner/repo
  GITHUB_TOKEN="$(gh auth token)" conflict_merge_gate.py plan --repo owner/repo
"""


def _default_branch(client: ReadClient, repo: str) -> str:
    payload = get_json(client, f"/repos/{repo}")
    branch = payload.get("default_branch") if isinstance(payload, dict) else None
    if not isinstance(branch, str) or not branch:
        raise FetchError(f"GitHub API returned a malformed repository for GET /repos/{repo}")
    return branch


def _number(pull: dict, path: str) -> int:
    number = pull.get("number")
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise FetchError(f"GitHub API returned a pull request without a number for GET {path}")
    return number


def _read_mergeability(client: ReadClient, repo: str, number: int) -> policy.PlanEntry | None:
    path = f"/repos/{repo}/pulls/{number}"
    pull = get_json(client, path)
    if not isinstance(pull, dict) or pull.get("number") != number:
        raise FetchError(f"GitHub API returned a malformed pull request for GET {path}")
    return policy.mergeability(pull)


def plan(
    client: ReadClient,
    repo: str,
    *,
    sleep: Callable[[float], None],
    log: Callable[[str], None],
) -> dict:
    """Decide every open pull request.

    ``sleep`` waits between re-reads; ``log`` reports each pull request still unknown.
    """
    default_branch = _default_branch(client, repo)
    list_path = f"/repos/{repo}/pulls"
    entries: dict[int, policy.PlanEntry] = {}
    candidates: list[int] = []
    for pull in paginate(client, list_path, {"state": "open"}):
        number = _number(pull, list_path)
        reason = policy.scope_skip(pull, repo, default_branch)
        if reason is None:
            candidates.append(number)
        else:
            entries[number] = policy.PlanEntry(number, policy.SKIP, reason)
    # The first read of every candidate starts GitHub's computations in parallel.
    pending = []
    for number in candidates:
        found = _read_mergeability(client, repo, number)
        if found is None:
            pending.append(number)
        else:
            entries[number] = found
    for wait in policy.REREAD_WAITS:
        if not pending:
            break
        sleep(wait)
        still = []
        for number in pending:
            found = _read_mergeability(client, repo, number)
            if found is None:
                still.append(number)
            else:
                entries[number] = found
        pending = still
    for number in pending:
        log(f"pull request #{number}: mergeability unknown after the last read; skipped")
        entries[number] = policy.unknown(number)
    return {
        "repository": repo,
        "default_branch": default_branch,
        "pull_requests": [entries[number].as_json() for number in sorted(entries)],
    }


def _log(message: str) -> None:
    print(f"conflict_merge_gate.py: {message}", file=sys.stderr)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Decide which bot pull requests the Conflict merge task fixes.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    planner = commands.add_parser(
        "plan",
        help="list the open pull requests with fix or skip; writes nothing",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    planner.add_argument("--repo", required=True, type=repo_argument, help="OWNER/REPO")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            raise MissingTokenError("GITHUB_TOKEN is not set")
        report = plan(GitHubClient(token), args.repo, sleep=time.sleep, log=_log)
    except FetchError as error:
        print(json.dumps({"action": "failed", "reason": str(error)}))
        print(f"conflict_merge_gate.py: {error}", file=sys.stderr)
        return EXIT_FAILED
    print(json.dumps(report))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
