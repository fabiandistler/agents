"""The Consolidation gate's signals: evidence from the git host, attributed to a file.

A signal source is a function ``(client, view) -> list[Signal]``, listed in
`SIGNAL_SOURCES`. The gate calls every source once per run with a `GateView`
(the candidates, the watermark and the closed pull requests it already read).
A source returns only signals from trusted authors (`trusted`) since the
watermark, and sets `Signal.file` by the spec's attribution rules (#1201,
"Attributing signals"): an explicit citation of a candidate first, else the
file of the task that produced the signal, else None. A signal counts toward
selection only when ``counts`` is true and ``file`` is a candidate; every
signal reaches the context file.

Standard library only. Errors name the API call, never issue or comment text.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from agent_brief import is_trusted
from consolidation_overrides import explaining_comments, find_overrides
from factory_handoff import APP_LOGIN, WORKFLOW_BOT_LOGIN
from pr_github import author_login
from pr_github_client import FetchError, ReadClient, paginate
from retro_counter import json_object
from retro_gate import CONSOLIDATION_BRANCH_PREFIX, RETRO_BRANCH_PREFIX

# How long a rejected Consolidation proposal stays in view (spec #1201, story 22).
REJECTION_MEMORY = timedelta(days=90)

# The file triage overrides count for unless their comment cites another (#1201).
TRIAGE_PROMPT = "scripts/issue_triage_prompt.md"

# Bots whose text may reach the context besides people with write access.
TRUSTED_BOTS = frozenset({APP_LOGIN, WORKFLOW_BOT_LOGIN})


@dataclass(frozen=True)
class Signal:
    """One piece of evidence from the git host, already from a trusted author.

    ``file`` is the candidate it is attributed to (spec #1201, "Attributing
    signals"), None when no rule places it; ``counts`` says whether it may
    count toward selection or is context only.
    """

    kind: str
    url: str
    author: str
    at: datetime
    text: str
    file: str | None = None
    counts: bool = True


@dataclass(frozen=True)
class GateView:
    """What every signal source gets: the candidates, the watermark and the shared reads.

    ``now`` is the gate's clock (the run's day); None means the wall clock.
    """

    repo: str
    candidates: tuple[str, ...]
    since: datetime
    closed_pulls: tuple[dict, ...]
    now: datetime | None = None


SignalSource = Callable[[ReadClient, GateView], list[Signal]]


def trusted(item: dict) -> bool:
    """Owners, members, collaborators, the review bot and the Claude App."""
    return is_trusted(item) or author_login(item) in TRUSTED_BOTS


def _text(item: dict) -> str:
    body = item.get("body")
    return body if isinstance(body, str) else ""


def timestamp(value: object, what: str) -> datetime:
    if not isinstance(value, str):
        raise FetchError(f"GitHub API returned no {what}")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise FetchError(f"GitHub API returned a malformed {what}") from error


def own_branch(pull: dict, repo: str, prefix: str) -> bool:
    head = json_object(pull.get("head"))
    ref = head.get("ref")
    full_name = json_object(head.get("repo")).get("full_name")
    return (
        isinstance(ref, str)
        and ref.startswith(prefix)
        and isinstance(full_name, str)
        and full_name.lower() == repo.lower()
    )


def merged_at(pull: dict) -> datetime | None:
    value = pull.get("merged_at")
    return None if value is None else timestamp(value, "merge time")


def pull_number(pull: dict) -> int:
    number = pull.get("number")
    if isinstance(number, bool) or not isinstance(number, int):
        raise FetchError("GitHub API returned a pull request without a number")
    return number


def merged_retro_pulls(client: ReadClient, view: GateView) -> list[Signal]:
    """Merged Retro pull requests since the watermark, as context only.

    Consolidation sees what Retro added recently, so it can spot a duplicate of
    it. Trusted text only: the body when its author is trusted, and the
    trusted comments.
    """
    signals = []
    for pull in view.closed_pulls:
        merged = merged_at(pull)
        if merged is None or merged <= view.since:
            continue
        if not own_branch(pull, view.repo, RETRO_BRANCH_PREFIX):
            continue
        number = pull_number(pull)
        url = f"https://github.com/{view.repo}/pull/{number}"
        items = [pull, *paginate(client, f"/repos/{view.repo}/issues/{number}/comments")]
        signals.extend(
            Signal(
                kind="merged Retro pull request",
                url=str(item.get("html_url") or url),
                author=author_login(item) or "",
                at=merged,
                text=_text(item),
                counts=False,
            )
            for item in items
            if trusted(item) and _text(item).strip()
        )
    return signals


def _event_time(value: object) -> datetime:
    return timestamp(value, "event or comment time")


def attribute(text: str, candidates: Sequence[str], default: str | None) -> str | None:
    """The file a signal counts for (spec #1201, "Attributing signals").

    Rule 1: a candidate the text names by path, or a skill by `skills/<name>`
    or `` `<name>` ``, wins. Rule 2: else ``default``, the file of the task
    that produced the signal. Only a candidate is ever returned.
    """
    for path in candidates:
        parts = path.split("/")
        names = [path]
        if len(parts) > 2 and parts[0] == "skills":
            names += [f"skills/{parts[1]}", f"`{parts[1]}`"]
        if any(name in text for name in names):
            return path
    return default if default in candidates else None


def triage_overrides(client: ReadClient, view: GateView) -> list[Signal]:
    """People replacing a state label the issue triage set, since the watermark.

    Counts for the triage prompt unless the overrider's comment cites another
    candidate. Label changes by bots alone are no override.
    """
    signals = []
    params: dict[str, object] = {"state": "all", "since": view.since.isoformat()}
    for issue in paginate(client, f"/repos/{view.repo}/issues", params):
        if "pull_request" in issue:
            continue
        number = pull_number(issue)
        base = f"/repos/{view.repo}/issues/{number}"
        events = paginate(client, f"{base}/events")
        comments = paginate(client, f"{base}/comments")
        for override in find_overrides(events, comments, _event_time):
            if override.at <= view.since:
                continue
            said = [c for c in explaining_comments(override, comments, _event_time) if trusted(c)]
            text = "\n\n".join(
                [
                    (
                        f"The triage set `{override.triage_label}`; {override.login} "
                        f"replaced it with `{override.label}`."
                    ),
                    *(_text(c) for c in said),
                ]
            )
            cited = "\n".join(_text(c) for c in said)
            signals.append(
                Signal(
                    kind="triage override",
                    url=f"https://github.com/{view.repo}/issues/{number}#event-{override.event_id}",
                    author=override.login,
                    at=override.at,
                    text=text,
                    file=attribute(cited, view.candidates, TRIAGE_PROMPT),
                )
            )
    return signals


def _closing_comment(client: ReadClient, repo: str, number: int, closed: datetime) -> dict | None:
    """The last trusted comment at or before the close, None when there is none."""
    before = [
        item
        for item in paginate(client, f"/repos/{repo}/issues/{number}/comments")
        if trusted(item)
        and _text(item).strip()
        and timestamp(item.get("created_at"), "comment time") <= closed
    ]
    return before[-1] if before else None


def _rejection_text(pull: dict, closing: dict | None) -> str:
    proposal = _text(pull) if trusted(pull) else "(proposal text by an untrusted author left out)"
    if closing is None:
        return f"Proposal:\n\n{proposal}\n\nClosed without a comment."
    by = author_login(closing) or ""
    return f"Proposal:\n\n{proposal}\n\nClosing comment by @{by}:\n\n{_text(closing)}"


def rejected_proposals(client: ReadClient, view: GateView) -> list[Signal]:
    """Closed, unmerged Consolidation pull requests of the last 90 days, per file they changed.

    Every one reaches the context, so a rejected change is not proposed again
    without new evidence. The maintainer's closing comment (the last trusted
    comment at or before the close) is an override signal: it counts for the
    file when the pull request closed after the watermark.
    """
    cutoff = (view.now or datetime.now(UTC)) - REJECTION_MEMORY
    signals = []
    for pull in view.closed_pulls:
        if merged_at(pull) is not None:
            continue
        if not own_branch(pull, view.repo, CONSOLIDATION_BRANCH_PREFIX):
            continue
        closed = timestamp(pull.get("closed_at"), "close time")
        if closed < cutoff:
            continue
        number = pull_number(pull)
        changed = {
            item.get("filename")
            for item in paginate(client, f"/repos/{view.repo}/pulls/{number}/files")
        }
        files = [file for file in view.candidates if file in changed]
        if not files:
            continue
        closing = _closing_comment(client, view.repo, number, closed)
        signals.extend(
            Signal(
                kind="rejected Consolidation proposal",
                url=str(pull.get("html_url") or f"https://github.com/{view.repo}/pull/{number}"),
                author=author_login(closing or pull) or "",
                at=closed,
                text=_rejection_text(pull, closing),
                file=file,
                counts=closing is not None and closed > view.since,
            )
            for file in files
        )
    return signals


# The sources the gate asks for signals. Later ones (spec #1201: review
# findings, Rework markers, maintainer commits, triage overrides, rejected
# proposals) are appended here; see the module docstring for how they count.
SIGNAL_SOURCES: tuple[SignalSource, ...] = (
    merged_retro_pulls,
    triage_overrides,
    rejected_proposals,
)


def collect_signals(
    client: ReadClient, view: GateView, sources: Sequence[SignalSource]
) -> list[Signal]:
    return [signal for source in sources for signal in source(client, view)]
