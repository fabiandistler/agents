"""The Conflict merge task's plan rules, free of I/O (spec #1461, ADR-0040).

After a push to main, the task merges main into each open bot pull request
that GitHub reports as conflicted. ``scope_skip`` says why a listed pull
request is out of scope, or None: the task takes only an open, non-draft pull
request into the default branch, from a branch of the same repository under
`agent/`, `maintenance/` or `claude/` with a safe-character name, and without
`do-not-merge`.

GitHub computes ``mergeable`` lazily: the single pull request endpoint answers
``null`` until a background job is done. The gate reads every candidate once,
which starts those jobs, then re-reads the ones still ``null`` after each wait
in ``REREAD_WAITS``. ``mergeability`` turns one read into a conflict, no
conflict, or still unknown; only ``mergeable: false`` with
``mergeable_state: dirty`` is a conflict. A pull request still unknown after
the last read is skipped, and the next push to main reads it again.

A conflicted pull request is still skipped by ``live_skip`` when a person
or another run may be working on it, or when it already had its try: a
`claude/` head commit younger than ``SESSION_QUIET`` (a live session), an
`agent/` head with a Rework round younger than ``REWORK_FRESH`` or a waiting
Rework queue marker, a try marker for this main commit, or a hand-off marker
for the live head. Only markers the workflow bot wrote count. ``cap`` keeps at
most ``MAX_FIXES`` fixes, lowest number first; the rest wait for the next main
commit, which gets them without a try marker of this one.

``try_comment`` and ``resolution_comment`` are the task's comment texts;
``is_resolution_note`` says which notes the latter takes. ``merge_message``
and ``MERGE_IDENTITY`` are the pushed merge commit's message and identity.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from factory_handoff import (
    AGENT_NAMESPACE,
    CONFLICT_MERGE_HANDOFF,
    CONFLICT_MERGE_TRY,
    REWORK_ROUND,
    WORKFLOW_BOT_LOGIN,
    format_marker,
    is_conflict_merge_branch,
    read_markers,
)
from pr_labels import DO_NOT_MERGE
from pr_review_sanitize import neutralize_html_comments
from rework_policy import waiting

FIX = "fix"
SKIP = "skip"

# Seconds to wait before each re-read of the candidates still `null`: five
# re-reads with growing waits, two minutes in all.
REREAD_WAITS = (5, 10, 20, 35, 50)

CONFLICT_STATE = "dirty"

# A live session may still push to a `claude/` branch this soon after its head commit.
SESSION_PREFIX = "claude/"
SESSION_QUIET = timedelta(minutes=60)
# Rework's model job times out after 60 minutes (factory-rework.yml), so a
# round marker this young may name a run that still pushes.
REWORK_FRESH = timedelta(minutes=75)
MAX_FIXES = 3
# A resolution note is one line of the comment after the push; longer notes
# could make GitHub refuse that comment once the commit is already pushed.
MAX_NOTE_CHARS = 300
# The pushed merge commit's author and committer: the workflow bot, as the
# release-pr skill's tagger (skills/release-pr/scripts/release_publish.py, BOT).
MERGE_IDENTITY = (WORKFLOW_BOT_LOGIN, f"41898282+{WORKFLOW_BOT_LOGIN}@users.noreply.github.com")


@dataclass(frozen=True)
class PlanEntry:
    """One open pull request and what the task does with it."""

    number: int
    decision: str
    reason: str

    def as_json(self) -> dict:
        return {"number": self.number, "decision": self.decision, "reason": self.reason}


def _field(item: dict, name: str) -> dict:
    value = item.get(name)
    return value if isinstance(value, dict) else {}


def _has_label(item: dict, name: str) -> bool:
    labels = item.get("labels")
    return isinstance(labels, list) and any(
        isinstance(label, dict) and label.get("name") == name for label in labels
    )


def scope_skip(pull: dict, repo: str, default_branch: str) -> str | None:
    """Why the pull request is out of the task's scope, or None when it is a candidate.

    ``pull`` is a REST pull request payload, from the list or the single endpoint.
    """
    head = _field(pull, "head")
    head_repo = _field(head, "repo").get("full_name")
    if pull.get("state") != "open":
        return "the pull request is not open"
    if pull.get("draft") is not False:
        return "the pull request is a draft"
    if not isinstance(head_repo, str) or head_repo.lower() != repo.lower():
        return "the head branch lives in another repository"
    if _field(pull, "base").get("ref") != default_branch:
        return "the pull request does not target the default branch"
    if not is_conflict_merge_branch(head.get("ref")):
        return "the head branch is not agent/, maintenance/ or claude/ with a safe name"
    if _has_label(pull, DO_NOT_MERGE):
        return "the pull request carries do-not-merge"
    return None


def mergeability(pull: dict) -> PlanEntry | None:
    """The decision one read of the single pull request endpoint gives, or None while unknown."""
    number = pull["number"]
    mergeable = pull.get("mergeable")
    if mergeable is None:
        return None
    if mergeable is False and pull.get("mergeable_state") == CONFLICT_STATE:
        return PlanEntry(number, FIX, "GitHub reports a merge conflict")
    return PlanEntry(number, SKIP, "GitHub reports no merge conflict")


def unknown(number: int) -> PlanEntry:
    """The skip of a pull request whose mergeability stayed unknown after the last read."""
    return PlanEntry(number, SKIP, "GitHub's mergeability stayed unknown")


def _marker_fields(kind, comments: Sequence[dict]) -> list[tuple[dict, dict]]:
    return [
        (dict(read.entry), marker)
        for read in read_markers(kind, comments)
        for marker in read.markers
    ]


def handed_off(comments: Sequence[dict], head_sha: str) -> bool:
    """Whether a bot hand-off marker names ``head_sha``: a person owns that head."""
    return any(
        marker["head"] == head_sha for _, marker in _marker_fields(CONFLICT_MERGE_HANDOFF, comments)
    )


def live_skip(
    branch: str,
    head_sha: str,
    main_sha: str,
    comments: Sequence[dict],
    *,
    now: datetime,
    head_committed: datetime | None,
) -> str | None:
    """Why a conflicted pull request gets no try now, or None when it gets one.

    ``comments`` are ``pr_github.comment_entry`` mappings with a parsed
    ``created_at``; ``head_committed`` is the head commit's committer date,
    needed only for a `claude/` branch.
    """
    if handed_off(comments, head_sha):
        return "a conflict merge hand-off names the live head"
    if any(
        marker["main"] == main_sha for _, marker in _marker_fields(CONFLICT_MERGE_TRY, comments)
    ):
        return "this main commit already had its try"
    if branch.startswith(SESSION_PREFIX):
        if head_committed is None:
            raise ValueError("a claude/ branch needs its head commit's committer date")
        if now - head_committed < SESSION_QUIET:
            return "the head commit is under 60 minutes old; a session may still work on it"
    if branch.startswith(AGENT_NAMESPACE):
        if any(
            marker["head"] == head_sha and now - entry["created_at"] < REWORK_FRESH
            for entry, marker in _marker_fields(REWORK_ROUND, comments)
        ):
            return "a Rework round for the live head may still be running"
        if waiting(list(comments), head_sha) is not None:
            return "a Rework run for the live head is queued"
    return None


def cap(entries: Sequence[PlanEntry]) -> list[PlanEntry]:
    """``entries`` by number, with every fix after the first ``MAX_FIXES`` turned into a skip."""
    capped: list[PlanEntry] = []
    fixes = 0
    for entry in sorted(entries, key=lambda item: item.number):
        if entry.decision == FIX:
            fixes += 1
            if fixes > MAX_FIXES:
                entry = replace(
                    entry, decision=SKIP, reason="the cap of 3 fixes per main commit is reached"
                )
        capped.append(entry)
    return capped


def try_comment(main_sha: str, head_sha: str) -> str:
    """The comment that spends this pull request's try for ``main_sha``."""
    return f"""\
{format_marker(CONFLICT_MERGE_TRY, main=main_sha, head=head_sha)}
> *This was generated by AI.*

Conflict merge tries to merge main commit `{main_sha[:7]}` into commit \
`{head_sha[:7]}`: one run resolves the conflicted files and pushes a merge \
commit only if the checks pass. This is the one try for that main commit.
"""


