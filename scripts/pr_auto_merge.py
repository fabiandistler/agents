"""Decide whether the review bot enables or disables native auto-merge.

Auto-merge is the one narrow exception to "only the human merges": behind the
repository variable, for a pull request whose review passed, whose reading card
is in lane `Durch` and whose changed files are all free to merge without a click
(``self_merge_paths.py``, ADR-0044). The risk label decides no merge. The
``auto-merge:bot`` label marks an auto-merge the bot enabled itself.
"""

from __future__ import annotations

import enum

from factory_handoff import CONSOLIDATION_BRANCH_PREFIX
from pr_card_record import THROUGH
from pr_labels import AUTO_MERGE_BOT, DO_NOT_MERGE
from self_merge_paths import may_merge_itself

# The enablePullRequestAutoMerge mutation has no field for deleting the branch, and
# GitHub skips the repository setting `delete_branch_on_merge` after such a merge
# (docs/agents/pr-review-auto-merge.md, "After a bot merge").
AUTO_MERGE_METHOD = "merge"


GATES_HOLD = "hold"
GATES_UNKNOWN = "unknown"
GATES_FAIL = "fail"

# The auto-merge states a plan reports; the bot's label belongs to the first two.
BOT_STATES = ("enabled", "kept")
# The states in which the pull request merges by itself; `human` armed it without the bot.
ARMED_STATES = (*BOT_STATES, "human")

# The values of the repository variable that switch auto-merge on. They mean the same: `medium`
# named a wider tier (ADR-0038), and repositories still set it.
SWITCHED_ON = ("true", "medium")


class AutoMergeOutcome(str, enum.Enum):
    """What the writer reports for an auto-merge enable.

    ``REFUSED`` is also the plan state that waits for a human merge after a
    refusal (decision D). The results JSON carries the outcome as the
    ``armed`` key: true, false, or absent for a failure.
    """

    ARMED = "armed"
    REFUSED = "refused"
    FAILED = "failed"

    def result_fields(self) -> dict[str, object]:
        """The keys this outcome adds to the writer's result."""
        if self is AutoMergeOutcome.FAILED:
            return {}
        return {"armed": self is AutoMergeOutcome.ARMED}

    @classmethod
    def of(cls, result: dict) -> AutoMergeOutcome | None:
        """The outcome an enable's result reports; None for any other result."""
        if result.get("kind") != "enable_auto_merge":
            return None
        if "armed" not in result:
            return cls.FAILED
        return cls.ARMED if result["armed"] is True else cls.REFUSED


# GitHub's refusal to arm auto-merge on a pull request whose merge state is
# CLEAN ("Pull request" twice, verbatim). It documents no error code; public
# reports show this message with type UNPROCESSABLE. Matched exactly, so any
# other refusal still fails the action.
CLEAN_STATUS_REFUSAL = "Pull request Pull request is in clean status"
# The same refusal while a check of the pull request fails (merge state
# UNSTABLE, repo-maintenance run 48152783564); ADR-0011 amendment of 2026-12-09.
UNSTABLE_STATUS_REFUSAL = "Pull request Pull request is in unstable status"

# Each refusal decision D covers, with the reason the result detail names.
STATUS_REFUSALS = {
    CLEAN_STATUS_REFUSAL: "already mergeable",
    UNSTABLE_STATUS_REFUSAL: "having a failing check",
}


def enable_refusal(errors: object) -> dict[str, object] | None:
    """The result fields of an enable that GitHub refused under decision D, or None.

    ``errors`` must consist of one STATUS_REFUSALS message; any other refusal
    stays a failure.
    """
    if not isinstance(errors, list) or len(errors) != 1 or not isinstance(errors[0], dict):
        return None
    error = errors[0]
    message = error.get("message")
    if message not in STATUS_REFUSALS or error.get("type") not in (None, "UNPROCESSABLE"):
        return None
    detail = f"not armed: GitHub reports the pull request as {STATUS_REFUSALS[message]}"
    return {**AutoMergeOutcome.REFUSED.result_fields(), "detail": detail}


def enable_written(sent: list) -> dict[str, object]:
    """The result fields of an enable GitHub did not refuse: armed once its mutation went out."""
    outcome = AutoMergeOutcome.ARMED if sent else AutoMergeOutcome.FAILED
    return outcome.result_fields()


