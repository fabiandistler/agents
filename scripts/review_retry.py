#!/usr/bin/env python3
"""The review-retry sweep: re-run a review that a usage limit left unavailable (ADR-0029).

Model-free, with the workflow's GITHUB_TOKEN. An open pull request
labelled review:unavailable is re-run only when its sticky comment's
review-limit marker names the live head and a reset at least a minute past,
and no review-retry marker names that head; at most MAX_RETRIES per sweep,
the earliest reset first. Anything unclear is skipped with its reason. The
output names how long a waiter sleeps until the earliest reset ahead is due.
"""

from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from factory_handoff import (
    REVIEW_LIMIT,
    REVIEW_RETRY,
    REVIEW_STICKY,
    REVIEW_WORKFLOW,
    format_marker,
    read_markers,
)
from pr_cli import print_json, repo_argument
from pr_github import comment_entry
from pr_github_client import FetchError, client_from_env, get_json, paginate
from pr_labels import VERDICT_PREFIX
from pr_review_limit import TIME_FORMAT, UNKNOWN

MAX_RETRIES = 3
# A waiter sleeps in one job, and GitHub-hosted runners end a job after 6 hours.
MAX_WAIT = timedelta(hours=5, minutes=40)
UNAVAILABLE = f"{VERDICT_PREFIX}unavailable"
RETRY = "retry"
SKIP = "skip"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

HELP_EPILOG = """\
stdout: {"repo", "write", "wait_seconds", "pull_requests": [{"pr", "action", "reason"}]}
  for each open pull request labelled review:unavailable; action is retry or skip.
  Without --write it only plans; with it, each retry posts its marker, then dispatches
  pr-review.yml. wait_seconds: until the earliest reset ahead is due, or null when none
  is due within 5h40m.
exit codes: 0 swept; 1 a GitHub call failed (cause on stderr); 2 usage error.
env: GITHUB_TOKEN. example: review_retry.py --repo owner/repo --write
"""


@dataclass(frozen=True)
class Choice:
    """What the sweep does with one pull request, and why."""

    pr: int
    action: str
    reason: str
    head: str = ""
    resets: str = ""
    # When a skipped review may re-run; set only while its reset lies ahead.
    due: datetime | None = None


def _limit_marker(comments: list[dict]) -> dict:
    """The one review-limit marker of the sticky comment; ``ValueError`` names why there is none."""
    stickies = read_markers(REVIEW_STICKY, comments)
    if not stickies:
        raise ValueError("no review comment by the workflow bot")
    entry = stickies[0].entry
    markers = [marker for read in read_markers(REVIEW_LIMIT, [entry]) for marker in read.markers]
    if len(markers) > 1:
        raise ValueError(f"the review comment holds {len(markers)} usage-limit markers")
    if markers:
        return markers[0]
    if "<!-- review-limit" in str(entry.get("body")):
        raise ValueError("the usage-limit marker is malformed")
    raise ValueError("the review names no usage limit")


def _due(pull: dict, marker: dict, comments: list[dict]) -> datetime:
    """When the review may re-run; ``ValueError`` names why it never may."""
    if marker["head"] != pull["head"].get("sha"):
        raise ValueError("the review was for another head")
    retried = read_markers(REVIEW_RETRY, comments)
    if any(found["head"] == marker["head"] for read in retried for found in read.markers):
        raise ValueError("this head was already re-run once")
    if marker["resets"] == UNKNOWN:
        raise ValueError("the reset time is unknown")
    resets = datetime.strptime(str(marker["resets"]), TIME_FORMAT).replace(tzinfo=timezone.utc)
    # The CLI names whole minutes, so the reset may fall late in the named one.
    return resets + timedelta(minutes=1)


