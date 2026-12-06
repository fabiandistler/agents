"""Decide whether the maintainer released a gated verdict (issue #1199).

A `concerns` or `block` verdict on a reach path keeps `pr-review/verdict` red
until ``human:released`` is on the pull request (``pr_verdict_status.py``).
Anyone with triage role, and the App, can add a label, so the label alone
releases nothing: the latest ``labeled`` event for it must come from the
maintainer's own user account, as ADR-0027 ignores bot senders.

A release covers one head only. A push takes the label off
(``pr_plan.plan_hold``), but that hold may not run (Actions did not start) or
may fail before its label write, so the release is also bound to the head: the
maintainer's event counts only when it is newer than the head commit's
committer date and newer than the latest force push of the head branch.
"""

from __future__ import annotations

from datetime import datetime

from github_events import adds_label, parse_timestamp
from pr_actions import MAINTAINER_LOGIN
from pr_github_client import FetchError, ReadClient, get_json, paginate
from pr_labels import HUMAN_RELEASED

FORCE_PUSHED = "head_ref_force_pushed"


def released_by_maintainer(events: list[dict], head_committed_at: datetime) -> bool:
    """Whether the latest ``human:released`` label event is the maintainer's, for this head.

    ``events`` is the issue event list of the pull request, oldest first, as
    the REST API returns it. ``head_committed_at`` is the head commit's
    committer date; a release at or before it, or before the latest force
    push, was given for an earlier head.
    """
    releases = [event for event in events if adds_label(event, HUMAN_RELEASED)]
    if not releases:
        return False
    release = releases[-1]
    actor = release.get("actor")
    if not (
        isinstance(actor, dict)
        and actor.get("type") == "User"
        and actor.get("login") == MAINTAINER_LOGIN
    ):
        return False
    head_since = max(
        [head_committed_at]
        + [_event_time(event) for event in events if event.get("event") == FORCE_PUSHED]
    )
    return _event_time(release) > head_since


def fetch_human_released(
    client: ReadClient, repo: str, number: int, labels: list[str], head_sha: str
) -> bool:
    """Whether the pull request carries a valid maintainer release for ``head_sha``.

    ``labels`` are its current labels. Without the label no event is fetched:
    nothing can be released.
    """
    if HUMAN_RELEASED not in labels:
        return False
    events = paginate(client, f"/repos/{repo}/issues/{number}/events")
    return released_by_maintainer(events, _committer_date(client, repo, head_sha))


def _committer_date(client: ReadClient, repo: str, head_sha: str) -> datetime:
    path = f"/repos/{repo}/commits/{head_sha}"
    commit = get_json(client, path)
    details = commit.get("commit") if isinstance(commit, dict) else None
    committer = details.get("committer") if isinstance(details, dict) else None
    date = committer.get("date") if isinstance(committer, dict) else None
    if not isinstance(date, str):
        raise FetchError(f"GitHub API returned no committer date for {path}")
    try:
        return parse_timestamp(date)
    except ValueError as error:
        raise FetchError(f"GitHub API returned a malformed committer date for {path}") from error


def _event_time(event: dict) -> datetime:
    created_at = event.get("created_at")
    if not isinstance(created_at, str):
        raise FetchError("GitHub API returned an issue event without 'created_at'")
    try:
        return parse_timestamp(created_at)
    except ValueError as error:
        raise FetchError(
            "GitHub API returned an issue event with a malformed 'created_at'"
        ) from error
