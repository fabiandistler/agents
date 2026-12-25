"""Plan the publish actions for one reviewed pull request.

The planner is model-free. It reads the risk decision produced by
``pr_risk.py`` and the review artifact produced by ``pr_review.py``, re-runs the
risk policy on a fresh context, and emits the exact list of actions it would
take: label changes, a ``COMMENT`` review, a sticky comment (``pr_comment.py``),
a reviewer request (or an assignment when the maintainer authored the pull request), an
auto-merge enable or disable (``pr_auto_merge.py``) and, last, the
`pr-review/verdict` commit status on the assessed head (``pr_verdict_status.py``).
Nothing here writes to GitHub; the plan is the whole output.
"""

from __future__ import annotations

import pr_auto_merge
import pr_card_record
import pr_comment
import pr_context
import pr_inline_findings
import pr_risk
import pr_skip
import pr_turn
import pr_verdict_status
from pr_actions import MAINTAINER_LOGIN
from pr_labels import AUTO_MERGE_BOT, HUMAN_RELEASED, NEEDS_REVIEW, RISK_PREFIX, VERDICT_PREFIX
from pr_review_response import REVIEW_STATUSES, VERDICTS

SCHEMA_VERSION = 1
# The pull request event actions that start the hold: a push, and a label
# (the workflow runs it only for do-not-merge).
PUSH_EVENT = "synchronize"
HOLD_EVENTS = (PUSH_EVENT, "labeled")


class ArtifactError(ValueError):
    """A file could not be read, or an artifact has the wrong shape."""


# --- Validation --------------------------------------------------------------


def _require_mapping(value: object, name: str) -> dict:
    if not isinstance(value, dict):
        raise ArtifactError(f"{name} is not a JSON object")
    if value.get("schema_version", SCHEMA_VERSION) != SCHEMA_VERSION:
        raise ArtifactError(f"{name} has an unsupported schema_version")
    return value


# What even an aborted plan carries: the plan names the pull request it is for.
_PLAN_IDENTITY_FIELDS = ("repo", "number", "head_sha")


def _context_error(findings: list[pr_context.Finding]) -> ArtifactError:
    return ArtifactError(pr_context.describe_findings(findings))


def _validate_context_identity(context: object) -> dict:
    """The first check: a context object that identifies its pull request.

    Run before the closed-pull-request abort, which must not depend on the
    rest of the record being well-formed.
    """
    if not isinstance(context, dict):
        raise ArtifactError("context is not a JSON object")
    identity = [
        finding
        for finding in pr_context.check_context(context)
        if finding.path and finding.path[0] in _PLAN_IDENTITY_FIELDS
    ]
    if identity:
        raise _context_error(identity)
    return context


def _validate_context_shape(context: dict) -> None:
    """The full check, for a pull request the plan acts on.

    An unreadable label list could hide do-not-merge, so nothing in the shape
    is skipped.
    """
    findings = pr_context.check_context(context)
    if findings:
        raise _context_error(findings)


def validate_assessment(assessment: object) -> dict:
    assessment = _require_mapping(assessment, "assessment")
    head_sha = assessment.get("head_sha")
    if not isinstance(head_sha, str) or not head_sha:
        raise ArtifactError("assessment is missing head_sha")
    if assessment.get("risk") not in pr_risk.RISK_ORDER:
        raise ArtifactError("assessment risk must be low, medium or high")
    return assessment


def _is_path_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(path, str) for path in value)


def _validate_omissions(omissions: object) -> None:
    """The optional record of what the review model was not shown."""
    if not isinstance(omissions, dict):
        raise ArtifactError("review omissions must be an object")
    for field in ("diff_cut", "diff_markup_removed"):
        if not isinstance(omissions.get(field, False), bool):
            raise ArtifactError(f"review omissions {field} must be a boolean")
    if not isinstance(omissions.get("diff_last_full_file"), (str, type(None))):
        raise ArtifactError("review omissions diff_last_full_file must be a string or null")
    for field in ("diff_files_not_in_full", "base_content_missing"):
        if not _is_path_list(omissions.get(field, [])):
            raise ArtifactError(f"review omissions {field} must be a list of strings")