def choose(pull: dict, comments: list[dict], repo: str, now: datetime) -> Choice:
    """Retry or skip one pull request; ``comments`` as ``pr_github.comment_entry`` builds them."""
    number = int(pull["number"])
    head_repo = (pull.get("head") or {}).get("repo") or {}
    if pull.get("draft") is not False:
        return Choice(number, SKIP, "the pull request is a draft")
    if str(head_repo.get("full_name", "")).lower() != repo.lower():
        return Choice(number, SKIP, "the head branch is in another repository")
    try:
        marker = _limit_marker(comments)
        due = _due(pull, marker, comments)
    except ValueError as error:
        return Choice(number, SKIP, str(error))
    if now < due:
        return Choice(number, SKIP, f"the retry waits until {due.strftime(TIME_FORMAT)}", due=due)
    resets = str(marker["resets"])
    reason = f"the {marker['limit']} limit reset at {resets}"
    return Choice(number, RETRY, reason, str(marker["head"]), resets)


def cap(choices: list[Choice], limit: int = MAX_RETRIES) -> list[Choice]:
    """Keep the ``limit`` retries with the earliest reset; the others become skips."""
    retries = sorted((c for c in choices if c.action == RETRY), key=lambda c: (c.resets, c.pr))
    over = [
        replace(choice, action=SKIP, reason=f"over the cap of {limit} retries per sweep")
        for choice in retries[limit:]
    ]
    return retries[:limit] + over + [c for c in choices if c.action == SKIP]


def wait_seconds(choices: list[Choice], now: datetime, limit: timedelta = MAX_WAIT) -> int | None:
    """Seconds until the earliest reset ahead is due; ``None`` when no job could sleep that long."""
    dues = [choice.due for choice in choices if choice.due]
    if not dues or min(dues) - now > limit:
        return None
    return math.ceil((min(dues) - now).total_seconds())


def _retry(client, repo: str, ref: str, choice: Choice) -> None:
    """Post the retry marker before the dispatch, so a failed write never doubles a run."""
    marker = format_marker(REVIEW_RETRY, head=choice.head)
    note = f"Re-running the review of `{choice.head[:7]}`: {choice.reason} (ADR-0029)."
    client.post(f"/repos/{repo}/issues/{choice.pr}/comments", {"body": f"{marker}\n{note}"})
    client.post(
        f"/repos/{repo}/actions/workflows/{REVIEW_WORKFLOW}/dispatches",
        {"ref": ref, "inputs": {"pr": str(choice.pr), "dry_run": "false"}},
    )


def sweep(client, repo: str, now: datetime, write: bool) -> tuple[list[Choice], list[str]]:
    """Choose for every unavailable pull request, then re-run the chosen ones with ``write``."""
    choices = []
    for pull in paginate(client, f"/repos/{repo}/pulls", {"state": "open"}):
        names = {label.get("name") for label in pull.get("labels") or [] if isinstance(label, dict)}
        if UNAVAILABLE in names:
            path = f"/repos/{repo}/issues/{pull['number']}/comments"
            comments = [comment_entry(entry) for entry in paginate(client, path)]
            choices.append(choose(pull, comments, repo, now))
    choices = cap(choices)
    errors = []
    retries = [choice for choice in choices if choice.action == RETRY]
    if write and retries:
        ref = str(get_json(client, f"/repos/{repo}").get("default_branch"))
        for choice in retries:
            try:
                _retry(client, repo, ref, choice)
            except FetchError as error:
                errors.append(f"review_retry.py: pull request #{choice.pr}: {error}")
    return choices, errors


def main(argv: list[str] | None = None, client=None, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--repo", required=True, type=repo_argument, help="OWNER/REPO")
    parser.add_argument("--write", action="store_true", help="post markers and dispatch")
    options = parser.parse_args(argv)
    now = now or datetime.now(timezone.utc)
    try:
        choices, errors = sweep(client_from_env(client), options.repo, now, options.write)
    except FetchError as error:
        print(f"review_retry.py: {error}", file=sys.stderr)
        return EXIT_FAILED
    entries = [{"pr": c.pr, "action": c.action, "reason": c.reason} for c in choices]
    wait = wait_seconds(choices, now)
    print_json(
        {
            "repo": options.repo,
            "write": options.write,
            "wait_seconds": wait,
            "pull_requests": entries,
        }
    )
    for error in errors:
        print(error, file=sys.stderr)
    return EXIT_FAILED if errors else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
