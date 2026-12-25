#!/usr/bin/env python3
"""The model-free gate of the Rework task (factory-rework.yml, ADR-0015, ADR-0018).

`locate` names the pr-review run whose artifacts the gate reads: the
triggering run of a `workflow_run` event, or for a manual run the latest
successful review run of the pull request's live head that uploaded a review.
It stops when that run uploaded no `pr-context`, so the gate downloads nothing.
`decide` reads that run, its `pr-review` and `pr-context` artifacts, the live
pull request, its linked issue and its comments, and applies
``rework_policy.decide``. On `proceed` it
also checks that no other rework run is working, then writes the findings file
the model job receives and posts the round marker; if another run is working,
it stops and queues the review (ADR-0031). On `handoff` it swaps the issue, if
any (ADR-0026), to `ready-for-human`, then comments on the pull request. A stop
on the issue sets `needs-review`. Any other stop writes nothing, and neither
does a run without `--write`. `next` sets `needs-review` on its run's own pull
request if the round pushed nothing, then starts the oldest queued review once
no other rework run is working.
`receive` runs in the model job: it checks the gate job's outputs again
before the job checks out the branch they name.

locate, decide and next run with the workflow's GITHUB_TOKEN. Standard library only. Prints one JSON
object; errors name the API call and status, never pull request or issue text.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import rework_policy
from agent_run_capacity import runs_working_ahead, working_runs
from factory_github import dispatch_workflow, uploaded_artifact
from factory_handoff import REVIEW_WORKFLOW, REWORK_WORKFLOW, agent_branch, is_agent_branch
from implementer_claim import swap_to_human
from pr_cli import POSITIVE_INT_PATTERN, positive_int_argument, repo_argument
from pr_github import comment_entry
from pr_github_client import (
    FetchError,
    GitHubClient,
    MissingTokenError,
    ReadClient,
    get_json,
    paginate,
)
from pr_labels import NEEDS_REVIEW

# The capacity check lists the runs of the caller, REWORK_WORKFLOW; the jobs live
# in the called factory-rework.yml and match by their composed names, `rework / gate`.
GATE_JOB = "gate"
REWORK_JOB = "rework"
NEXT_JOB = "next"  # runs after every gate; the capacity check does not count it
MAX_WORKING_REWORK_RUNS = 1
REVIEW_ARTIFACT = "pr-review"
CONTEXT_ARTIFACT = "pr-context"
READ = "read"

NO_REVIEW = rework_policy.Decision(rework_policy.STOP, "the review job did not run")

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

HELP_EPILOG = """\
stdout: locate {"run_id", "action", "reason"};
  decide {"action", "reason", "pull_request", "issue", "branch", "round"};
  next {"action", "pull_request", "needs_review"}; receive {"pr", "round", "branch", "about"}.
locate actions: read, stop (the run uploaded no pr-context).
decide actions: proceed (with --write: findings file written, marker posted),
  handoff (with --write: ready-for-human on any issue, then the comment), stop (with
  --write: a queue comment only if another rework run works, needs-review on an issue stop).
next actions: start (with --write: queue comment edited, caller dispatched), busy, empty.
Without --write decide and next plan only and write nothing, not even the findings file.
A missing --review file is a stop: pr-review uploads none when it skips the review.
--outputs FILE appends the same fields as key=value lines (numbers, words, branch names).
exit codes: 0 decided; 1 GitHub API or artifact error, or receive refused an
  output (named on stderr); 2 usage error.
env: GITHUB_TOKEN (not receive); GITHUB_RUN_ID (decide and next: the capacity check).

examples:
  rework_gate.py locate --repo owner/repo --pr 42
  rework_gate.py decide --repo owner/repo --run-id 123 --review review.json \\
      --context context.json --findings "$RUNNER_TEMP/rework/findings.json" --write
  rework_gate.py next --repo owner/repo --ref main --write
  rework_gate.py receive --pr 42 --issue 7 --round 1 --branch agent/issue-7