# Every function below takes a context that ``pr_plan`` validated: its labels
# are a list of strings, and each file entry has every field.


def switched_on(variable: object) -> bool:
    """Whether this value of the repository variable ``PR_AUTO_MERGE`` lets the bot arm."""
    return variable is True or variable in SWITCHED_ON


def _gates(context: dict, review: dict, variable: object) -> str:
    """Return whether every auto-merge gate holds: hold, unknown or fail.

    Check results are no gate: the required checks in the default ruleset make
    native auto-merge wait for them, so pending checks never disable. The API
    reports mergeability as ``None`` while it is still computing it; that is
    unknown, which blocks enabling but never disables.
    """
    if not switched_on(variable) or not may_merge_itself(context):
        return GATES_FAIL
    if review["status"] != "ok" or review["verdict"] != "pass":
        return GATES_FAIL
    card = review.get("card")
    if card is None or card["lane"] != THROUGH:
        return GATES_FAIL
    if review.get("partial") is not False:
        return GATES_FAIL
    if context.get("fork") is not False or context.get("draft") is not False:
        return GATES_FAIL
    base_ref = context.get("base_ref")
    default_branch = context.get("default_branch")
    if not isinstance(base_ref, str) or base_ref != default_branch:
        return GATES_FAIL
    if context["reviews"]["changes_requested"]:
        return GATES_FAIL
    if DO_NOT_MERGE in context["labels"]:
        return GATES_FAIL
    head_ref = context.get("head_ref")
    # A Consolidation run deletes rules, so its pull request always waits for a
    # human merge, whatever it changes (spec #1201).
    if not isinstance(head_ref, str) or head_ref.startswith(CONSOLIDATION_BRANCH_PREFIX):
        return GATES_FAIL
    mergeable = context.get("mergeable")
    if mergeable is None:
        return GATES_UNKNOWN
    return GATES_HOLD if mergeable is True else GATES_FAIL


def _state(context: dict, gates: str) -> str:
    """Decide the auto-merge state: enabled, kept, disabled, human or off.

    The ``auto-merge:bot`` label marks the bot's own auto-merge. An active
    auto-merge without it is a human's and is never taken over or disabled,
    except that ``do-not-merge`` disables any auto-merge.
    """
    labels = context["labels"]
    active = context.get("auto_merge_active") is True
    if active and DO_NOT_MERGE in labels:
        return "disabled"
    if active and AUTO_MERGE_BOT not in labels:
        return "human"
    if gates == GATES_HOLD:
        return "kept" if active else "enabled"
    if active:
        return "disabled" if gates == GATES_FAIL else "kept"
    return "off"


def _action(context: dict, state: str) -> dict | None:
    if state == "enabled":
        return {
            "kind": "enable_auto_merge",
            "pull_request_id": context["node_id"],
            "method": AUTO_MERGE_METHOD,
            "expected_head_oid": context["head_sha"],
        }
    if state == "disabled":
        return {"kind": "disable_auto_merge", "pull_request_id": context["node_id"]}
    return None


def plan_auto_merge(
    context: dict, review: dict, variable: object, refused: bool
) -> tuple[str, dict | None]:
    """Return the auto-merge state and the action it needs, if any.

    ``kept`` and ``human`` need no write: the bot's auto-merge stays as it is,
    and a human's is left alone. ``refused`` means GitHub just refused to arm
    auto-merge because the pull request is already mergeable or has a failing
    check; the state that would enable it again becomes ``refused`` and waits
    for a human merge.
    """
    state = _state(context, _gates(context, review, variable))
    if refused and state == "enabled":
        return AutoMergeOutcome.REFUSED, None
    return state, _action(context, state)


def plan_hold(context: dict) -> tuple[str, dict | None]:
    """Return the hold's auto-merge state (disabled, human or off) and its action.

    The hold runs without a review: on a push, so a new head cannot merge
    before its review is published, and when ``do-not-merge`` is added. It
    disables the bot's auto-merge, or any auto-merge under ``do-not-merge``,
    and never enables one.
    """
    labels = context["labels"]
    if context.get("auto_merge_active") is not True:
        return "off", None
    if DO_NOT_MERGE in labels or AUTO_MERGE_BOT in labels:
        return "disabled", _action(context, "disabled")
    return "human", None
