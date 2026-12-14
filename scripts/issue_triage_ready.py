"""The GitHub side of the triage's daily ``ready-for-agent`` cap (ADR-0039).

``issue_triage_policy.cap_gate`` decides from a count; this module makes it:

- ``labeled_today`` counts, model-free, the issues the workflow bot gave
  ``ready-for-agent`` within ``CAP_WINDOW``, from the repository's issue
  events. ``gate`` turns any failure of the count into ``count-failed``, so
  the bot sets no label (fail closed).
- ``start_queue`` dispatches the caller's implementer queue after the bot set
  the label: a label set with GITHUB_TOKEN starts no ``labeled`` workflow. A
  failed dispatch only warns; the queue's hourly run is the fallback.

Standard library only. Errors name the API call, never issue text.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone

from factory_handoff import IMPLEMENTER_QUEUE_WORKFLOW, READY_FOR_AGENT, WORKFLOW_BOT_LOGIN
from github_events import adds_label, parse_timestamp
from implementer_follow_up import Dispatch, send
from issue_triage_policy import CAP_WINDOW, cap_gate
from pr_github_client import PER_PAGE, FetchError, ReadClient, get_json

SCRIPT = "issue_triage.py"


def _event_time(event: object, path: str) -> datetime:
    message = f"GitHub API returned an event without a valid created_at for {path}"
    created_at = event.get("created_at") if isinstance(event, dict) else None
    if not isinstance(created_at, str):
        raise FetchError(message)
    try:
        return parse_timestamp(created_at)
    except ValueError as error:
        raise FetchError(message) from error


def labeled_today(client: ReadClient, repo: str, now: datetime) -> int:
    """Issues the workflow bot gave ready-for-agent since ``now - CAP_WINDOW``.

    The listing comes newest first (checked per page, else the window could not
    end), so reading stops at the first page that reaches past the window.
    """
    path, since = f"/repos/{repo}/issues/events", now - CAP_WINDOW
    issues: set[int] = set()
    page = 1
    while True:
        events = get_json(client, path, params={"per_page": PER_PAGE, "page": page})
        if not isinstance(events, list):
            raise FetchError(f"GitHub API returned an unexpected payload for {path}")
        times = [_event_time(event, path) for event in events]
        if times and times[0] < times[-1]:
            raise FetchError(f"GitHub API did not list {path} newest first")
        for event, moment in zip(events, times):
            actor, issue = event.get("actor"), event.get("issue")
            if not adds_label(event, READY_FOR_AGENT) or moment < since:
                continue
            if not isinstance(actor, dict) or actor.get("login") != WORKFLOW_BOT_LOGIN:
                continue
            number = issue.get("number") if isinstance(issue, dict) else None
            if type(number) is not int:
                raise FetchError(f"GitHub API returned a labeled event without an issue for {path}")
            issues.add(number)
        if len(events) < PER_PAGE or not times or times[-1] < since:
            return len(issues)
        page += 1


def gate(client: ReadClient, repo: str, cap: int) -> dict:
    """``cap_gate`` over today's count; a failed count is reported and fails closed."""
    try:
        today = labeled_today(client, repo, datetime.now(timezone.utc))
    except FetchError as error:
        print(
            f"{SCRIPT}: counting today's {READY_FOR_AGENT} labels failed: {error}", file=sys.stderr
        )
        today = None
    return cap_gate(cap, today)


def start_queue(client, repo: str) -> str:
    """Dispatch the implementer queue on the default branch: ``started`` or ``failed``."""
    path = f"/repos/{repo}"
    try:
        repository = get_json(client, path)
        branch = repository.get("default_branch") if isinstance(repository, dict) else None
        if not isinstance(branch, str) or not branch:
            raise FetchError(f"GitHub API returned no default branch for {path}")
        failed = send(
            client, repo, branch, [Dispatch(IMPLEMENTER_QUEUE_WORKFLOW, {"dry_run": "false"})]
        ).failed
        reason = failed[0].reason if failed else None
    except FetchError as error:
        reason = str(error)
    if reason is None:
        return "started"
    print(
        f"{SCRIPT}: dispatching {IMPLEMENTER_QUEUE_WORKFLOW} failed: {reason};"
        " the queue's hourly run starts the issue",
        file=sys.stderr,
    )
    return "failed"
