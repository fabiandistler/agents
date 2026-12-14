"""The I/O of the triage's own ``ready-for-agent`` label (ADR-0039).

``issue_triage.py publish`` sets the label only when
``issue_triage_policy.ready_for_agent_gate`` allows it. This module counts the
bot's ``ready-for-agent`` labels of the last 24 hours from the repository's
issue events, failing closed, and dispatches the implementer queue after the
label is set, because a label set with the workflow token starts no run.

Standard library only. Messages name the API call, never issue text.
"""

from __future__ import annotations

import sys
from datetime import datetime

import pr_github_client
from factory_handoff import IMPLEMENTER_QUEUE_WORKFLOW, READY_FOR_AGENT, WORKFLOW_BOT_LOGIN
from implementer_follow_up import Dispatch, send
from issue_triage_policy import READY_FOR_AGENT_WINDOW, parse_time
from pr_github_client import get_json

SCRIPT = "issue_triage.py"


def _created_at(event: dict) -> datetime:
    created_at = event.get("created_at")
    malformed = pr_github_client.FetchError(
        "GitHub API returned an issue event with a malformed created_at"
    )
    if not isinstance(created_at, str):
        raise malformed
    try:
        return parse_time(created_at)
    except ValueError as error:
        raise malformed from error


def start_queue(client, repo: str) -> str:
    """Dispatch the implementer queue on the default branch (ADR-0039).

    A label set with the workflow token starts no ``labeled`` run, so the
    queue would wait for its hourly run otherwise. That run stays the
    fallback: a failed dispatch is a warning, not a failed publish.
    """
    try:
        repository = get_json(client, f"/repos/{repo}")
        branch = repository.get("default_branch") if isinstance(repository, dict) else None
        if not isinstance(branch, str) or not branch:
            raise pr_github_client.FetchError("GitHub API returned no default branch")
    except pr_github_client.FetchError as error:
        return _dispatch_failed(str(error))
    queue = Dispatch(IMPLEMENTER_QUEUE_WORKFLOW, {"dry_run": "false"})
    follow_up = send(client, repo, branch, [queue])
    if follow_up.failed:
        return _dispatch_failed(follow_up.failed[0].reason)
    return "started"


def _dispatch_failed(reason: str) -> str:
    print(
        f"{SCRIPT}: warning: could not dispatch {IMPLEMENTER_QUEUE_WORKFLOW} ({reason});"
        f" {READY_FOR_AGENT} stays set and the queue's hourly run picks the issue up",
        file=sys.stderr,
    )
    return "failed"


def _event_id(event: dict) -> int:
    event_id = event.get("id")
    if not isinstance(event_id, int) or isinstance(event_id, bool):
        raise pr_github_client.FetchError("GitHub API returned an issue event without an id")
    return event_id


def _labeled_by_bot(event: dict, since: datetime) -> bool:
    label, actor = event.get("label"), event.get("actor")
    return (
        event.get("event") == "labeled"
        and isinstance(label, dict)
        and label.get("name") == READY_FOR_AGENT
        and isinstance(actor, dict)
        and actor.get("login") == WORKFLOW_BOT_LOGIN
        and _created_at(event) >= since
    )


def count_bot_ready_for_agent(client, repo: str, now: datetime) -> int:
    """How many ``ready-for-agent`` labels the workflow bot set in the last 24 hours.

    Reads the repository's issue events, which GitHub lists newest first, and
    stops at the first page that reaches past the window. An item out of
    that order raises ``FetchError``: an early stop could then undercount.
    A new event between two page fetches shifts the list, so the next page
    repeats the last item; each event ``id`` is counted once.
    """
    since = now - READY_FOR_AGENT_WINDOW
    path = f"/repos/{repo}/issues/events"
    counted: set[int] = set()
    oldest_seen: datetime | None = None
    page = 1
    while True:
        params: dict[str, object] = {"per_page": pr_github_client.PER_PAGE, "page": page}
        events = get_json(client, path, params=params)
        if not isinstance(events, list) or not all(isinstance(e, dict) for e in events):
            raise pr_github_client.FetchError(
                f"GitHub API returned an unexpected payload for {path}"
            )
        for event in events:
            at = _created_at(event)
            if oldest_seen is not None and at > oldest_seen:
                raise pr_github_client.FetchError(f"GitHub API listed {path} out of order")
            oldest_seen = at
            if _labeled_by_bot(event, since):
                counted.add(_event_id(event))
        if len(events) < pr_github_client.PER_PAGE or (oldest_seen and oldest_seen < since):
            return len(counted)
        page += 1


def count_or_none(client, repo: str, now: datetime) -> int | None:
    """The count of ``count_bot_ready_for_agent``; None when it failed, so no label is set."""
    try:
        return count_bot_ready_for_agent(client, repo, now)
    except pr_github_client.FetchError as error:
        print(
            f"{SCRIPT}: warning: could not count the bot's {READY_FOR_AGENT} labels ({error});"
            " setting none",
            file=sys.stderr,
        )
        return None