def handoff_comment(head_sha: str, main_sha: str, outcome: str, run_url: str) -> str:
    """The hand-off for ``head_sha``: a person resolves it; a new head re-arms the task."""
    return f"""\
{format_marker(CONFLICT_MERGE_HANDOFF, head=head_sha)}
> *This was generated by AI.*

Conflict merge could not merge main commit `{main_sha[:7]}` into commit \
`{head_sha[:7]}` and pushed nothing: the outcome is `{outcome}` ([run]({run_url})). \
Please resolve the conflict yourself. Conflict merge tries this pull request \
again only after its head changes.
"""


def is_resolution_note(note: object) -> bool:
    """Whether ``note`` fits ``resolution_comment``: one line, no HTML comment delimiter.

    The workflow bot posts the note, and other factory tasks act on any marker
    in a bot comment.
    """
    return (
        isinstance(note, str)
        and bool(note.strip())
        and len(note) <= MAX_NOTE_CHARS
        and note.splitlines() == [note]
        and neutralize_html_comments(note) == note
    )


def merge_message(main_sha: str, branch: str) -> str:
    """The pushed merge commit's message, in git's wording for a merged commit."""
    return f"Merge commit '{main_sha[:7]}' into {branch}"


def resolution_comment(main_sha: str, commit: str, notes: dict[str, str]) -> str:
    """The comment after the push of ``commit``: one line per conflicted path.

    A path is a file name of the repository, so the lines' HTML comment
    delimiters are neutralized: no line can hold a marker.
    """
    lines = "\n".join(f"- `{path}`: {note}" for path, note in sorted(notes.items()))
    return f"""\
> *This was generated by AI.*

Conflict merge merged main commit `{main_sha[:7]}` into this branch as \
`{commit[:7]}`. How each conflicted file was resolved:

{neutralize_html_comments(lines)}
"""
