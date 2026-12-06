"""Decide whether the maintainer released a gated verdict (issue #1199).

A `concerns` or `block` verdict on a reach path keeps `pr-review/verdict` red
until ``human:released`` is on the pull request (``pr_verdict_status.py``).
Anyone with triage role, and the App, can add a label, so the label alone
releases nothing: the latest ``labeled`` event for it must come from the
maintainer's own user account, as ADR-0027 ignores bot senders. A push takes
the label off (``pr_plan.plan_hold``), so a release covers one head only.
"""

from __future__ import annotations

from pr_actions import MAINTAINER_LOGIN
from pr_github_client import ReadClient, paginate
from pr_labels import HUMAN_RELEASED


def released_by_maintainer(events: list[dict]) -> bool:
    """Whether the latest ``human:released`` label event is the maintainer's.

    ``events`` is the issue event list of the pull request, oldest first, as
    the REST API returns it.
    """
    releases = [event for event in events if _adds_release_label(event)]
    if not releases:
        return False
    actor = releases[-1].get("actor")
    return (
        isinstance(actor, dict)
        and actor.get("type") == "User"
        and actor.get("login") == MAINTAINER_LOGIN
    )


def fetch_human_released(client: ReadClient, repo: str, number: int, labels: list[str]) -> bool:
    """Whether the pull request carries a valid maintainer release.

    ``labels`` are its current labels. Without the label no event is fetched:
    nothing can be released.
    """
    if HUMAN_RELEASED not in labels:
        return False
    return released_by_maintainer(paginate(client, f"/repos/{repo}/issues/{number}/events"))


def _adds_release_label(event: dict) -> bool:
    label = event.get("label")
    return (
        event.get("event") == "labeled"
        and isinstance(label, dict)
        and label.get("name") == HUMAN_RELEASED
    )
