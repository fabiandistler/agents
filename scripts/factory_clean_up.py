#!/usr/bin/env python3
"""Delete the claim branches of closed issues that have no commits of their own (#1607).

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

import pr_cli
from factory_github import default_branch
from factory_handoff import agent_branch_issue
from implementer_intake import has_own_commits
from pr_github_client import FetchError, GitHubClient, client_from_env, get_json, paginate

HELP_EPILOG = """\
stdout: the plan as JSON: "dry_run" and "claim_branches", the branches to delete.
exit: 0 done | 1 no token, or a GitHub request failed (cause on stderr) | 2 usage error
env: GITHUB_TOKEN (contents: write, issues: read).

examples:
  factory_clean_up.py --repo owner/repo --dry-run
  factory_clean_up.py --repo owner/repo
"""


def ended_claims(client: GitHubClient, repo: str) -> list[str]:
    """The claim branches to delete; reads only."""
    base = default_branch(client, repo)
    return [
        branch["name"]
        for branch in paginate(client, f"/repos/{repo}/branches")
        if (issue := agent_branch_issue(branch["name"])) is not None
        # Each issue is asked itself: a listing of the open ones loses one between two
        # of its pages when another closes in between, and that one's claim would go.
        and get_json(client, f"/repos/{repo}/issues/{issue}")["state"] == "closed"
        and not has_own_commits(client, repo, base, branch["commit"]["sha"])
    ]


def main(argv: list[str] | None = None, client=None) -> int:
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
        claim_branches = ended_claims(github, args.repo)
        pr_cli.print_json({"dry_run": args.dry_run, "claim_branches": claim_branches})
        if not args.dry_run:
            for branch in claim_branches:
                github.delete(f"/repos/{args.repo}/git/refs/heads/{branch}")
    except FetchError as error:
        print(f"factory_clean_up.py: {error}", file=sys.stderr)
        return pr_cli.EXIT_ACTION_FAILED
    return pr_cli.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
