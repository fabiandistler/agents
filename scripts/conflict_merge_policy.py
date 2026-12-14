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
"""

from __future__ import annotations

from dataclasses import dataclass

from factory_handoff import is_conflict_merge_branch
from pr_labels import DO_NOT_MERGE

FIX = "fix"
SKIP = "skip"

# Seconds to wait before each re-read of the candidates still `null`: five
# re-reads with growing waits, two minutes in all.
REREAD_WAITS = (5, 10, 20, 35, 50)

CONFLICT_STATE = "dirty"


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