def validate_review(review: object) -> dict:
    review = _require_mapping(review, "review")
    status = review.get("status")
    if status not in REVIEW_STATUSES:
        raise ArtifactError("review status must be ok, unavailable or skipped")
    head_sha = review.get("head_sha")
    if head_sha is not None and (not isinstance(head_sha, str) or not head_sha):
        raise ArtifactError("review head_sha must be a non-empty string or null")
    if status == "ok":
        if review.get("risk") not in pr_risk.RISK_ORDER:
            raise ArtifactError("review risk must be low, medium or high")
        if review.get("verdict") not in VERDICTS:
            raise ArtifactError("review verdict must be pass, concerns or block")
    if not isinstance(review.get("partial", False), bool):
        raise ArtifactError("review partial must be a boolean")
    _validate_omissions(review.get("omissions", {}))
    findings = review.get("findings", [])
    if not isinstance(findings, list) or not all(isinstance(item, dict) for item in findings):
        raise ArtifactError("review findings must be a list of objects")
    for field in ("summary", "raw"):
        if not isinstance(review.get(field), (str, type(None))):
            raise ArtifactError(f"review {field} must be a string or null")
    _validate_provider_status(review.get("provider_status"))
    return review if review.get("card") is None else {**review, "card": _validated_card(review)}


def _validated_card(review: dict) -> dict:
    """The optional reading card, its texts made safe again: the artifact is untrusted."""
    if review["status"] != "ok" or not isinstance(review["card"], dict):
        raise ArtifactError("review card must be an object in a review with status ok")
    card, findings = pr_card_record.parse_card(review["card"])
    if findings:
        raise ArtifactError(f"review {pr_context.describe_findings(findings)}")
    return card


def _validate_provider_status(status: object) -> None:
    """The optional HTTP status of the failed provider call behind an unavailable review."""
    if status is not None and (not isinstance(status, int) or isinstance(status, bool)):
        raise ArtifactError("review provider_status must be an integer or null")


# --- Decisions ---------------------------------------------------------------


def _effective_risk(context: dict, review: dict) -> tuple[str, dict]:
    policy = pr_risk.classify_pull_request(context)
    if review["status"] != "ok":
        return policy["risk"], policy
    return pr_risk.raise_risk(policy["risk"], review["risk"]), policy


def _verdict_label(review: dict) -> str | None:
    if review["status"] == "ok":
        return f"{VERDICT_PREFIX}{review['verdict']}"
    if review["status"] == "unavailable":
        return f"{VERDICT_PREFIX}unavailable"
    return None


def _plan_labels(
    context: dict,
    risk: str,
    review: dict,
    auto_merge_state: str,
    turn: pr_turn.Turn,
) -> tuple[list[str], list[str]]:
    existing = context["labels"]
    add: list[str] = []
    remove: list[str] = []

    desired_risk = f"{RISK_PREFIX}{risk}"
    if desired_risk not in existing:
        add.append(desired_risk)
    remove.extend(
        label for label in existing if label.startswith(RISK_PREFIX) and label != desired_risk
    )

    desired_verdict = _verdict_label(review)
    if desired_verdict is None:
        remove.extend(label for label in existing if label.startswith(VERDICT_PREFIX))
    else:
        if desired_verdict not in existing:
            add.append(desired_verdict)
        remove.extend(
            label
            for label in existing
            if label.startswith(VERDICT_PREFIX) and label != desired_verdict
        )

    if turn.whose == pr_turn.READ:
        if NEEDS_REVIEW not in existing:
            add.append(NEEDS_REVIEW)
    elif NEEDS_REVIEW in existing:
        remove.append(NEEDS_REVIEW)

    # The bot's label goes on here, before the enable; it comes off after the
    # disable, in a later action of its own (_bot_label_removal).
    if auto_merge_state in pr_auto_merge.BOT_STATES and AUTO_MERGE_BOT not in existing:
        add.append(AUTO_MERGE_BOT)

    return add, remove


def _bot_label_removal(context: dict, auto_merge_state: str) -> dict | None:
    """The action that takes ``auto-merge:bot`` off, placed after the disable.

    The label is how the bot knows an auto-merge is its own. A write that fails
    half-way may leave the label without an auto-merge, which the next run
    clears, but never an armed auto-merge without the label, which every later
    run would leave alone as a human's.
    """
    if auto_merge_state in pr_auto_merge.BOT_STATES or AUTO_MERGE_BOT not in context["labels"]:
        return None
    return {"kind": "set_labels", "add": [], "remove": [AUTO_MERGE_BOT]}


