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

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial

from agent_brief import is_trusted, item_body
from consolidation_attribution import IMPLEMENTER_FILES, REVIEW_PROMPT, TRIAGE_PROMPT, attribute
from consolidation_overrides import issue_overrides
from factory_handoff import (
    AGENT_BRANCH_PREFIX,
    AGENT_NAMESPACE,
    APP_LOGIN,
    CONSOLIDATION_BRANCH_PREFIX,
    RETRO_BRANCH_PREFIX,
    REWORK_ROUND,
    WORKFLOW_BOT_LOGIN,
    read_markers,
)
from pr_comment import is_sticky_comment
from pr_github import author_login, comment_entry
from pr_github_client import FetchError, ReadClient, paginate
from retro_counter import json_object, timestamp

# How long a rejected Consolidation proposal stays in view (spec #1201, story 22).
REJECTION_MEMORY = timedelta(days=90)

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
    The view holds each issue or pull request's comment thread once read
    (`comments`): several sources read the same threads. ``threads`` is that
    store, by number; a caller passes its own to keep the threads past the view
    (the select step hands them to the context step, #1392) or to start from
    threads read before.
    """

    repo: str
    candidates: tuple[str, ...]
    since: datetime
    closed_pulls: tuple[dict, ...]
    now: datetime | None = None
    threads: dict[int, tuple[dict, ...]] = field(default_factory=dict, repr=False, compare=False)

    def comments(self, client: ReadClient, number: int) -> tuple[dict, ...]:
        """The comment thread of issue or pull request ``number``, read at most once per store."""
        if number not in self.threads:
            path = f"/repos/{self.repo}/issues/{number}/comments"
            self.threads[number] = tuple(paginate(client, path))
        return self.threads[number]


SignalSource = Callable[[ReadClient, GateView], list[Signal]]


def trusted(item: dict) -> bool:
    """Owners, members, collaborators, the review bot and the Claude App."""
    return is_trusted(item) or author_login(item) in TRUSTED_BOTS


def human_trusted(item: dict) -> bool:
    """A person with write access: owner, member or collaborator, never a bot account."""
    user = json_object(item.get("user"))
    bot = user.get("type") == "Bot" or author_login(item).endswith("[bot]")
    return is_trusted(item) and not bot


def label_names(item: dict) -> frozenset[str]:
    """The label names of an issue or pull request as the REST API lists it."""
    labels = item.get("labels")
    names = (
        (label.get("name") for label in labels if isinstance(label, dict))
        if isinstance(labels, list)
        else ()
    )
    return frozenset(name for name in names if isinstance(name, str))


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
        items = [pull, *view.comments(client, number)]
        signals.extend(
            Signal(
                kind="merged Retro pull request",
                url=str(item.get("html_url") or url),
                author=author_login(item) or "",
                at=merged,
                text=item_body(item),
                counts=False,
            )
            for item in items
            if trusted(item) and item_body(item).strip()
        )
    return signals


# A review that ended with one of these verdicts, or listed findings, is a signal.
FINDING_VERDICTS = frozenset({"review:concerns", "review:block"})
_RISK_REASONS = re.compile(r"\*\*Risk reasons\*\*.*?(?=^\*\*|^---|\Z)", re.DOTALL | re.MULTILINE)


def _merged_since(view: GateView) -> list[tuple[dict, datetime]]:
    """The closed pull requests merged after the watermark, with their merge time."""
    merged = ((pull, merged_at(pull)) for pull in view.closed_pulls)
    return [(pull, at) for pull, at in merged if at is not None and at > view.since]


def _pull_url(view: GateView, pull: dict) -> str:
    return f"https://github.com/{view.repo}/pull/{pull_number(pull)}"


def _placed(
    kind: str, item: dict, at: datetime, text: str, files: list[str | None]
) -> list[Signal]:
    return [
        Signal(
            kind=kind,
            url=str(item["url"]),
            author=str(item["author"]),
            at=at,
            text=text,
            file=file,
            counts=file is not None,
        )
        for file in files
    ]


def review_findings(client: ReadClient, view: GateView) -> list[Signal]:
    """The review bot's comment on each pull request merged since the watermark.

    Only a review that listed findings or ended `concerns` or `block`. A cited
    instruction file wins (its risk reasons, which name the changed paths, do
    not cite); else it counts for the review prompt.
    """
    signals = []
    for pull, merged in _merged_since(view):
        flagged = bool(label_names(pull) & FINDING_VERDICTS)
        for item in view.comments(client, pull_number(pull)):
            body = item_body(item)
            if not is_sticky_comment(comment_entry(item)):
                continue
            if not (flagged or "**Findings**" in body):
                continue
            files = attribute(_RISK_REASONS.sub("", body), view.candidates, (REVIEW_PROMPT,))
            source = {
                "url": item.get("html_url") or _pull_url(view, pull),
                "author": author_login(item),
            }
            signals.extend(_placed("review finding", source, merged, body, files))
    return signals


def rework_markers(client: ReadClient, view: GateView) -> list[Signal]:
    """Each Rework round on a pull request merged since the watermark.

    One signal per well-formed round marker by the workflow bot (a round
    posted twice counts once). A cited instruction file wins; else it counts
    for the review prompt, whose findings the round had to fix.
    """
    signals = []
    for pull, merged in _merged_since(view):
        seen: set[tuple[object, object]] = set()
        for item in view.comments(client, pull_number(pull)):
            reads = read_markers(REWORK_ROUND, [comment_entry(item)])
            rounds = {(m["round"], m["head"]) for read in reads for m in read.markers} - seen
            if not rounds:
                continue
            seen |= rounds
            body = item_body(item)
            files = attribute(body, view.candidates, (REVIEW_PROMPT,))
            source = {
                "url": item.get("html_url") or _pull_url(view, pull),
                "author": author_login(item),
            }
            signals.extend(_placed("Rework round", source, merged, body, files))
    return signals


def _maintainer_commit(entry: dict, maintainer: str) -> bool:
    """A commit GitHub links to the maintainer's account, not a merge of another branch."""
    login = json_object(entry.get("author")).get("login")
    parents = entry.get("parents")
    return (
        isinstance(login, str)
        and login.lower() == maintainer.lower()
        and isinstance(parents, list)
        and len(parents) == 1
    )


def maintainer_commits(client: ReadClient, view: GateView) -> list[Signal]:
    """The maintainer's own commits on `agent/*` pull requests merged since the watermark.

    The maintainer is the repository's owner. A cited instruction file wins;
    else a commit on `agent/issue-*` counts for AGENTS.md and the
    implementer's runbook, one on any other agent branch is context only.
    """
    maintainer = view.repo.split("/", 1)[0]
    signals = []
    for pull, merged in _merged_since(view):
        if not own_branch(pull, view.repo, AGENT_NAMESPACE):
            continue
        by_task = IMPLEMENTER_FILES if own_branch(pull, view.repo, AGENT_BRANCH_PREFIX) else ()
        path = f"/repos/{view.repo}/pulls/{pull_number(pull)}/commits"
        for entry in paginate(client, path):
            if not _maintainer_commit(entry, maintainer):
                continue
            message = json_object(entry.get("commit")).get("message")
            text = message if isinstance(message, str) else ""
            files = attribute(text, view.candidates, by_task)
            source = {"url": entry.get("html_url") or _pull_url(view, pull), "author": maintainer}
            signals.extend(_placed("maintainer commit", source, merged, text, files))
    return signals


def _closing_comment(
    client: ReadClient, view: GateView, number: int, closed: datetime
) -> dict | None:
    """The last comment by a person with write access at or before the close, else None.

    Bots (the review bot, the Claude App) never speak for the maintainer here.
    """
    before = [
        item
        for item in view.comments(client, number)
        if human_trusted(item)
        and item_body(item).strip()
        and timestamp(item.get("created_at"), "comment time") <= closed
    ]
    return before[-1] if before else None


def _rejection_text(pull: dict, closing: dict | None) -> str:
    proposal = (
        item_body(pull) if trusted(pull) else "(proposal text by an untrusted author left out)"
    )
    if closing is None:
        return f"Proposal:\n\n{proposal}\n\nClosed without a comment."
    by = author_login(closing) or ""
    return f"Proposal:\n\n{proposal}\n\nClosing comment by @{by}:\n\n{item_body(closing)}"


def rejected_proposals(client: ReadClient, view: GateView) -> list[Signal]:
    """Closed, unmerged Consolidation pull requests of the last 90 days, per file they changed.

    Every one reaches the context, so a rejected change is not proposed again
    without new evidence. The maintainer's closing comment (the last comment by
    a person with write access, not a bot, at or before the close) is an
    override signal: it counts for the file when the pull request closed after
    the watermark.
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
        closing = _closing_comment(client, view, number, closed)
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


def triage_overrides(client: ReadClient, view: GateView) -> list[Signal]:
    """People replacing a state label the issue triage set, since the watermark.

    A cited instruction file in the overrider's trusted comments wins; else it
    counts for the triage prompt. Label changes by bots alone are no override.
    """
    time = partial(timestamp, what="event or comment time")
    signals = []
    for found in issue_overrides(client, view.repo, view.since, time):
        said = [item_body(item) for item in found.comments if trusted(item)]
        files = attribute("\n".join(said), view.candidates, (TRIAGE_PROMPT,))
        source = {"url": found.url, "author": found.override.login}
        text = "\n\n".join([found.override.describe(), *said])
        signals.extend(_placed("triage override", source, found.override.at, text, files))
    return signals


# The sources the gate asks for signals; see the module docstring for how they count.
SIGNAL_SOURCES: tuple[SignalSource, ...] = (
    merged_retro_pulls,
    review_findings,
    rework_markers,
    maintainer_commits,
    triage_overrides,
    rejected_proposals,
)


def collect_signals(
    client: ReadClient, view: GateView, sources: Sequence[SignalSource]
) -> list[Signal]:
    return [signal for source in sources for signal in source(client, view)]
