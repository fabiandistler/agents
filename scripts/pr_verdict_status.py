"""Plan the `pr-review/verdict` commit status for one reviewed head.

The status lets the ruleset make a merge wait for the review. Any verdict turns
it green (ADR-0011 decision A, amended 2026-11-11), with one exception, the
review gate (issue #1199): a `concerns` or `block` verdict on a pull request
that changes a reach path (``pr_risk.REACH_PATHS``) is red until the
maintainer adds ``human:released`` (``pr_release.py``). It is set on the head
SHA the plan assessed, so a new push starts with no status on the new head,
which a required check reads as "Waiting for status to be reported". The
planner is model-free and never writes; ``pr_actions.py`` resolves the action
and ``pr_apply.py`` sends it.
"""

from __future__ import annotations

from pr_labels import HUMAN_RELEASED

# The context the ruleset requires; the writer refuses any other, so the
# publish job's statuses scope can never touch `checks` or another check.
CONTEXT = "pr-review/verdict"
# The states this pipeline sets. `failure` is the gate only: every other
# verdict is advisory and must not read as a failed check.
STATES = ("success", "pending", "error", "failure")
# Every `failure` description starts with this; the writer refuses `failure`
# without it, so no other action can turn the status red.
GATE_PREFIX = "Gated: "
# One short line, so the merge box shows it whole.
MAX_DESCRIPTION = 140

UNAVAILABLE = "No verdict: the review was unavailable. Re-run pr-review for this head."
DRAFT = "Draft: the review runs when the pull request is marked ready."
FORK = "Fork: never reviewed by the model; the maintainer reviews it."

# The verdicts that stop a pull request which changes a reach path.
GATED_VERDICTS = ("concerns", "block")


def _verdict_description(review: dict) -> str:
    partial = " (partial review)" if review.get("partial") is True else ""
    return f"Verdict: {review['verdict']}{partial}. Advisory; read the review comment."


def _gate_head(verdict: str) -> str:
    return f"{GATE_PREFIX}verdict {verdict} on a reach path."


def _gate_description(review: dict, released: bool) -> str:
    verdict = review["verdict"]
    if released:
        return f"Verdict: {verdict} on a reach path. Released by the maintainer ({HUMAN_RELEASED})."
    return (
        f"{_gate_head(verdict)} "
        f"Read the review comment; the maintainer's {HUMAN_RELEASED} label releases it."
    )


def gated_verdict(status: dict | None) -> str | None:
    """The verdict a gated ``failure`` status holds; None for no status or any other.

    ``status`` is the head's current status of this context, as GitHub lists
    it. Publish set it on that very commit, so the release job reads the
    verdict of the head's last review here without running one (ADR-0032).
    """
    if not isinstance(status, dict) or status.get("state") != "failure":
        return None
    description = str(status.get("description"))
    return next((v for v in GATED_VERDICTS if description.startswith(_gate_head(v))), None)


def status_for(context: dict, review: dict, reach: bool, released: bool) -> tuple[str, str]:
    """Return the state and description for the head the review covered.

    A ``concerns`` or ``block`` verdict on a change with ``reach`` fails
    unless ``released`` (the maintainer's ``human:released``); any other
    verdict is green. An unavailable review is an error: nothing will
    follow on its own, so it waits for a re-run. A draft stays pending until
    the ``ready_for_review`` run reviews it. A fork is never reviewed by the
    model, so its skipped review is final and green; a push to it starts a
    new head without a status.
    """
    if review["status"] == "ok":
        if reach and review["verdict"] in GATED_VERDICTS:
            return ("success" if released else "failure"), _gate_description(review, released)
        return "success", _verdict_description(review)
    if review["status"] == "unavailable":
        return "error", UNAVAILABLE
    if context.get("fork") is True and context.get("draft") is not True:
        return "success", FORK
    return "pending", DRAFT


def status_action(
    context: dict,
    review: dict,
    reach: bool,
    released: bool,
    target_url: str | None = None,
) -> dict:
    """Return the ``set_status`` action pinned to the context's head SHA."""
    state, description = status_for(context, review, reach, released)
    return {
        "kind": "set_status",
        "sha": context["head_sha"],
        "context": CONTEXT,
        "state": state,
        "description": description,
        "target_url": target_url,
    }
