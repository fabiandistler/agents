"""Decide whether the maintainer released a gated verdict (issue #1199).

A `concerns` or `block` verdict on a reach path keeps `pr-review/verdict` red
until ``human:released`` is on the pull request (``pr_verdict_status.py``).
Anyone with triage role, and the App, can add a label, so the label alone
releases nothing: the latest ``labeled`` event for it must come from the
maintainer's own user account, as ADR-0027 ignores bot senders.

A release covers one head only. A push takes the label off
(``pr_plan.plan_hold``), but that hold may not run (Actions did not start) or
may fail before its label write, so the release is also bound to the head: the
maintainer's event counts only when it is newer than the push that made the
head commit the branch head and newer than the latest force push of the head
branch. The push time comes from the repository activity of the head branch,
which GitHub records; a commit's committer date would not do, as the pusher
sets it (``GIT_COMMITTER_DATE``) and could backdate a commit to before the
release.

The actor check tells the maintainer apart from bots and the App, not from an
agent that acts under the maintainer's own account with their token.
"""

from __future__ import annotations

from datetime import datetime
from typing import NamedTuple

from github_events import adds_label, parse_timestamp
from pr_actions import MAINTAINER_LOGIN
from pr_github_client import FetchError, ReadClient, get_json, paginate
from pr_labels import HUMAN_RELEASED

FORCE_PUSHED = "head_ref_force_pushed"
# The largest page the activity endpoint serves; it pages by cursor, not number.
ACTIVITY_PAGE = 100


class HeadBranch(NamedTuple):
    """The pull request's head: the repository and branch it lives on, and its commit."""

    repo: str
    ref: str
    sha: str


def released_by_maintainer(events: list[dict], head_pushed_at: datetime) -> bool:
    """Whether the latest ``human:released`` label event is the maintainer's, for this head.

    ``events`` is the issue event list of the pull request, oldest first, as
    the REST API returns it. ``head_pushed_at`` is when the head commit was
    pushed to the head branch; a release at or before it, or before the latest
    force push, was given for an earlier head.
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
        [head_pushed_at]
        + [_event_time(event) for event in events if event.get("event") == FORCE_PUSHED]
    )
    return _event_time(release) > head_since


def fetch_human_released(
    client: ReadClient,
    repo: str,
    number: int,
    labels: list[str],
    head: HeadBranch,
) -> bool:
    """Whether the pull request carries a valid maintainer release for its head.

    ``labels`` are its current labels. Without the label no event is fetched:
    nothing can be released.
    """
    if HUMAN_RELEASED not in labels:
        return False
    events = paginate(client, f"/repos/{repo}/issues/{number}/events")
    return released_by_maintainer(events, _pushed_at(client, head))


def _pushed_at(client: ReadClient, head: HeadBranch) -> datetime:
    """When ``head.sha`` was last pushed to ``head.ref``, from the repository activity.

    The activity list is newest first; the head commit is the branch head, so
    the push that made it so is on the first page.
    """
    if not head.repo:
        # A deleted fork leaves the pull request without a head repository.
        raise FetchError("GitHub API returned no head repository for the pull request")
    path = f"/repos/{head.repo}/activity"
    activities = get_json(client, path, params={"ref": head.ref, "per_page": ACTIVITY_PAGE})
    if not isinstance(activities, list):
        raise FetchError(f"GitHub API returned an unexpected payload for {path}")
    for activity in activities:
        if isinstance(activity, dict) and activity.get("after") == head.sha:
            timestamp = activity.get("timestamp")
            if not isinstance(timestamp, str):
                raise FetchError(f"GitHub API returned an activity without 'timestamp' for {path}")
            try:
                return parse_timestamp(timestamp)
            except ValueError as error:
                raise FetchError(
                    f"GitHub API returned an activity with a malformed 'timestamp' for {path}"
                ) from error
    raise FetchError(f"GitHub API returned no push of the head commit for {path}")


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
