#!/usr/bin/env python3
"""Decide, before the model step, the claim stops that need no write; writes nothing to GitHub.

factory-implementer.yml runs this model-free with the job token, so a ticket
that cannot start costs no model start (#1475). It reads the claim's gates
through implementer_intake.assess and the capacity count, and stops only where
the claim's stop keeps the labels: `pr-exists`, `held-by-session`, and
`blocked` or `at-capacity` with a queue. Every other outcome goes on to
implementer_claim.py, the model's first write and the atomic guard
(docs/agents/implementer-queue.md).

Standard library only. Errors name the API call and status, never issue text.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from agent_run_capacity import MAX_WORKING_RUNS, runs_working_ahead
from agent_run_report import FAILED_PREFIX
from implementer_claim import AT_CAPACITY, ClaimOutcome, required_token, workflow_run_id
from implementer_intake import BLOCKED, HELD_BY_SESSION, PR_EXISTS, assess, existing_branch_stop
from implementer_setup import (
    BRANCH_PREFIX,
    DEFAULT_SETUP,
    IMPLEMENT_JOB,
    ImplementerSetup,
    branch_prefix,
    optional_workflow_file,
    workflow_file,
)
from implementer_waiting import require_active_queue
from pr_cli import positive_int_argument, repo_argument
from pr_github_client import FetchError, GitHubClient

TOKEN_VARIABLE = "GITHUB_TOKEN"  # noqa: S105 -- a variable name, not a value.

EXIT_OK = 0
EXIT_FAILED = 1

HELP_EPILOG = """\
stdout: stop=<outcome> for $GITHUB_OUTPUT: pr-exists, held-by-session, or blocked or at-capacity
  with a queue; empty when the model step's claim decides, no-contract included.
--summary: the 3-line run summary on a stop; "RUN FAILED: claim pre-check (<reason>)" and
  exit 1 on failure. --workflow-file, --job-name, --branch-prefix: as in implementer_claim.py.
env: GITHUB_TOKEN (reads issues, pull requests and Actions), GITHUB_RUN_ID, GITHUB_WORKFLOW_REF.
"""


def precheck(
    client: GitHubClient,
    repo: str,
    issue: int,
    run_id: int,
    setup: ImplementerSetup = DEFAULT_SETUP,
    *,
    queue_workflow: str | None,
) -> ClaimOutcome | None:
    """The claim's stop for ``issue`` if it needs no write, else None; reads only."""
    branch = setup.branch(issue)
    intake = assess(client, repo, issue, setup)
    if intake.stop == PR_EXISTS:
        return ClaimOutcome(PR_EXISTS, branch, intake.pull_request)
    if intake.stop == BLOCKED and queue_workflow is not None:
        blockers = intake.blockers
        if blockers is None:
            # Fail closed, as the claim does.
            raise FetchError("intake returned blocked without blockers")
        require_active_queue(client, repo, queue_workflow)
        return ClaimOutcome(
            BLOCKED,
            branch,
            blockers=blockers.numbers,
            unresolved_blockers=blockers.unresolved + blockers.hidden,
        )
    if intake.stop is not None:
        # no-contract, blocked without a queue, or a stop this script does not know.
        return None
    working_ahead = runs_working_ahead(client, repo, run_id, setup.workflow_file, (setup.job_name,))
    if working_ahead >= MAX_WORKING_RUNS:
        if queue_workflow is None:
            return None
        require_active_queue(client, repo, queue_workflow)
        return ClaimOutcome(AT_CAPACITY, branch)
    # The claim's branch rule; needs-human writes, so only a session's hold stops here.
    now = datetime.now(timezone.utc)
    if existing_branch_stop(client, repo, issue, branch, now) == HELD_BY_SESSION:
        return ClaimOutcome(HELD_BY_SESSION, branch)
    return None


def run_summary(issue: int, stop: ClaimOutcome) -> str:
    """The prompt's 3-line German summary (issue, outcome, PR), as the model writes it."""
    outcome = stop.outcome
    if stop.blockers or stop.unresolved_blockers:
        named = [f"#{number}" for number in stop.blockers]
        if stop.unresolved_blockers:
            named.append(f"{stop.unresolved_blockers} ohne lesbare Nummer")
        outcome += f" (Blocker: {', '.join(named)})"
    pull = f"#{stop.pull_request}" if stop.pull_request is not None else "keiner"
    return (
        f"Issue #{issue}: nicht gestartet, vor dem Modellschritt entschieden.\n"
        f"Ergebnis: {outcome}\n"
        f"PR: {pull}\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Decide the implementer claim's write-free stops before the model step.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--repo", required=True, type=repo_argument, help="OWNER/REPO")
    parser.add_argument("--issue", required=True, type=positive_int_argument, help="issue number")
    parser.add_argument("--summary", required=True, type=Path, help="run summary file")
    parser.add_argument("--workflow-file")
    parser.add_argument("--job-name", default=IMPLEMENT_JOB)
    parser.add_argument("--branch-prefix", default=BRANCH_PREFIX)
    parser.add_argument(
        "--queue-workflow", required=True, help="the caller's queue workflow file; '' for none"
    )
    args = parser.parse_args(argv)

    try:
        setup = ImplementerSetup(
            workflow_file(args.workflow_file), args.job_name, branch_prefix(args.branch_prefix)
        )
        queue = optional_workflow_file("--queue-workflow", args.queue_workflow)
        client = GitHubClient(required_token(TOKEN_VARIABLE))
        stop = precheck(
            client, args.repo, args.issue, workflow_run_id(), setup, queue_workflow=queue
        )
    except FetchError as error:
        reason = str(error)
        args.summary.write_text(f"{FAILED_PREFIX}: claim pre-check ({reason})\n", encoding="utf-8")
        print(f"implementer_precheck.py: {reason}", file=sys.stderr)
        return EXIT_FAILED
    if stop is not None:
        args.summary.write_text(run_summary(args.issue, stop), encoding="utf-8")
    print(f"stop={stop.outcome if stop is not None else ''}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
