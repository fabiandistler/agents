"""Triage overrides in one issue's history: a person replacing the triage bot's label.

The issue triage's publish job (scripts/issue_triage.py) posts its marked
comment and, a second or two later, sets the state label with the workflow
token. Other workflows set state labels with the same token, so a label by
`github-actions[bot]` counts as the triage's only within `TRIAGE_WINDOW` after
a marked comment by that login. A person is an actor of type `User`, with or
without a GitHub App acting for them; the triage bot and the Claude App are of
type `Bot`. Finding with the events checked: docs/agents/consolidation.md,
"Evidence types" (#1209).

Standard library only. Errors name the API call, never issue or comment text.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from factory_handoff import ISSUE_TRIAGE, STATE_LABELS, WORKFLOW_BOT_LOGIN
from issue_triage_policy import BOT_STATES
from pr_github_client import FetchError, ReadClient, paginate

# How long after its marked comment the triage's own label event may come.
TRIAGE_WINDOW = timedelta(minutes=1)
# How long after an override a comment by the same person still explains it.
COMMENT_WINDOW = timedelta(minutes=10)


@dataclass(frozen=True)
class Override:
    """A person replaced ``triage_label``, set by the triage, with ``label``."""

    event_id: int
    login: str
    at: datetime
    triage_label: str
    label: str
    set_at: datetime

    def describe(self) -> str:
        by = f"{self.login} replaced it with `{self.label}`"
        return f"The triage set `{self.triage_label}`; {by}."


def _login(item: dict, key: str) -> str:
    who = item.get(key)
    login = who.get("login") if isinstance(who, dict) else None
    return login if isinstance(login, str) else ""


def _actor_type(event: dict) -> str:
    actor = event.get("actor")
    kind = actor.get("type") if isinstance(actor, dict) else None
    return kind if isinstance(kind, str) else ""


def _label(event: dict) -> str:
    label = event.get("label")
    name = label.get("name") if isinstance(label, dict) else None
    return name if isinstance(name, str) else ""


def _triage_times(comments: Sequence[dict], parse: Callable[[object], datetime]) -> list[datetime]:
    return [
        parse(comment.get("created_at"))
        for comment in comments
        if _login(comment, "user") == WORKFLOW_BOT_LOGIN
        and ISSUE_TRIAGE.pattern.search(str(comment.get("body") or ""))
    ]


def find_overrides(
    events: Sequence[dict], comments: Sequence[dict], parse: Callable[[object], datetime]
) -> list[Override]:
    """The overrides in an issue's label events, oldest first.

    ``parse`` reads a GitHub timestamp. A triage label stays the one to
    override until any state label is added after it; only a person's addition
    of another state label is an override.
    """
    triage_times = _triage_times(comments, parse)
    overrides: list[Override] = []
    current: tuple[str, datetime] | None = None
    for event in events:
        name = _label(event)
        if event.get("event") != "labeled" or name not in STATE_LABELS:
            continue
        at = parse(event.get("created_at"))
        if _login(event, "actor") == WORKFLOW_BOT_LOGIN and name in BOT_STATES:
            by_triage = any(timedelta(0) <= at - t <= TRIAGE_WINDOW for t in triage_times)
            current = (name, at) if by_triage else None
            continue
        if current is not None and name != current[0] and _actor_type(event) == "User":
            event_id = event.get("id")
            overrides.append(
                Override(
                    event_id if isinstance(event_id, int) else 0,
                    _login(event, "actor"),
                    at,
                    current[0],
                    name,
                    current[1],
                )
            )
        current = None
    return overrides


def explaining_comments(
    override: Override, comments: Sequence[dict], parse: Callable[[object], datetime]
) -> list[dict]:
    """The overrider's comments from the triage label until shortly after the override."""
    return [
        comment
        for comment in comments
        if _login(comment, "user") == override.login
        and override.set_at <= parse(comment.get("created_at")) <= override.at + COMMENT_WINDOW
    ]


@dataclass(frozen=True)
class IssueOverride:
    """An override with its issue, the link to its label event and the overrider's comments."""

    url: str
    override: Override
    comments: list[dict]


def issue_overrides(
    client: ReadClient, repo: str, since: datetime, parse: Callable[[object], datetime]
) -> list[IssueOverride]:
    """The overrides after ``since`` in the issues (not pull requests) updated since then."""
    found = []
    params: dict[str, object] = {"state": "all", "since": since.isoformat()}
    for issue in paginate(client, f"/repos/{repo}/issues", params):
        number = issue.get("number")
        if "pull_request" in issue:
            continue
        if isinstance(number, bool) or not isinstance(number, int):
            raise FetchError("GitHub API returned an issue without a number")
        events = paginate(client, f"/repos/{repo}/issues/{number}/events")
        comments = paginate(client, f"/repos/{repo}/issues/{number}/comments")
        found.extend(
            IssueOverride(
                f"https://github.com/{repo}/issues/{number}#event-{override.event_id}",
                override,
                explaining_comments(override, comments, parse),
            )
            for override in find_overrides(events, comments, parse)
            if override.at > since
        )
    return found
