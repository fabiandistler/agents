#!/usr/bin/env python3
"""The hand-off writes of the Conflict merge task (spec #1461, #1468, ADR-0040).

The model-free hand-off job runs this after the fix and push legs. For each
fix the gate listed it reads the leg's final outcome from the one downloaded
``outcome.json`` whose ``pull_request`` names that fix, wherever it lies under
the outcomes directory: actions/download-artifact extracts a single matching
artifact into the directory itself, and several into ``conflict-merge-<pr>/``
(run 49603865875). An outcome a person has to take
over (unsure, checks-red, out-of-scope, push-refused, workflow-permission)
gets, in Rework's order: on an ``agent/issue-<n>`` pull request whose body
closes its issue, ``ready-for-agent`` swapped for ``ready-for-human`` on that
issue; ``needs-review`` on the pull request; last, one bot comment with the
hand-off marker for the head, which the gate reads as "skip this head". A
head that already has a bot hand-off marker gets nothing new. Any other
outcome writes nothing. A leg without one valid outcome is an error, never a hand-off:
its pull request gets ``needs-review`` alone, because no agent comes back to it before
main moves. A push whose resolution comment failed is an error without a label.

Runs with GITHUB_TOKEN. Standard library only. Prints one JSON object; errors
name the pull request, file or API call, never pull request text.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import conflict_merge_policy as policy
from conflict_merge_gate import leg_record
from conflict_merge_workdir import (
    CHECKS_RED,
    OUT_OF_SCOPE,
    OUTCOME_FILE,
    PUSH_REFUSED,
    PUSHED,
    UNSURE,
    WORKFLOW_PERMISSION,
)
from factory_handoff import is_conflict_merge_branch
from implementer_claim import swap_to_human
from pr_cli import SHA_PATTERN, positive_int_argument, repo_argument, sha_argument
from pr_github import comment_entry
from pr_github_client import FetchError, GitHubClient, MissingTokenError, get_json, paginate
from pr_labels import NEEDS_REVIEW
from rework_policy import linked_issue

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

HANDOFF_OUTCOMES = (UNSURE, CHECKS_RED, OUT_OF_SCOPE, PUSH_REFUSED, WORKFLOW_PERMISSION)

HELP_EPILOG = """\
stdout: {"handoffs": [{"number", "outcome", "issue"}], "skipped": [{"number",
  "reason"}], "errors": [{"number", "reason"}]}; "issue" is the swapped issue
  or null.
--fixes is the gate's fix list as JSON: [{"number", "branch", "head_sha"}].
--outcomes holds one outcome.json per leg, at any depth: a lone artifact sits
  in the directory itself, several in conflict-merge-<pr>/. Each leg's file is
  the one whose pull_request names it. Without --write nothing is written.
exit codes: 0 every leg handled; 1 a leg has no valid outcome or two outcome
  files (--write sets needs-review), or pushed without
  its resolution comment (the others are still handed off), or a GitHub API
  error; 2 usage error.
env: GITHUB_TOKEN.

example:
  conflict_merge_handoff.py --repo owner/repo --main <sha> --fixes "$FIXES" \\
      --outcomes "$RUNNER_TEMP/outcomes" --run-id "$GITHUB_RUN_ID" --write
"""


@dataclass(frozen=True)
class HandoffRun:
    """The run being handed off: its repository, the gate's main, the artifacts, its link."""

    repo: str
    main_sha: str
    outcomes: Path
    run_url: str


