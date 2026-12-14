"""The state rules of the automated issue triage, free of I/O.

Two decisions live here, both pure functions over issue data:

- ``assess`` decides whether a trigger may start a model run on an issue: who
  wrote it, which state label it carries, and how many automated triages it
  has already had.
- ``plan_labels`` turns the model's recommended state into label changes. The
  bot sets ``needs-info`` and ``ready-for-human`` itself, neither of which
  starts a factory task; ``wontfix`` leaves the issue in ``needs-triage`` for
  the maintainer, who applies the state (docs/agents/triage-labels.md,
  ADR-0013, ADR-0021). ``ready-for-agent`` does the same unless
  ``ready_for_agent_gate`` lets the bot set it under the caller's daily cap
  (ADR-0039).

The state labels themselves belong to the handoff protocol module
(factory_handoff.py); this module holds only the triage rules over them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from factory_handoff import (
    ISSUE_TRIAGE,
    NEEDS_INFO,
    NEEDS_TRIAGE,
    READY_FOR_AGENT,
    READY_FOR_HUMAN,
    WONTFIX,
    format_marker,
    read_markers,
    state_labels,
)

# What the model may recommend: every state except the one it starts from.
RECOMMENDABLE_STATES = (NEEDS_INFO, READY_FOR_AGENT, READY_FOR_HUMAN, WONTFIX)
# The states the bot applies on its own (ADR-0021): neither starts a task.
# wontfix goes with closing, so it stays with the maintainer. ready-for-agent
# starts the implementer: the bot sets it only through ready_for_agent_gate,
# under the caller's daily cap (ADR-0039).
BOT_STATES = (NEEDS_INFO, READY_FOR_HUMAN)
CATEGORIES = ("bug", "enhancement")

# The triage comment's marker; the handoff protocol reader counts it only in a
# comment by the workflow bot.
COMMENT_MARKER = format_marker(ISSUE_TRIAGE)

# Only issues by people with write access reach the model: the repository is
# public, and both the subscription quota and the prompt are theirs to spend.
TRUSTED_ASSOCIATIONS = ("OWNER", "MEMBER", "COLLABORATOR")

# ADR-0039: the caller variable that lets the bot set ready-for-agent, and the
# window its daily cap counts the bot's ready-for-agent labels in.
READY_FOR_AGENT_CAP_VARIABLE = "TRIAGE_READY_FOR_AGENT_DAILY_CAP"
READY_FOR_AGENT_WINDOW = timedelta(hours=24)
# The outcomes of ready_for_agent_gate.
GATE_OFF = "off"
GATE_NOT_WAITING = "not-waiting"
GATE_COUNT_FAILED = "count-failed"
GATE_CAPPED = "capped"
GATE_SET = "set"

# Triggers. `opened` and `reply` are automatic and capped; `relabel` (the
# maintainer adds needs-triage) and `dispatch` (a manual run) come from a
# human and are not.
TRIGGERS = ("opened", "reply", "relabel", "dispatch")
AUTOMATIC_TRIGGERS = ("opened", "reply")
# Automated triages per issue: the first on open, one more after the
# reporter answers needs-info. After that only the maintainer re-triggers.
MAX_AUTOMATIC_TRIAGES = 2


def count_bot_triages(comments: list[dict]) -> int:
    """Count the triage comments the workflow bot posted on the issue."""
    return len(read_markers(ISSUE_TRIAGE, comments))


def parse_time(text: str) -> datetime:
    """An ISO 8601 time with a UTC offset, as GitHub sends ``created_at``.

    Raises ValueError for any other text, and for a time without an offset,
    which cannot be compared with one that has it.
    """
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ValueError("the time has no UTC offset")
    return moment


def _relabeled_since_last_triage(comments: list[dict], label_events: list[dict]) -> bool:
    """Whether a person added needs-triage after the newest bot triage.

    Creating an issue with needs-triage yields a ``labeled`` event older than
    the triage it led to, and a bot's ``labeled`` event (the reply requeue)
    never counts: only a maintainer's later re-add asks for another run.
    """
    newest_triage = max(
        parse_time(str(read.entry["created_at"])) for read in read_markers(ISSUE_TRIAGE, comments)
    )
    return any(
        parse_time(event["created_at"]) > newest_triage
        for event in label_events
        if event["label"] == NEEDS_TRIAGE and event["actor_type"] != "Bot"
    )


def _expected_states(trigger: str) -> tuple[frozenset[str], ...]:
    """The state-label sets a trigger may start from."""
    if trigger == "reply":
        return (frozenset({NEEDS_INFO}),)
    # A new issue may not carry needs-triage yet: triage-label.yml adds it in
    # a parallel run.
    return (frozenset(), frozenset({NEEDS_TRIAGE}))


def assess(issue: dict, comments: list[dict], trigger: str) -> dict:
    """Decide whether ``trigger`` may start a triage run on ``issue``.

    ``issue`` carries ``state``, ``is_pull_request``, ``author_type``,
    ``author_association``, ``labels`` and ``label_events``: the issue's
    ``labeled`` events, each with ``label``, ``actor_type`` and ``created_at``
    (ISO 8601). Each comment carries ``author``, ``body`` and ``created_at``.
    An ``opened`` run is only ever the first triage; a ``relabel`` run after a
    bot triage needs a person's newer needs-triage label event. Both rules see
    only the comments fetched before the call, so they stop a second run only
    because the workflow's per-issue concurrency group starts it after the
    first run has posted its triage.

    Returns ``eligible``, the ``skip_reason`` when it is not, the current
    ``states`` labels, the number of earlier automated triages, and
    ``requeue``: whether a reply moves the issue back to needs-triage even
    without a usable triage.
    """
    if trigger not in TRIGGERS:
        raise ValueError(f"trigger must be one of {TRIGGERS}")
    states = state_labels(issue["labels"])
    bot_triages = count_bot_triages(comments)
    decision = {"eligible": False, "skip_reason": None, "states": states}
    decision["bot_triages"] = bot_triages
    # The reporter answered needs-info: the issue goes back to needs-triage
    # whether or not a model run follows (limit reached, outside author, failed
    # call). That move needs no model, so it is decided here on its own.
    decision["requeue"] = (
        trigger == "reply"
        and issue["state"] == "open"
        and not issue["is_pull_request"]
        and states == [NEEDS_INFO]
    )
    if issue["is_pull_request"]:
        decision["skip_reason"] = "pull requests are not triaged"
    elif issue["state"] != "open":
        decision["skip_reason"] = "the issue is closed"
    elif issue["author_type"] == "Bot":
        decision["skip_reason"] = "the issue was opened by a bot"
    elif issue["author_association"] not in TRUSTED_ASSOCIATIONS:
        decision["skip_reason"] = "the author has no write access to the repository"
    elif len(states) > 1:
        decision["skip_reason"] = "the issue carries conflicting state labels"
    elif frozenset(states) not in _expected_states(trigger):
        decision["skip_reason"] = "the issue is not waiting for triage"
    elif trigger == "opened" and bot_triages > 0:
        decision["skip_reason"] = "the issue already had its first triage"
    elif (
        trigger == "relabel"
        and bot_triages > 0
        and not _relabeled_since_last_triage(comments, issue["label_events"])
    ):
        decision["skip_reason"] = "no person added needs-triage since the last triage"
    elif trigger in AUTOMATIC_TRIGGERS and bot_triages >= MAX_AUTOMATIC_TRIAGES:
        decision["skip_reason"] = "the automated triage limit is reached"
    else:
        decision["eligible"] = True
    return decision


def unchanged_since_assessment(assessed: list[str], current: list[str]) -> bool:
    """Whether the state labels still are what the assessment saw.

    triage-label.yml adds needs-triage to a new issue in a parallel run, so an
    issue assessed without a state that now carries needs-triage is unchanged.
    """
    now = state_labels(current)
    return now == assessed or (not assessed and now == [NEEDS_TRIAGE])


def daily_cap(value: str | None) -> int:
    """The daily cap ``TRIAGE_READY_FOR_AGENT_DAILY_CAP`` sets; 0 turns it off.

    Unset, empty, ``0`` or anything but a positive decimal integer is 0, so
    the triage only recommends ``ready-for-agent`` as before.
    """
    text = (value or "").strip()
    return int(text) if re.fullmatch(r"[0-9]{1,6}", text) else 0


@dataclass(frozen=True)
class ReadyForAgentGate:
    """Whether the bot sets ``ready-for-agent`` for one triage, and why.

    ``cap`` is the daily cap; ``used`` the bot's ``ready-for-agent`` labels in
    the last ``READY_FOR_AGENT_WINDOW``, or None when they were not counted.
    """

    outcome: str
    cap: int = 0
    used: int | None = None

    @property
    def sets_label(self) -> bool:
        return self.outcome == GATE_SET


def ready_for_agent_gate(
    recommended: str, current_labels: list[str], cap: int, used: int | None
) -> ReadyForAgentGate:
    """Decide whether the bot itself sets ``ready-for-agent`` (ADR-0039).

    Only a ``ready-for-agent`` recommendation under a positive ``cap`` on an
    issue that carries exactly ``needs-triage`` qualifies; a failed count
    (``used`` None) and a reached cap set nothing.
    """
    if cap <= 0 or recommended != READY_FOR_AGENT:
        return ReadyForAgentGate(GATE_OFF, cap, used)
    if state_labels(current_labels) != [NEEDS_TRIAGE]:
        return ReadyForAgentGate(GATE_NOT_WAITING, cap, used)
    if used is None:
        return ReadyForAgentGate(GATE_COUNT_FAILED, cap, used)
    if used >= cap:
        return ReadyForAgentGate(GATE_CAPPED, cap, used)
    return ReadyForAgentGate(GATE_SET, cap, used)


def target_state(recommended: str, set_ready_for_agent: bool = False) -> str:
    """The state label the bot leaves on the issue for a recommendation.

    ``set_ready_for_agent`` is ``ready_for_agent_gate(...).sets_label``.
    """
    if recommended == READY_FOR_AGENT and set_ready_for_agent:
        return READY_FOR_AGENT
    return recommended if recommended in BOT_STATES else NEEDS_TRIAGE


def plan_labels(
    current_labels: list[str], recommended: str, set_ready_for_agent: bool = False
) -> dict:
    """The label changes that bring the issue to its ``target_state``.

    Returns ``add`` and ``remove`` lists; both are empty when the issue already
    carries exactly the target state.
    """
    target = target_state(recommended, set_ready_for_agent)
    states = state_labels(current_labels)
    return {
        "add": [] if target in states else [target],
        "remove": [label for label in states if label != target],
    }
