"""The implementer's intake: the per-issue checks the claim and the queue share.

``assess`` reads, in the claim's order, whether a pull request holds the
issue, whether it has a contract written by a person with write access, and
whether its blockers are done. It writes nothing: implementer_claim.py acts on
the answer (comments, labels, its outcome), implementer_queue.py reports it as
a skip reason.

The branch rule, ``has_own_commits``, is not part of ``assess``: the claim
checks capacity before the branch, and creates the branch before it inspects
one. Capacity stays with each caller (agent_run_capacity.py).

Standard library only. Errors name the API call and status, never issue or
pull request text.
"""

from __future__ import annotations

from dataclasses import dataclass

from check_pr_issue_links import closing_references
from implementer_blockers import Blockers, find_blockers
from implementer_contract import contract_text, read_ticket
from implementer_setup import ImplementerSetup
from pr_github_client import HTTP_NOT_FOUND, FetchError, GitHubClient, get_json, paginate

# Why an issue may not start; the claim's outcomes and the queue's skip reasons.
PR_EXISTS = "pr-exists"
NO_CONTRACT = "no-contract"
BLOCKED = "blocked"
NEEDS_HUMAN = "needs-human"


@dataclass(frozen=True)
class Intake:
    """What the intake checks found; ``stop`` is None when the issue may start.

    ``pull_request`` is set on ``pr-exists``, ``contract`` once one exists, and
    ``blockers`` once they were read (every stop but ``pr-exists`` and
    ``no-contract``).
    """

    stop: str | None
    pull_request: int | None = None
    contract: str | None = None
    blockers: Blockers | None = None


def assess(client: GitHubClient, repo: str, issue: int, setup: ImplementerSetup) -> Intake:
    """The intake checks for ``issue``, stopping at the first that fails; writes nothing."""
    holding_pull_request = pull_request_holding_issue(client, repo, issue, setup.branch(issue))
    if holding_pull_request is not None:
        return Intake(PR_EXISTS, pull_request=holding_pull_request)
    ticket = read_ticket(client, repo, issue)
    contract = contract_text(ticket, issue)
    if contract is None:
        return Intake(NO_CONTRACT)
    blockers = find_blockers(client, repo, issue, ticket)
    return Intake(BLOCKED if blockers.block else None, contract=contract, blockers=blockers)


def has_own_commits(client: GitHubClient, repo: str, base: str, branch_sha: str) -> bool:
    """The branch rule: a branch with commits of its own beyond ``base`` goes to a person.

    A branch with none counts as absent: the claim reclaims it.
    """
    return commits_ahead(client, repo, base, branch_sha) > 0


def branch_needs_person(client: GitHubClient, repo: str, branch: str) -> bool:
    """The branch rule for a branch that may not exist, against the default branch."""
    try:
        branch_sha = read_ref_sha(client, repo, branch)
    except FetchError as error:
        if error.status == HTTP_NOT_FOUND:
            return False
        raise
    return has_own_commits(client, repo, default_branch(client, repo), branch_sha)


def read_ref_sha(client: GitHubClient, repo: str, branch: str) -> str:
    path = f"/repos/{repo}/git/ref/heads/{branch}"
    ref = get_json(client, path)
    try:
        sha = ref["object"]["sha"]
    except (KeyError, TypeError) as error:
        raise FetchError(f"GitHub API returned a malformed ref for {path}") from error
    if not isinstance(sha, str) or not sha:
        raise FetchError(f"GitHub API returned a malformed ref for {path}")
    return sha


def default_branch(client: GitHubClient, repo: str) -> str:
    """The repository's default branch: a claimed branch starts from its head."""
    path = f"/repos/{repo}"
    repository = get_json(client, path)
    branch = repository.get("default_branch") if isinstance(repository, dict) else None
    if not isinstance(branch, str) or not branch:
        raise FetchError(f"GitHub API returned a malformed repository for {path}")
    return branch


def pull_request_holding_issue(
    client: GitHubClient, repo: str, issue: int, branch: str
) -> int | None:
    """The first open or merged PR that closes the issue, or an open PR on its branch."""
    path = f"/repos/{repo}/pulls"
    issue_reference = f"{repo.lower()}#{issue}"
    head_label = f"{repo.split('/')[0]}:{branch}"
    for pull in paginate(client, path, params={"state": "all"}):
        try:
            is_open = pull["state"] == "open"
            is_merged = pull["merged_at"] is not None
            uses_branch = pull["head"]["label"] == head_label
            number = pull["number"]
        except (KeyError, TypeError) as error:
            raise FetchError(f"GitHub API returned a malformed pull request for {path}") from error
        # GitHub sends a null body for a pull request without a description.
        closes_issue = issue_reference in closing_references(pull.get("body") or "", repo)
        if (is_open or is_merged) and closes_issue:
            return number
        if is_open and uses_branch:
            return number
    return None


def commits_ahead(client: GitHubClient, repo: str, base: str, head: str) -> int:
    """How many commits ``head`` has that ``base`` lacks; either may be a SHA or a branch."""
    path = f"/repos/{repo}/compare/{base}...{head}"
    comparison = get_json(client, path)
    ahead_by = comparison.get("ahead_by") if isinstance(comparison, dict) else None
    if not isinstance(ahead_by, int) or isinstance(ahead_by, bool) or ahead_by < 0:
        raise FetchError(f"GitHub API returned a malformed comparison for {path}")
    return ahead_by