def _reviewer_action(context: dict, turn: pr_turn.Turn) -> dict | None:
    if turn.whose not in (pr_turn.READ, pr_turn.CLICK):
        return None
    # GitHub refuses a review request to the author.
    if context.get("author") == MAINTAINER_LOGIN:
        return {"kind": "assign", "login": MAINTAINER_LOGIN}
    return {"kind": "request_reviewer", "login": MAINTAINER_LOGIN}


# --- Plan --------------------------------------------------------------------


def _plan(
    context: dict,
    status: str,
    abort_reason: str | None,
    actions: list[dict],
    decision: dict,
) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "repo": context["repo"],
        "number": context["number"],
        "head_sha": context["head_sha"],
        "status": status,
        "abort_reason": abort_reason,
        "decision": decision,
        "actions": actions,
    }


def _decision(risk: str, review: dict, auto_merge: str, verdict_status: str) -> dict:
    return {
        "risk": risk,
        "review_status": review["status"],
        "verdict": review.get("verdict") if review["status"] == "ok" else None,
        "auto_merge": auto_merge,
        "verdict_status": verdict_status,
    }


def _aborted_decision(review: dict) -> dict:
    return {
        "risk": None,
        "review_status": review["status"],
        "verdict": None,
        "auto_merge": "off",
        "verdict_status": None,
    }


def _is_stale(assessment: dict, review: dict, head_sha: str) -> bool:
    if assessment["head_sha"] != head_sha:
        return True
    return review["head_sha"] is not None and review["head_sha"] != head_sha


def plan_publish(
    context: dict,
    assessment: dict,
    review: dict,
    auto_merge: bool | str | None = False,
    auto_merge_refused: bool = False,
    status_url: str | None = None,
    skip_prefixes: tuple[str, ...] = (),
    dispatched: bool = False,
) -> dict:
    """Return the planned actions for one pull request; never writes.

    ``auto_merge`` is the repository variable: ``True`` or the string
    ``"true"`` enables auto-merge planning for low risk, ``"medium"`` also for
    the medium tier (ADR-0038); any other value, ``None`` (unset) too, keeps it off.
    ``auto_merge_refused`` replans after GitHub refused to arm auto-merge on an
    already mergeable pull request or one with a failing check (decision D); a
    review marked ``inline_failed`` then keeps the sticky listing every finding.
    ``status_url`` is the run the verdict status links to. The status comes
    last: after the labels and the comment that publish the verdict, and after
    the auto-merge decision. A head branch that starts with one of ``skip_prefixes`` aborts with
    ``head_skipped``: another process reviews it (``pr_skip.py``).
    A context whose ``human_released`` is true carries the maintainer's
    release (``pr_release.py``); it turns a gated verdict status green.
    ``dispatched`` marks a review by a `workflow_dispatch` run (``pr_turn.turn_of``).
    """
    context = _validate_context_identity(context)
    assessment = validate_assessment(assessment)
    review = validate_review(review)

    if context.get("state") == "closed":
        return _plan(context, "aborted", "pull_request_closed", [], _aborted_decision(review))
    _validate_context_shape(context)

    if pr_skip.head_skipped(context, skip_prefixes):
        return _plan(context, "aborted", pr_skip.ABORT_REASON, [], _aborted_decision(review))

    if _is_stale(assessment, review, context["head_sha"]):
        return _plan(
            context,
            "aborted",
            "head_sha_changed",
            [],
            _aborted_decision(review),
        )

    risk, policy = _effective_risk(context, review)
    auto_merge_state, auto_merge_action = pr_auto_merge.plan_auto_merge(
        context, risk, review, auto_merge, auto_merge_refused
    )
    turn = pr_turn.turn_of(context, review, auto_merge_state, dispatched)
    add, remove = _plan_labels(context, risk, review, auto_merge_state, turn)

    actions: list[dict] = []
    if add or remove:
        actions.append({"kind": "set_labels", "add": add, "remove": remove})
    inline, placed, unplaced = pr_inline_findings.place_findings(context, review)
    if review.get("inline_failed"):
        inline, placed, unplaced = [], [], review.get("findings") or []
    # A refused enable replans after this run posted it; a re-run finds it on the head.
    post_inline = (
        bool(inline) and not auto_merge_refused and not context["reviews"]["inline_review_on_head"]
    )
    if post_inline:
        actions.append({"kind": "post_inline_review", "comments": inline})
    sticky_review = {**review, "findings": unplaced, "inline_findings": placed}
    comment = pr_comment.comment_action(
        context,
        risk,
        policy,
        sticky_review,
        auto_merge_state,
        turn.line,
        fallback_review=review if post_inline else None,
    )
    if comment is not None:
        actions.append(comment)
    reviewer = _reviewer_action(context, turn)
    if reviewer is not None:
        actions.append(reviewer)
    if auto_merge_action is not None:
        actions.append(auto_merge_action)
    bot_label_removal = _bot_label_removal(context, auto_merge_state)
    if bot_label_removal is not None:
        actions.append(bot_label_removal)
    status = pr_verdict_status.status_action(
        context, review, policy["reach"], context.get("human_released") is True, status_url
    )
    actions.append(status)
    return _plan(
        context,
        "planned",
        None,
        actions,
        _decision(risk, review, auto_merge_state, status["state"]),
    )