"""


def _uploaded(client: ReadClient, repo: str, run_id: int, name: str) -> bool:
    """Whether the run still holds the artifact `name`; a do-not-merge run uploads no review."""
    return uploaded_artifact(client, repo, run_id, name)


def locate_run(client: ReadClient, repo: str, pr: int) -> int:
    """The latest successful review run of the pull request's live head that uploaded a review.

    A newer failed or cancelled run, or a run started by do-not-merge (which
    skips the review), would only make the gate stop, so neither shadows the
    review. A run started by `review:rerun` reviews and counts like a push's.
    """
    pull = get_json(client, f"/repos/{repo}/pulls/{pr}")
    head = pull.get("head") if isinstance(pull, dict) else None
    head_sha = head.get("sha") if isinstance(head, dict) else None
    if not isinstance(head_sha, str):
        raise FetchError(f"GitHub API returned a malformed pull request for /repos/{repo}/pulls")
    path = f"/repos/{repo}/actions/workflows/{REVIEW_WORKFLOW}/runs"
    listing = get_json(
        client,
        path,
        params={"head_sha": head_sha, "event": rework_policy.REVIEW_EVENT, "status": "success"},
    )
    runs = listing.get("workflow_runs") if isinstance(listing, dict) else None
    if not isinstance(runs, list):
        raise FetchError(f"GitHub API returned an unexpected payload for {path}")
    ids = [
        run.get("id")
        for run in runs
        if isinstance(run, dict) and run.get("conclusion") == "success"
    ]
    for run_id in sorted((run_id for run_id in ids if isinstance(run_id, int)), reverse=True):
        if _uploaded(client, repo, run_id, REVIEW_ARTIFACT):
            return run_id
    raise FetchError(f"GitHub API lists no successful review run with a review in {path}")


def locate_artifacts(client: ReadClient, repo: str, run_id: int) -> dict:
    """Read the run's artifacts, or stop when it uploaded no context.

    A run of pr-review's release job alone (`human:released`) uploads none.
    """
    if _uploaded(client, repo, run_id, CONTEXT_ARTIFACT):
        return {"run_id": run_id, "action": READ, "reason": None}
    return {
        "run_id": run_id,
        "action": rework_policy.STOP,
        "reason": "review run uploaded no context",
    }


def _read_artifact(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise FetchError(f"artifact {path.name} is missing or not JSON") from error
    if not isinstance(payload, dict):
        raise FetchError(f"artifact {path.name} is not a JSON object")
    return payload


def _live_pull(client: ReadClient, repo: str, number: int) -> dict:
    """The pull request and its comments as they are now."""
    pull = get_json(client, f"/repos/{repo}/pulls/{number}")
    if not isinstance(pull, dict):
        raise FetchError(f"GitHub API returned a malformed pull request for /repos/{repo}/pulls")
    entries = paginate(client, f"/repos/{repo}/issues/{number}/comments")
    return {"pull": pull, "comments": [comment_entry(entry) for entry in entries]}


def _gate_inputs(client: ReadClient, repo: str, run_id: int, review: dict) -> dict:
    """The live facts ``rework_policy.decide`` reads besides the artifacts."""
    run = get_json(client, f"/repos/{repo}/actions/runs/{run_id}")
    number = review.get("number")
    if not isinstance(run, dict) or not isinstance(number, int) or isinstance(number, bool):
        raise FetchError(f"the run or the review of /repos/{repo}/actions/runs is malformed")
    live = _live_pull(client, repo, number)
    issue_number = rework_policy.linked_issue(live["pull"], repo)
    issue = None
    if issue_number is not None:
        issue = get_json(client, f"/repos/{repo}/issues/{issue_number}")
    return {"run": run, "issue": issue, **live}


def decide_rework(
    client: GitHubClient,
    repo: str,
    run_id: int,
    review: dict,
    context: dict,
    *,
    own_run_id: int,
    findings_path: Path,
    write: bool,
) -> rework_policy.Decision:
    """Decide the gate and, with ``write``, make its writes."""
    facts = _gate_inputs(client, repo, run_id, review)
    decision = rework_policy.decide(repo=repo, review=review, context=context, **facts)
    pr = review["number"] if decision.action != rework_policy.STOP else None
    if decision.action == rework_policy.HANDOFF and write:
        # Swap first: the comment's marker turns a rerun into a stop, so it may
        # land only once the issue waits for a person. Without an issue the
        # comment alone hands off; the pull request keeps publish's needs-review.
        if decision.issue is not None:
            swap_to_human(client, f"/repos/{repo}/issues/{decision.issue}")
        client.post(
            f"/repos/{repo}/issues/{pr}/comments",
            {"body": rework_policy.handoff_comment(decision.head_sha or "")},
        )
    if decision.needs_person and write:
        _ask_a_person(client, repo, review["number"])
    if decision.action != rework_policy.PROCEED:
        return decision
    working = runs_working_ahead(client, repo, own_run_id, REWORK_WORKFLOW, (GATE_JOB, REWORK_JOB))
    if working >= MAX_WORKING_REWORK_RUNS:
        head_sha = decision.head_sha or ""
        if write and rework_policy.waiting(facts["comments"], head_sha) is None:
            client.post(
                f"/repos/{repo}/issues/{pr}/comments",
                {"body": rework_policy.queued_comment(head_sha)},
            )
        return rework_policy.Decision(rework_policy.STOP, "another rework run is working")
    if not write:
        return decision
    if decision.branch is None:
        raise ValueError("a proceed decision carries its branch")
    round_number = decision.round or 0
    head_sha = decision.head_sha or ""
    findings_path.parent.mkdir(parents=True, exist_ok=True)
    findings_path.write_text(
        json.dumps(
            {
                "repository": repo,
                "pull_request": pr,
                "issue": decision.issue,
                "branch": decision.branch,
                "round": round_number,
                "max_rounds": rework_policy.MAX_REWORK_ROUNDS,
                "head_sha": head_sha,
                "verdict": review["verdict"],
                "findings": review["findings"],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    # The marker is the counter: it lands before the model job starts.
    client.post(
        f"/repos/{repo}/issues/{pr}/comments",
        {"body": rework_policy.round_comment(round_number, head_sha)},
    )
    return decision


def _queued_review(client: ReadClient, repo: str, pull: dict) -> tuple[int, int, str] | None:
    """(queue comment id, number, head) of a pull request whose live head waits, or None."""
    number, head_sha = pull.get("number"), rework_policy.queue_head(pull, repo)
    if head_sha is None or not isinstance(number, int):
        return None
    path = f"/repos/{repo}/issues/{number}/comments"
    entry = rework_policy.waiting(
        [comment_entry(item) for item in paginate(client, path)], head_sha
    )
    if entry is not None and not isinstance(entry["id"], int):
        raise FetchError(f"GitHub API returned a malformed comment for {path}")
    return None if entry is None else (entry["id"], number, head_sha)


def _ask_a_person(client: GitHubClient, repo: str, pr: int) -> None:
    client.post(f"/repos/{repo}/issues/{pr}/labels", {"labels": [NEEDS_REVIEW]})


def start_next(client: GitHubClient, repo: str, own_run_id: int, ref: str, *, write: bool) -> dict:
    """Dispatch the caller for the oldest queued review once no other rework run works.

    Every run whose gate ran ends in the next job, after its working jobs. One
    that finds another run working leaves the queue to that run's next job, so
    of two runs ending together the later one dispatches. Two next jobs that
    both find no run working may both dispatch the same pull request; the round
    marker stops the second gate, so the duplicate is harmless. The queue
    comment is edited before the dispatch and restored if the dispatch fails.
    """
    if working_runs(client, repo, REWORK_WORKFLOW, (GATE_JOB, REWORK_JOB), skip=own_run_id):
        return {"action": "busy", "pull_request": None}
    queued = [
        found
        for pull in paginate(client, f"/repos/{repo}/pulls", {"state": "open"})
        if (found := _queued_review(client, repo, pull)) is not None
    ]
    if not queued:
        return {"action": "empty", "pull_request": None}
    comment_id, number, head_sha = min(queued)
    if write:
        comment = f"/repos/{repo}/issues/comments/{comment_id}"
        client.patch(comment, {"body": rework_policy.started_comment(head_sha)})
        try:
            dispatch_workflow(client, repo, REWORK_WORKFLOW, ref, {"pr": str(number)})
        except FetchError:
            client.patch(comment, {"body": rework_policy.queued_comment(head_sha)})
            raise
    return {"action": "start", "pull_request": number}


def _report(decision: rework_policy.Decision, pr: int | None) -> dict:
    return {
        "action": decision.action,
        "reason": decision.reason,
        "pull_request": pr if decision.action != rework_policy.STOP else None,
        "issue": decision.issue,
        "branch": decision.branch,
        "round": decision.round,
    }


def received_outputs(pr: str, issue: str, round_number: str, branch: str) -> dict[str, str]:
    """The gate job's outputs as the model job takes them; ValueError for one it refuses.

    The branch must be an agent branch, and only ``agent/issue-<n>`` names an
    issue; ``about`` says which issue, if any, for the prompt.
    """
    if not (POSITIVE_INT_PATTERN.fullmatch(pr) and POSITIVE_INT_PATTERN.fullmatch(round_number)):
        raise ValueError("the gate's outputs must be positive integers")
    if not is_agent_branch(branch):
        raise ValueError("the gate's branch must be an agent branch")
    about = "no linked issue"
    if issue:
        if not (POSITIVE_INT_PATTERN.fullmatch(issue) and branch == agent_branch(int(issue))):
            raise ValueError("the gate's issue must be the one its branch names")
        about = f"issue #{issue}"
    return {"pr": pr, "round": round_number, "branch": branch, "about": about}


def _append_outputs(path: Path | None, fields: dict) -> None:
    if path is None:
        return
    lines = [f"{key}={'' if value is None else value}" for key, value in fields.items()]
    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Gate one rework round of an agent/<name> pull request.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    locate = commands.add_parser("locate", help="name the pr-review run to read")
    which = locate.add_mutually_exclusive_group(required=True)
    which.add_argument(
        "--run-id", type=positive_int_argument, help="the triggering run (workflow_run)"
    )
    which.add_argument("--pr", type=positive_int_argument, help="the pull request (manual run)")
    decide = commands.add_parser("decide", help="decide the gate and make its writes")
    decide.add_argument(
        "--run-id", required=True, type=positive_int_argument, help="the pr-review run"
    )
    decide.add_argument("--review", required=True, type=Path, help="review.json artifact")
    decide.add_argument("--context", required=True, type=Path, help="context.json artifact")
    decide.add_argument("--findings", required=True, type=Path, help="findings file to write")
    decide.add_argument("--write", action="store_true", help="make the writes (default: plan)")
    start = commands.add_parser("next", help="dispatch the oldest queued review")
    start.add_argument(
        "--pr", type=positive_int_argument, help="the pull request this run reworked"
    )
    start.add_argument("--ref", required=True, help="the branch to dispatch the caller on")
    start.add_argument("--write", action="store_true", help="make the writes (default: plan)")
    receive = commands.add_parser("receive", help="check the gate's outputs in the model job")
    receive.add_argument("--pr", required=True, help="the gate's pr output")
    receive.add_argument("--issue", required=True, help="the gate's issue output, maybe empty")
    receive.add_argument("--round", required=True, help="the gate's round output")
    receive.add_argument("--branch", required=True, help="the gate's branch output")
    for command in (locate, decide, start):
        command.add_argument("--repo", required=True, type=repo_argument, help="OWNER/REPO")
    for command in (locate, decide, start, receive):
        command.add_argument("--outputs", type=Path, help="append key=value lines to FILE")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "receive":
        try:
            received = received_outputs(args.pr, args.issue, args.round, args.branch)
        except ValueError as error:
            print(f"::error::{error}", file=sys.stderr)
            return EXIT_FAILED
        _append_outputs(args.outputs, received)
        print(json.dumps(received))
        return EXIT_OK
    try:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            raise MissingTokenError("GITHUB_TOKEN is not set")
        client = GitHubClient(token)
        own_run_id = os.environ.get("GITHUB_RUN_ID", "")
        if args.command == "locate":
            run_id = args.run_id or locate_run(client, args.repo, args.pr)
            fields: dict = locate_artifacts(client, args.repo, run_id)
        elif not own_run_id.isdecimal():
            raise FetchError("GITHUB_RUN_ID is not a positive integer")
        elif args.command == "next":
            unfixed = False
            try:
                # First: the run it starts may post the next round's marker.
                if args.pr:
                    live = _live_pull(client, args.repo, args.pr)
                    unfixed = rework_policy.left_unfixed(**live)
                if unfixed and args.write:
                    _ask_a_person(client, args.repo, args.pr)
            finally:
                fields = start_next(client, args.repo, int(own_run_id), args.ref, write=args.write)
            fields["needs_review"] = unfixed
        else:
            if not args.review.exists():
                # pr-review skips its review job for a draft or a fork and then
                # uploads no review artifact: there is nothing to rework.
                print(json.dumps(_report(NO_REVIEW, None)))
                _append_outputs(args.outputs, _report(NO_REVIEW, None))
                return EXIT_OK
            review = _read_artifact(args.review)
            decision = decide_rework(
                client,
                args.repo,
                args.run_id,
                review,
                _read_artifact(args.context),
                own_run_id=int(own_run_id),
                findings_path=args.findings,
                write=args.write,
            )
            fields = _report(decision, review.get("number"))
    except FetchError as error:
        print(json.dumps({"action": "failed", "reason": str(error)}))
        print(f"rework_gate.py: {error}", file=sys.stderr)
        return EXIT_FAILED
    _append_outputs(args.outputs, fields)
    print(json.dumps(fields))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
