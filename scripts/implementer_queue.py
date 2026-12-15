#!/usr/bin/env python3
"""Start the next issue waiting for the implementer, once no implementer run is working.

`ready-for-agent` is the queue: implementer_claim.py leaves the label on an
issue it stops as `at-capacity` or `blocked` when the caller's implementer
names this queue (`queue_workflow`), so the issue waits. This script
runs, model-free, after an implementer run ends, when an issue closes (a
blocker may be done) and on a schedule. It dispatches the implementer workflow
for one waiting issue, so no person has to add the label again.

It dispatches nothing while an implementer run is working (the claim's capacity
gate reads the same runs), so a run that stops `at-capacity` and ends cannot
start another one: no loop of model starts while one run works. The capacity
gate stays the only arbiter of who works; this script only picks the next
dispatch.

A waiting issue is an open issue with `ready-for-agent`. Lowest number first,
it is skipped when:

- its latest implementer run, found by its run name (`factory_handoff`),
  has not completed, or ended other than success or skipped: a running issue is
  handled, and a failed or cancelled one waits for a person (and the Fix task),
  so a failing issue is not dispatched again and again. One exception
  (ADR-0035): a run that failed on the usage limit, as its `RUN FAILED`
  check annotation says, is dispatched again once USAGE_LIMIT_WINDOW has passed
  since it ended (`usage-limit` until then), unless an earlier run of the
  issue on the page failed too (skipped, successful, cancelled and timed-out
  runs in between do not count): this run was the retry, and the issue waits
  for a person. A failed run whose job GitHub never started, as its check
  annotation says (a billing block), is no attempt at all: it is passed over,
  and the runs before it decide (ADR-0035 amendment);
- by the claim's own checks, in the claim's order and under its names: a pull
  request holds it (`pr-exists`), it has no contract (`no-contract`), a blocker
  is not done (`blocked`), or its branch exists with commits of its own, ahead
  of the default branch (`needs-human`): a run worked on it and ended without a
  pull request. A branch with none counts as absent, as implementer_claim.py
  reclaims it (`reclaimed`).

The dispatch goes to the implementer's workflow file on the default branch,
with `inputs.issue`. GITHUB_TOKEN may do that: a workflow_dispatch "always
creates a workflow run" (GitHub docs, "Triggering a workflow", read
2026-11-13). The run's actor is the workflow bot
(`factory_handoff.WORKFLOW_BOT_LOGIN`), which the implementer's
claude-code-action step admits only because it lists it in `allowed_bots`. A
run started this way starts no `workflow_run` workflow, so the implementer's
model-free follow-up job dispatches this queue and, unless the run succeeded,
the Fix task by `workflow_dispatch` (#863; docs/agents/implementer-queue.md).

Standard library only. Prints one JSON object; errors name the API call and
status, never issue text.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from dataclasses import asdict, dataclass, field

import agent_run_capacity
from agent_run_report import API_FAILURE_REASONS, FAILED_PREFIX
from factory_failure_policy import failure_reason, first_failure, normalize_reason
from factory_handoff import READY_FOR_AGENT, implementer_run_issue
from implementer_blockers import find_blockers
from implementer_capacity import MAX_WORKING_RUNS
from implementer_claim import (
    BLOCKED,
    HTTP_NOT_FOUND,
    NEEDS_HUMAN,
    NO_CONTRACT,
    PR_EXISTS,
    commits_ahead,
    default_branch,
    pull_request_holding_issue,
    read_ref_sha,
)
from implementer_contract import contract_text, read_ticket
from implementer_setup import (
    BRANCH_PREFIX,
    IMPLEMENT_JOB,
    IMPLEMENTER_WORKFLOW,
    ImplementerSetup,
    branch_prefix,
    workflow_file,
)
from pr_cli import repo_argument
from pr_github_client import (
    PER_PAGE,
    FetchError,
    GitHubClient,
    MissingTokenError,
    get_json,
    paginate,
)

DISPATCHED = "dispatched"
BUSY = "busy"
EMPTY = "empty"
FAILED = "failed"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2  # argparse's own exit code

# The conclusions of a latest run after which an issue may be dispatched: the run
# ended normally (a stop at capacity or a blocked ticket), or its job was skipped
# (another label's event).
DISPATCHABLE_CONCLUSIONS = frozenset({"success", "skipped"})

HTTP_FORBIDDEN = 403
# A failed run whose reason reads back with these statuses stays `run-failed`.
UNREADABLE_REASON_STATUSES = frozenset({HTTP_FORBIDDEN, HTTP_NOT_FOUND})
# The implementer's annotation for HTTP 429 names no reset, so the queue waits
# the 5-hour window from the run's end, as ADR-0029 does for an unread reset.
USAGE_LIMIT_WINDOW = datetime.timedelta(hours=5)
USAGE_LIMIT_REASON = normalize_reason(f"{FAILED_PREFIX}: {API_FAILURE_REASONS[429]} (HTTP 429)")
# GitHub's annotation on a job it never started, as for a billing block or a spending
# limit (#1459). A job that failed on a configuration error also has no steps and no
# runner, but not this line, so it stays `run-failed`.
NOT_STARTED_REASON = "The job was not started because"

# Why an issue was passed over; fixed codes, never issue text. The per-issue
# gates reuse the claim's outcome names (PR_EXISTS, NO_CONTRACT, BLOCKED, NEEDS_HUMAN).
RUN_ACTIVE = "run-active"
RUN_FAILED = "run-failed"
USAGE_LIMIT = "usage-limit"

HELP_EPILOG = """\
stdout: JSON with outcome, issue, dry_run, skipped ({"issue", "reason"} per passed-over issue;
        "reason" if failed).
