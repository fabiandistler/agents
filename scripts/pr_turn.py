"""Whose turn a reviewed pull request is, and the German line that says so (ADR-0043).

One decision: the headline of the sticky comment, the ``needs-review`` label and the reviewer
request all read it (``pr_plan``), so they cannot disagree. Whatever is a person's or an agent's
turn here also fails a gate of ``pr_auto_merge``, so the bot arms nothing that asks for somebody.
The line is German because the maintainer reads it.
"""

from __future__ import annotations

from dataclasses import dataclass

import conflict_merge_policy
import rework_policy
from factory_handoff import CONSOLIDATION_BRANCH_PREFIX, is_agent_branch, is_conflict_merge_branch
from pr_auto_merge import ARMED_STATES
from pr_card_record import PARTIAL_REASON, THROUGH
from pr_labels import DO_NOT_MERGE, NEEDS_REVIEW, RERUN

NOBODY = "nobody"  # a draft
AGENT = "agent"  # a factory run works on it next
READ = "read"  # the maintainer has to look
MERGES = "merges"  # it merges by itself
CLICK = "click"  # nothing to read, but the merge waits for the maintainer
# The severities of a finding that count as a fault; an `info` is a remark.
FAULT_SEVERITIES = ("warning", "blocker")


@dataclass(frozen=True)
class Turn:
    """Whose turn it is, and the line for the comment; a draft has none."""

    whose: str
    line: str


def turn_of(context: dict, review: dict, auto_merge_state: str, dispatched: bool = False) -> Turn:
    """Whose turn it is, given what ``pr_auto_merge`` decided; the first that applies.

    ``context`` and ``review`` are as ``pr_plan`` validated them. ``dispatched`` says that a
    `workflow_dispatch` run reviewed the head: no Rework follows such a run (ADR-0029).
    """
    if context["draft"]:
        return Turn(NOBODY, "")
    flagged = review["status"] == "ok" and review["verdict"] in rework_policy.REWORK_VERDICTS
    obstacle = _rework_obstacle(context, review, dispatched) if flagged else None
    if flagged and obstacle is None:
        return Turn(AGENT, _rework_line(context, review))
    conflict = f"Konflikt mit `{context['base_ref']}`" if context["mergeable"] is False else None
    if conflict and _conflict_merge_serves(context):
        return Turn(AGENT, f"**Noch nichts zu tun.** {conflict}, den löst zuerst ein Agent.")
    reasons = _missing_view(context, review)
    if obstacle:
        reasons.append(f"{_open_faults(review)}, und {obstacle}.")
    if context["reviews"]["changes_requested"]:
        reasons.append("Ein Reviewer verlangt Änderungen.")
    if context["head_ref"].startswith(CONSOLIDATION_BRANCH_PREFIX):
        reasons.append("Dieser PR kürzt Regeln (Konsolidierung), das prüfst immer du.")
    if conflict:
        reasons.append(f"{conflict}, den hier kein Agent löst.")
    card = review.get("card")
    if card is not None and card["lane"] != THROUGH:
        # Last, so an odd backtick in the model's text cannot swallow a fixed sentence.
        reasons.append(card["lane_reason"])
    if reasons:
        return Turn(READ, " ".join(["**Du bist dran.**", *reasons]))
    if auto_merge_state in ARMED_STATES:
        return Turn(MERGES, "**Nichts zu tun.** Mergt sich selbst, sobald die Checks grün sind.")
    if DO_NOT_MERGE in context["labels"]:
        return Turn(CLICK, f"**Nichts zu lesen.** Das Label `{DO_NOT_MERGE}` hält den Merge auf.")
    return Turn(CLICK, "**Nichts zu lesen, dein Klick genügt.**")


def _missing_view(context: dict, review: dict) -> list[str]:
    """What the models did not see, so that a person has to."""
    card = review.get("card")
    reasons = []
    if review["status"] == "unavailable":
        reasons.append(f"Das Review ist ausgefallen; das Label `{RERUN}` startet es neu.")
    elif context["fork"]:
        reasons.append("Der PR kommt aus einem Fork, und Forks prüft kein Modell.")
    elif card is None:
        reasons.append(f"Es gibt keine Lesekarte; das Label `{RERUN}` startet das Review neu.")
    if review.get("partial") is True and (card is None or card["lane_reason"] != PARTIAL_REASON):
        reasons.append("Das Review sah nur einen Teil des Diffs.")
    return reasons


def _fault_count(review: dict) -> int:
    findings = review.get("findings") or []
    return sum(finding.get("severity") in FAULT_SEVERITIES for finding in findings)


def _open_faults(review: dict) -> str:
    count = _fault_count(review)
    if not count:
        return "Das Review hat Bedenken"
    return f"{count} Fehler {'ist' if count == 1 else 'sind'} offen"


def _rework_line(context: dict, review: dict) -> str:
    count = _fault_count(review)
    round_number = len(rework_policy.round_heads(context["comments"])) + 1
    return (
        f"**Noch nichts zu tun.** Der Agent bessert {f'{count} Fehler ' if count else ''}nach "
        f"(Runde {round_number} von {rework_policy.MAX_REWORK_ROUNDS}). "
        f"Schafft er es nicht, hängt danach `{NEEDS_REVIEW}` am PR."
    )


def _rework_obstacle(context: dict, review: dict, dispatched: bool) -> str | None:
    """Why no Rework run takes the findings, as the end of a German sentence; None if one does.

    The rules of ``rework_policy.decide`` as far as publish can see them. Where only the gate
    sees that a person is needed, it sets the label itself (``Decision.needs_person``).
    """
    comments, head_sha = context["comments"], context["head_sha"]
    rounds = rework_policy.round_heads(comments)
    pull = {"head": {"ref": context["head_ref"]}, "body": context["body"]}
    if not (is_agent_branch(context["head_ref"]) and _targets_own_default_branch(context)):
        return "auf diesem Branch bessert kein Agent von allein nach"
    if DO_NOT_MERGE in context["labels"]:
        return f"`{DO_NOT_MERGE}` hält den Agenten auf"
    if len(rounds) >= rework_policy.MAX_REWORK_ROUNDS or rework_policy.handed_off(
        comments, head_sha
    ):
        return f"die {rework_policy.MAX_REWORK_ROUNDS} Runden des Agenten sind aufgebraucht"
    if head_sha in rounds:
        return "der Agent hatte für diesen Commit schon seine Runde"
    if not review.get("findings"):
        return "ohne Fundstelle bessert kein Agent nach"
    issue = rework_policy.agent_issue(pull)
    if issue and not rework_policy.linked_issue(pull, context["repo"]):
        return f"der Agent hilft erst, wenn im PR-Text `Closes #{issue}` steht"
    if dispatched:
        return f"nach einem nachgeholten Review startet erst das Label `{RERUN}` den Agenten"
    return None


def _conflict_merge_serves(context: dict) -> bool:
    """Whether the Conflict merge will try this branch (``conflict_merge_policy.scope_skip``)."""
    return (
        is_conflict_merge_branch(context["head_ref"])
        and _targets_own_default_branch(context)
        and DO_NOT_MERGE not in context["labels"]
        and not conflict_merge_policy.handed_off(context["comments"], context["head_sha"])
    )


def _targets_own_default_branch(context: dict) -> bool:
    return not context["fork"] and context["base_ref"] == context["default_branch"]