def plan_hold(context: dict, event: str, skip_prefixes: tuple[str, ...] = ()) -> dict:
    """Return the review-free hold plan for one pull request; never writes.

    ``event`` is the pull request event action that started the hold, one of
    ``HOLD_EVENTS``. On a push (``synchronize``) the plan also takes every
    ``review:*`` label off: the verdict describes an older head until publish
    labels the new one. It takes ``human:released`` off too: a release covers
    the head the maintainer read, not the next one (issue #1199).
    ``skip_prefixes`` aborts it as in ``plan_publish``.
    """
    if event not in HOLD_EVENTS:
        raise ValueError(f"event must be one of {', '.join(HOLD_EVENTS)}")
    context = _validate_context_identity(context)
    decision = {"risk": None, "review_status": None, "verdict": None, "auto_merge": "off"}
    if context.get("state") == "closed":
        return _plan(context, "aborted", "pull_request_closed", [], decision)
    _validate_context_shape(context)
    if pr_skip.head_skipped(context, skip_prefixes):
        return _plan(context, "aborted", pr_skip.ABORT_REASON, [], decision)

    state, action = pr_auto_merge.plan_hold(context)
    # The verdict removal comes last, so a failed label write cannot keep the
    # disable from running.
    planned_actions = (
        action,
        _bot_label_removal(context, state),
        _stale_verdict_removal(context) if event == PUSH_EVENT else None,
    )
    actions = [planned for planned in planned_actions if planned is not None]
    return _plan(context, "planned", None, actions, {**decision, "auto_merge": state})


def plan_release(context: dict, verdict_status: dict | None, status_url: str | None = None) -> dict:
    """Return the review-free re-evaluation of the review gate; never writes.

    The workflow runs it when a person adds ``human:released`` (ADR-0032).
    ``verdict_status`` is the head's current ``pr-review/verdict`` status, the
    verdict source (``pr_verdict_status.gated_verdict``). Only a gated head
    with the maintainer's release for it (``human_released``) gets an action:
    the status publish would set from the same reach, verdict and release. A
    head without a status (its review still runs, and that publish reads the
    release itself), any other status, or no valid release aborts without one.
    The plan never holds a label, comment or auto-merge action.
    """
    context = _validate_context_identity(context)
    # Only the status is decided here; risk, review and auto-merge are publish's.
    decision: dict = {"verdict": None, "verdict_status": None}
    if context.get("state") == "closed":
        return _plan(context, "aborted", "pull_request_closed", [], decision)
    _validate_context_shape(context)
    verdict = pr_verdict_status.gated_verdict(verdict_status)
    if verdict is None:
        reason = "no_verdict_status" if verdict_status is None else "not_gated"
        return _plan(context, "aborted", reason, [], decision)
    decision["verdict"] = verdict
    if context["human_released"] is not True:
        return _plan(context, "aborted", "not_released", [], decision)
    reach = pr_risk.classify_pull_request(context)["reach"]
    review = {"status": "ok", "verdict": verdict}
    status = pr_verdict_status.status_action(context, review, reach, True, status_url)
    return _plan(
        context, "planned", None, [status], {**decision, "verdict_status": status["state"]}
    )


def _stale_verdict_removal(context: dict) -> dict | None:
    stale = [
        label
        for label in context["labels"]
        if label.startswith(VERDICT_PREFIX) or label == HUMAN_RELEASED
    ]
    if not stale:
        return None
    return {"kind": "set_labels", "add": [], "remove": stale}