outcomes (exit 0 unless failed):
  dispatched  the implementer was dispatched for "issue" (with --dry-run: would be)
  busy        an implementer run is working; nothing dispatched, nothing else read
  empty       no issue waits, or every waiting one was skipped
  failed      an API error (exit 1); nothing more dispatched
usage error: exit 2, no JSON.
skip reasons: run-active, run-failed, usage-limit, then the claim's pr-exists, no-contract,
  blocked, needs-human, checked in that order.
  usage-limit: the latest run failed on the usage limit; retried once, 5 hours after it ended.
  A failed run whose job GitHub never started (a billing block) counts as no run.
  needs-human: the issue's branch has commits ahead of the default branch; an empty one is
  ignored.
order: lowest issue number first.
env: GH_TOKEN (needs Actions write to dispatch; read access to issues, pulls, contents, Actions,
     checks; without checks a failed run reads as run-failed).

examples:
  implementer_queue.py --repo owner/repo --dry-run
  implementer_queue.py --repo owner/repo --workflow-file implementer.yml --job-name implement \\
      --branch-prefix agent/issue-
  implementer_queue.py --help
"""


@dataclass(frozen=True)
class Skip:
    issue: int
    reason: str


@dataclass(frozen=True)
class QueueOutcome:
    outcome: str
    issue: int | None = None
    dry_run: bool = False
    skipped: list[Skip] = field(default_factory=list)


def waiting_issues(client: GitHubClient, repo: str) -> list[int]:
    """Open issues (not pull requests) labelled `ready-for-agent`, lowest number first."""
    path = f"/repos/{repo}/issues"
    numbers: list[int] = []
    for issue in paginate(client, path, params={"state": "open", "labels": READY_FOR_AGENT}):
        number = issue.get("number")
        if not isinstance(number, int) or isinstance(number, bool):
            raise FetchError(f"GitHub API returned a malformed issue for {path}")
        if "pull_request" not in issue:
            numbers.append(number)
    return sorted(numbers)


def latest_runs(client: GitHubClient, repo: str, workflow: str) -> dict[int, list[dict]]:
    """The runs of ``workflow`` per issue, from their run name; one page, newest first.

    An issue whose last run is older than the page reads as having none, which
    is right: such a run ended long ago.
    """
    path = f"/repos/{repo}/actions/workflows/{workflow}/runs"
    listing = get_json(client, path, params={"per_page": PER_PAGE})
    runs = listing.get("workflow_runs") if isinstance(listing, dict) else None
    if not isinstance(runs, list):
        raise FetchError(f"GitHub API returned an unexpected payload for {path}")
    newest: dict[int, list[dict]] = {}
    for run in runs:
        if not isinstance(run, dict):
            raise FetchError(f"GitHub API returned a malformed run for {path}")
        issue = implementer_run_issue(run.get("display_title"))
        if issue is not None:
            newest.setdefault(issue, []).append(run)
    return newest


def _failure_reason(client: GitHubClient, repo: str, run: dict) -> str | None:
    """The failed run's reason, the first line of its first failed job's annotation.

    Read as the Fix task reads it (factory_failure.py). None when it cannot be
    read, so one odd run does not stop the queue for the others: a 403 (a token
    without `checks: read`), a 404 (a missing attempt or check run) or a payload
    without a job list.
    """
    run_id, attempt = run.get("id"), run.get("run_attempt") or 1
    if not isinstance(run_id, int) or isinstance(run_id, bool):
        return None
    path = f"/repos/{repo}/actions/runs/{run_id}/attempts/{attempt}/jobs"
    try:
        listing = get_json(client, path, params={"per_page": PER_PAGE})
    except FetchError as error:
        if error.status in UNREADABLE_REASON_STATUSES:
            return None
        raise
    jobs = listing.get("jobs") if isinstance(listing, dict) else None
    if not isinstance(jobs, list):
        return None
    job_id = first_failure([job for job in jobs if isinstance(job, dict)])["job_id"]
    if job_id is None:
        return None
    try:
        annotations = paginate(client, f"/repos/{repo}/check-runs/{job_id}/annotations")
    except FetchError as error:
        if error.status in UNREADABLE_REASON_STATUSES:
            return None
        raise
    return failure_reason(annotations)


def _never_started(reason: str | None) -> bool:
    """True when GitHub did not start the failed job (a billing block, #1459)."""
    return reason is not None and reason.startswith(NOT_STARTED_REASON)


def _started_failure(client: GitHubClient, repo: str, run: dict) -> bool:
    """True when ``run`` failed after its job started: a spent attempt."""
    if run.get("conclusion") != "failure":
        return False
    return not _never_started(_failure_reason(client, repo, run))


def _ended_at(run: dict) -> datetime.datetime | None:
    stamp = run.get("updated_at")
    if not isinstance(stamp, str):
        return None
    try:
        return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None


def _run_skip_reason(
    client: GitHubClient, repo: str, runs: list[dict], now: datetime.datetime
) -> str | None:
    """Why the issue's runs (newest first) keep it waiting; None if they do not.

    A failed run whose job never started is no attempt: the runs before it decide.
    """
    for index, run in enumerate(runs):
        if run.get("status") != "completed":
            return RUN_ACTIVE
        conclusion = run.get("conclusion")
        if conclusion in DISPATCHABLE_CONCLUSIONS:
            return None
        if conclusion != "failure":
            return RUN_FAILED
        reason = _failure_reason(client, repo, run)
        if _never_started(reason):
            continue
        ended = _ended_at(run)
        if ended is None or reason is None or normalize_reason(reason) != USAGE_LIMIT_REASON:
            return RUN_FAILED
        # A failed run before this one means this one was the retry: it is spent.
        # Skipped runs (another label's event), successes (a stop at capacity),
        # cancelled or timed-out runs and runs that never started may sit between
        # the two; only a failure after its job started counts.
        if any(_started_failure(client, repo, earlier) for earlier in runs[index + 1 :]):
            return RUN_FAILED
        return USAGE_LIMIT if now - ended < USAGE_LIMIT_WINDOW else None
    return None


def _branch_has_own_commits(client: GitHubClient, repo: str, branch: str) -> bool:
    """True when ``branch`` exists and is ahead of the default branch.

    A branch with no commits of its own counts as absent: the claim reclaims it.
    """
    try:
        branch_sha = read_ref_sha(client, repo, branch)
    except FetchError as error:
        if error.status == HTTP_NOT_FOUND:
            return False
        raise
    return commits_ahead(client, repo, default_branch(client, repo), branch_sha) > 0


def _skip_reason(
    client: GitHubClient, repo: str, issue: int, setup: ImplementerSetup
) -> str | None:
    """Why ``issue`` must not be dispatched, besides its runs; None if it may be.

    The claim's gates in the claim's order (implementer_claim.claim_branch); the
    capacity gate is start_next's own check.
    """
    branch = setup.branch(issue)
    if pull_request_holding_issue(client, repo, issue, branch) is not None:
        return PR_EXISTS
    ticket = read_ticket(client, repo, issue)
    if contract_text(ticket, issue) is None:
        return NO_CONTRACT
    if find_blockers(client, repo, issue, ticket).block:
        return BLOCKED
    if _branch_has_own_commits(client, repo, branch):
        return NEEDS_HUMAN
    return None


def start_next(
    client: GitHubClient,
    repo: str,
    setup: ImplementerSetup,
    *,
    dry_run: bool,
    now: datetime.datetime | None = None,
) -> QueueOutcome:
    """Dispatch the implementer for the first dispatchable waiting issue, unless a run works."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    working = agent_run_capacity.working_runs(client, repo, setup.workflow_file, (setup.job_name,))
    if len(working) >= MAX_WORKING_RUNS:
        return QueueOutcome(BUSY, dry_run=dry_run)
    runs = latest_runs(client, repo, setup.workflow_file)
    skipped: list[Skip] = []
    for issue in waiting_issues(client, repo):
        reason = _run_skip_reason(client, repo, runs.get(issue, []), now) or _skip_reason(
            client, repo, issue, setup
        )
        if reason is not None:
            skipped.append(Skip(issue, reason))
            continue
        if not dry_run:
            client.post(
                f"/repos/{repo}/actions/workflows/{setup.workflow_file}/dispatches",
                {"ref": default_branch(client, repo), "inputs": {"issue": str(issue)}},
            )
        return QueueOutcome(DISPATCHED, issue, dry_run, skipped)
    return QueueOutcome(EMPTY, dry_run=dry_run, skipped=skipped)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Dispatch the implementer for the next waiting issue, once no run is working.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--repo", required=True, type=repo_argument, help="OWNER/REPO")
    parser.add_argument(
        "--workflow-file",
        default=IMPLEMENTER_WORKFLOW,
        help="the implementer's caller workflow file, which is dispatched (default: %(default)s)",
    )
    parser.add_argument(
        "--job-name",
        default=IMPLEMENT_JOB,
        help="the implementer job; also matches '<caller job> / <name>' (default: %(default)s)",
    )
    parser.add_argument(
        "--branch-prefix",
        default=BRANCH_PREFIX,
        help="branch name before the issue number; ends in / or - (default: %(default)s)",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the pick and dispatch nothing"
    )
    args = parser.parse_args(argv)

    try:
        # An explicit file name: GITHUB_WORKFLOW_REF here names this script's own workflow.
        setup = ImplementerSetup(
            workflow_file(args.workflow_file), args.job_name, branch_prefix(args.branch_prefix)
        )
        token = os.environ.get("GH_TOKEN")
        if not token:
            raise MissingTokenError("GH_TOKEN is not set")
        picked = start_next(GitHubClient(token), args.repo, setup, dry_run=args.dry_run)
    except FetchError as error:
        print(json.dumps({"outcome": FAILED, "reason": str(error)}))
        print(f"implementer_queue.py: {error}", file=sys.stderr)
        return EXIT_FAILED
    print(json.dumps(asdict(picked)))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
