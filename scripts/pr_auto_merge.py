"""Decide whether the review bot enables or disables native auto-merge.

Auto-merge is the one narrow exception to "only the human merges": behind the
repository variable, for a low-risk pull request whose review passed, and with
``PR_AUTO_MERGE=medium`` also for one in the medium tier (ADR-0038). The
``auto-merge:bot`` label marks an auto-merge the bot enabled itself.
"""

from __future__ import annotations

import enum
import re

import pr_risk
import pr_risk_skills
from factory_handoff import CONSOLIDATION_BRANCH_PREFIX
from pr_diff import diff_sections
from pr_labels import AUTO_MERGE_BOT, DO_NOT_MERGE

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

# The variable value that also arms the medium tier; `true` arms low only.
MEDIUM_TIER_VARIABLE = "medium"

# The medium tier (ADR-0038): the pr_risk path labels that hold no policy, and
# the low ones. A skill counts only while the protected-skills list (ADR-0025)
# is readable and does not name it.
MEDIUM_TIER_LABELS = frozenset(
    {"tests", "skills", "plugins", "catalogue", "docs", "maintenance-reports"}
)
SKILL_DIRECTORY = re.compile(rf"^skills/({pr_risk_skills.SKILL_NAME.pattern})/")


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


def _risk_allowed(context: dict, risk: str, variable: object) -> bool:
    """Whether the repository variable lets a pull request of this risk arm.

    `true` arms a low risk only; `medium` also a medium pull request in the
    medium tier. Any other value arms nothing.
    """
    if variable is True or variable == "true":
        return risk == pr_risk.LOW
    if variable == MEDIUM_TIER_VARIABLE:
        return risk == pr_risk.LOW or (risk == pr_risk.MEDIUM and _in_medium_tier(context))
    return False


def _in_medium_tier(context: dict) -> bool:
    """Whether every changed file keeps a medium pull request in the tier.

    No size escalation of ``pr_risk`` applies (at most 300 changed lines and
    20 files), no file is removed, renamed or binary, and each path carries a
    tier label.
    """
    entries = context["files"]
    changed_lines = sum(entry["additions"] + entry["deletions"] for entry in entries)
    if pr_risk._size_escalations(entries, changed_lines):
        return False
    protected = pr_risk_skills.parse_protected_skills(context["protected_skills_file"])
    sections = diff_sections(context["diff"])
    return all(
        not pr_risk._entry_escalations(entry)
        and _tier_file(entry, protected, context["base_files"], sections)
        for entry in entries
    )


def _tier_file(
    entry: dict,
    protected: frozenset[str] | None,
    base_files: dict[str, str],
    sections: dict[str, list[str] | None],
) -> bool:
    """Whether a file carries a tier label; a skill file only as ADR-0025 allows.

    The skill is unprotected, and, as for a small skill edit, the file lies
    outside the skill's scripts and keeps any SKILL.md frontmatter (maintainer,
    2026-12-14).
    """
    path = entry["path"]
    _, label = pr_risk._classify_path(path)
    if label != "skills":
        return label in MEDIUM_TIER_LABELS
    skill = SKILL_DIRECTORY.match(path)
    if protected is None or skill is None or skill[1] in protected:
        return False
    if pr_risk_skills.SKILL_SCRIPT.match(path):
        return False
    return pr_risk_skills._frontmatter_blocker(entry, base_files, sections) is None


def armed_in_medium_tier(risk: str, state: str) -> bool:
    """Whether the bot's auto-merge holds a medium pull request, which only the tier arms.

    Such a pull request asks no human: no ``needs-review`` and no collapsed
    bot verdict in the sticky comment (maintainer, 2026-12-14; ADR-0038).
    """
    return risk == pr_risk.MEDIUM and state in BOT_STATES


def _gates(context: dict, risk: str, review: dict, variable: object) -> str:
    """Return whether every auto-merge gate holds: hold, unknown or fail.

    Check results are no gate: the required checks in the default ruleset make
    native auto-merge wait for them, so pending checks never disable. The API
    reports mergeability as ``None`` while it is still computing it; that is
    unknown, which blocks enabling but never disables.
    """
    if not _risk_allowed(context, risk, variable):
        return GATES_FAIL
    if review["status"] != "ok" or review["verdict"] != "pass":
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
    # human merge, whatever its risk (spec #1201).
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
    context: dict, risk: str, review: dict, variable: object, refused: bool
) -> tuple[str, dict | None]:
    """Return the auto-merge state and the action it needs, if any.

    ``kept`` and ``human`` need no write: the bot's auto-merge stays as it is,
    and a human's is left alone. ``refused`` means GitHub just refused to arm
    auto-merge because the pull request is already mergeable or has a failing
    check; the state that would enable it again becomes ``refused`` and waits
    for a human merge.
    """
    state = _state(context, _gates(context, risk, review, variable))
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