def hand_off(client: GitHubClient, run: HandoffRun, fixes: list[dict], *, write: bool) -> dict:
    """Hand off each fix whose outcome needs a person; with ``write``, make the writes."""
    repo, main_sha = run.repo, run.main_sha
    report: dict[str, list[dict]] = {"handoffs": [], "skipped": [], "errors": []}
    leg_dirs = _leg_dirs(run.outcomes)
    without_record = []
    for fix in fixes:
        number, head_sha = fix["number"], fix["head_sha"]
        path = f"/repos/{repo}/issues/{number}"
        leg = {"pr": number, "head": head_sha, "main": main_sha}
        recorded, reason = _final_record(leg_dirs.get(number, []), leg)
        if recorded is None:
            report["errors"].append({"number": number, "reason": reason})
            without_record.append(path)
            continue
        outcome = recorded["outcome"]
        if outcome == PUSHED and recorded.get("comment") == "failed":
            # Not a hand-off: the merge is on the branch, only its explanation is missing.
            report["errors"].append(
                {"number": number, "reason": "pushed, but the resolution comment failed"}
            )
            continue
        if outcome not in HANDOFF_OUTCOMES:
            continue
        comments = [comment_entry(entry) for entry in paginate(client, f"{path}/comments")]
        if policy.handed_off(comments, head_sha):
            report["skipped"].append(
                {"number": number, "reason": "a hand-off already names this head"}
            )
            continue
        pull = get_json(client, f"/repos/{repo}/pulls/{number}")
        issue = linked_issue(pull, repo) if isinstance(pull, dict) else None
        report["handoffs"].append({"number": number, "outcome": outcome, "issue": issue})
        if not write:
            continue
        # Swap first and comment last, as Rework does: the marker stops later
        # tries, so it lands only once the rest is in place.
        if issue is not None:
            swap_to_human(client, f"/repos/{repo}/issues/{issue}")
        client.post(f"{path}/labels", {"labels": [NEEDS_REVIEW]})
        body = policy.handoff_comment(head_sha, main_sha, outcome, run.run_url)
        client.post(f"{path}/comments", {"body": body})
    if write:
        # Last, so that a label that fails holds up no hand-off.
        for path in without_record:
            client.post(f"{path}/labels", {"labels": [NEEDS_REVIEW]})
    return report


def _final_record(dirs: list[Path], leg: dict) -> tuple[dict | None, str]:
    """The one valid record of a leg, or None with the reason why there is none."""
    if len(dirs) != 1:
        return None, f"{len(dirs)} {OUTCOME_FILE} files name this pull request, expected 1"
    # As the push job reads it: a ready left behind means push-bundle recorded nothing.
    return leg_record(dirs[0], leg, "push")


def _leg_dirs(outcomes: Path) -> dict[int, list[Path]]:
    """The directories of every outcome file under ``outcomes``, by the pull request it names.

    A file that is not a JSON object naming a pull request names none; its leg
    then has no record, which ``hand_off`` reports as an error.
    """
    dirs: dict[int, list[Path]] = {}
    for path in sorted(outcomes.rglob(OUTCOME_FILE)):
        try:
            recorded = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        number = recorded.get("pull_request") if isinstance(recorded, dict) else None
        if isinstance(number, int) and not isinstance(number, bool):
            dirs.setdefault(number, []).append(path.parent)
    return dirs


def _fixes(value: str) -> list[dict]:
    try:
        fixes = json.loads(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a JSON list") from error
    if not isinstance(fixes, list) or not all(_is_fix(fix) for fix in fixes):
        raise argparse.ArgumentTypeError("must list objects with number, branch and head_sha")
    return fixes


def _is_fix(fix: object) -> bool:
    if not isinstance(fix, dict):
        return False
    number, branch, head_sha = fix.get("number"), fix.get("branch"), fix.get("head_sha")
    return (
        isinstance(number, int)
        and not isinstance(number, bool)
        and number > 0
        and is_conflict_merge_branch(branch)
        and isinstance(head_sha, str)
        and SHA_PATTERN.fullmatch(head_sha) is not None
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Hand off the Conflict merge legs a person has to take over.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--repo", required=True, type=repo_argument, help="OWNER/REPO")
    parser.add_argument("--main", required=True, type=sha_argument, help="the gate's main SHA")
    parser.add_argument("--fixes", required=True, type=_fixes, help="the gate's fix list")
    parser.add_argument("--outcomes", required=True, type=Path, help="the artifacts' directory")
    parser.add_argument("--run-id", required=True, type=positive_int_argument, help="this run")
    parser.add_argument("--write", action="store_true", help="label and comment")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    run_url = f"https://github.com/{args.repo}/actions/runs/{args.run_id}"
    run = HandoffRun(args.repo, args.main, args.outcomes, run_url)
    try:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            raise MissingTokenError("GITHUB_TOKEN is not set")
        report = hand_off(GitHubClient(token), run, args.fixes, write=args.write)
    except FetchError as error:
        print(json.dumps({"action": "failed", "reason": str(error)}))
        print(f"conflict_merge_handoff.py: {error}", file=sys.stderr)
        return EXIT_FAILED
    print(json.dumps(report))
    for error in report["errors"]:
        print(f"conflict_merge_handoff.py: #{error['number']}: {error['reason']}", file=sys.stderr)
    return EXIT_FAILED if report["errors"] else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
