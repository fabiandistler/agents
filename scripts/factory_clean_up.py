#!/usr/bin/env python3
"""Finish bot merges, and delete the empty claim branches of closed issues (#1607).

GitHub records a merge through auto-merge that GITHUB_TOKEN armed as merged by
`github-actions[bot]`, closes no linked issue and deletes no head branch. For
such merges of the last 14 days this closes the issues the body closes and
deletes the branch. An issue that was reopened since the merge stays open, and a
branch that moved on stays. So does every branch that an open pull request uses.

A run or session that ends without a commit leaves its claim behind: the branch
`agent/issue-<n>`, on a commit of the default branch. While it sits there,
Dependabot takes every pin on that commit for current (ADR-0018, open question
5). The empty branch of an open issue stays, because the next run reclaims it,
and a branch with commits stays for a person.

Model-free, standard library only. Prints the plan as one JSON object, then
carries it out; errors name the API call and status, never issue text.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import pr_cli
from check_pr_issue_links import native_closing_references
from factory_github import default_branch
from factory_handoff import WORKFLOW_BOT_LOGIN, agent_branch_issue
from github_events import parse_timestamp
from implementer_intake import has_own_commits
from pr_github_client import (
    FetchError,
    GitHubClient,
    client_from_env,
    get_json,
    iter_items,
    paginate,
)

MERGE_WINDOW = timedelta(days=14)

HELP_EPILOG = """\
stdout: the plan as JSON: "dry_run", the "issues" to close and the branches to delete,
        "merged_branches" and "claim_branches"; one branch can be in both.
exit: 0 done | 1 no token, or a GitHub request failed (cause on stderr) | 2 usage error
env: GITHUB_TOKEN (contents: write, issues: write, pull-requests: read).

examples:
  factory_clean_up.py --repo owner/repo --dry-run
  factory_clean_up.py --repo owner/repo
"""


@dataclass(frozen=True)
class Plan:
    """The issues one run closes and the branches it deletes, by the rule that names them."""

    issues: list[int]
    merged_branches: list[str]
    claim_branches: list[str]


def plan_clean_up(client: GitHubClient, repo: str, now: datetime) -> Plan:
    """What bot merges and ended claims left behind; reads only."""
    base = default_branch(client, repo)
    branches = _unused_branches(client, repo)
    issues, merged = _left_by_bot_merges(client, repo, base, branches, now - MERGE_WINDOW)
    claims = _ended_claims(client, repo, base, branches, issues)
    return Plan(sorted(issues), sorted(merged), claims)


def _unused_branches(client: GitHubClient, repo: str) -> dict[str, str]:
    """The head commit of each branch that no open pull request comes from or goes to.

    A delete through the API closes a pull request that uses the branch, although GitHub's
    documentation says it moves to another base (https://github.com/cli/cli/issues/1168).
    """
    branches = paginate(client, f"/repos/{repo}/branches")
    open_pulls = paginate(client, f"/repos/{repo}/pulls", {"state": "open"})
    used = {pull[side]["ref"] for pull in open_pulls for side in ("head", "base")}
    return {
        branch["name"]: branch["commit"]["sha"] for branch in branches if branch["name"] not in used
    }


def _left_by_bot_merges(
    client: GitHubClient, repo: str, base: str, branches: dict[str, str], since: datetime
) -> tuple[set[int], set[str]]:
    """The open issues to close and the head branches to delete."""
    # An issue that this listing loses between two of its pages is closed by the next run.
    listed = paginate(client, f"/repos/{repo}/issues", {"state": "open"})
    open_issues = {issue["number"] for issue in listed if "pull_request" not in issue}
    issues: set[int] = set()
    merged_branches: set[str] = set()
    for pull in _merges_since(client, repo, base, since):
        head, closes = pull["head"], native_closing_references(pull["body"] or "", repo)
        issues_left = {issue for issue in open_issues if f"{repo.lower()}#{issue}" in closes}
        branch_left = {head["ref"]} if branches.get(head["ref"]) == head["sha"] else set()
        # One request, and only for a merge that left something: the listing names no merger.
        if (issues_left or branch_left) and _merger(client, repo, pull) == WORKFLOW_BOT_LOGIN:
            issues |= {issue for issue in issues_left if not _reopened(client, repo, issue, pull)}
            merged_branches |= branch_left
    return issues, merged_branches


def _ended_claims(
    client: GitHubClient, repo: str, base: str, branches: dict[str, str], closing: set[int]
) -> list[str]:
    """The empty claim branches of issues that are closed, or that this run is ``closing``."""
    return [
        branch
        for branch, sha in branches.items()
        if (issue := agent_branch_issue(branch)) is not None
        # Each issue is asked itself: a listing of the open ones loses one between two
        # of its pages when another closes in between, and that one's claim would go.
        and (
            issue in closing
            or get_json(client, f"/repos/{repo}/issues/{issue}")["state"] == "closed"
        )
        and not has_own_commits(client, repo, base, sha)
    ]


def _merges_since(client: GitHubClient, repo: str, base: str, since: datetime) -> Iterator[dict]:
    newest_first: dict[str, object] = {"state": "closed", "sort": "updated", "direction": "desc"}
    for pull in iter_items(client, f"/repos/{repo}/pulls", newest_first):
        # A merge updates its pull request, so every later one was merged before `since`.
        if parse_timestamp(pull["updated_at"]) < since:
            return
        merged_at = pull["merged_at"]
        if merged_at and parse_timestamp(merged_at) >= since and pull["base"]["ref"] == base:
            yield pull


def _merger(client: GitHubClient, repo: str, pull: dict) -> str | None:
    merged_by = get_json(client, f"/repos/{repo}/pulls/{pull['number']}")["merged_by"]
    return merged_by and merged_by["login"]


def _reopened(client: GitHubClient, repo: str, issue: int, pull: dict) -> bool:
    """Whether the ``issue`` was reopened since the merge."""
    merged_at = parse_timestamp(pull["merged_at"])
    return any(
        event["event"] == "reopened" and parse_timestamp(event["created_at"]) >= merged_at
        for event in paginate(client, f"/repos/{repo}/issues/{issue}/events")
    )


def carry_out(client: GitHubClient, repo: str, plan: Plan) -> None:
    completed: dict[str, object] = {"state": "closed", "state_reason": "completed"}
    for issue in plan.issues:
        client.patch(f"/repos/{repo}/issues/{issue}", completed)
    for branch in sorted({*plan.merged_branches, *plan.claim_branches}):
        client.delete(f"/repos/{repo}/git/refs/heads/{quote(branch)}")


def main(argv: list[str] | None = None, client=None, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--repo", required=True, type=pr_cli.repo_argument, help="OWNER/REPO")
    parser.add_argument("--dry-run", action="store_true", help="print the plan and write nothing")
    args = parser.parse_args(argv)
    try:
        github = client_from_env(client)
        plan = plan_clean_up(github, args.repo, now or datetime.now(timezone.utc))
        pr_cli.print_json({"dry_run": args.dry_run, **asdict(plan)})
        if not args.dry_run:
            carry_out(github, args.repo, plan)
    except FetchError as error:
        print(f"factory_clean_up.py: {error}", file=sys.stderr)
        return pr_cli.EXIT_ACTION_FAILED
    return pr_cli.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
