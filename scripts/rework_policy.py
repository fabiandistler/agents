"""The Rework task's gate rules, free of I/O (ADR-0015, ADR-0026).

When the automated review of a pull request from an agent branch (`agent/<name>`)
ends with a non-pass verdict, the Rework task lets one model run fix exactly
the findings it was handed. ``decide`` says whether a review may start such a
run, must hand the pull request to a person, or stops. A stop on the issue,
which only `agent/issue-<n>` has, carries ``needs_person``: the gate then asks
for a person. Any other stop writes nothing.

The counter lives on the pull request: before the model starts, the gate posts
one round marker naming the round and the reviewed head. Only markers by the
workflow bot count, so a person quoting one cannot spend or reset a round.
After ``MAX_REWORK_ROUNDS`` markers, the next non-pass verdict hands the pull
request to a person, once per head. A later review of a head that already had
a round, such as one a person started with `review:rerun` (ADR-0027), stops:
the model fixed or declined those findings on this very commit.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from check_pr_issue_links import closing_references
from factory_handoff import (
    READY_FOR_HUMAN,
    REVIEW_WORKFLOW,
    REWORK_HANDOFF,
    REWORK_QUEUED,
    REWORK_ROUND,
    agent_branch_issue,
    format_marker,
    is_agent_branch,
    read_markers,
    workflow_path,
)
from pr_labels import DO_NOT_MERGE, VERDICT_PREFIX

MAX_REWORK_ROUNDS = 2

BASE_BRANCH = "main"
REVIEW_WORKFLOW_PATH = workflow_path(REVIEW_WORKFLOW)
REVIEW_EVENT = "pull_request_target"
REWORK_VERDICTS = ("concerns", "block")
REWORK_LABELS = frozenset(f"{VERDICT_PREFIX}{verdict}" for verdict in REWORK_VERDICTS)

HEAD_SHA = re.compile(r"[0-9a-f]{40}")

PROCEED = "proceed"
HANDOFF = "handoff"
STOP = "stop"


@dataclass(frozen=True)
class Decision:
    """What the gate does: ``PROCEED`` with ``round``, ``HANDOFF``, or ``STOP``."""

    action: str
    reason: str
    issue: int | None = None
    round: int | None = None
    head_sha: str | None = None
    branch: str | None = None
    needs_person: bool = False  # a stop that publish could not foresee, so nobody was asked


def _stop(reason: str) -> Decision:
    return Decision(STOP, reason)


def agent_issue(pull: dict) -> int | None:
    """The issue number of an `agent/issue-<n>` head branch, or None for any other branch."""
    head = pull.get("head")
    ref = head.get("ref") if isinstance(head, dict) else None
    return agent_branch_issue(ref)


def linked_issue(pull: dict, repo: str) -> int | None:
    """The branch's issue when the body also closes it; None when the two disagree."""
    number = agent_issue(pull)
    body = pull.get("body")
    references = closing_references(body if isinstance(body, str) else "", repo)
    if number is None or f"{repo.lower()}#{number}" not in references:
        return None
    return number


def _entries(comments: object) -> list[object]:
    return comments if isinstance(comments, list) else []


def round_heads(comments: object) -> list[str]:
    """The head SHA of every round marker the workflow bot wrote, in comment order."""
    reads = read_markers(REWORK_ROUND, _entries(comments))
    return [str(marker["head"]) for read in reads for marker in read.markers]


def handed_off(comments: object, head_sha: str) -> bool:
    reads = read_markers(REWORK_HANDOFF, _entries(comments))
    return any(marker["head"] == head_sha for read in reads for marker in read.markers)


def waiting(comments: object, head_sha: str) -> dict | None:
    """The bot's comment that queued ``head_sha`` while no round or handoff followed it."""
    if head_sha in round_heads(comments) or handed_off(comments, head_sha):
        return None
    reads = read_markers(REWORK_QUEUED, _entries(comments))
    return next((dict(read.entry) for read in reads if {"head": head_sha} in read.markers), None)


def _labels(item: dict) -> set[str]:
    labels = item.get("labels")
    return {
        label.get("name")
        for label in (labels if isinstance(labels, list) else [])
        if isinstance(label, dict)
    }


def _run_stop(run: dict) -> str | None:
    if run.get("path") != REVIEW_WORKFLOW_PATH:
        return "the triggering run is not a pr-review run"
    if run.get("conclusion") != "success":
        return "the triggering run did not succeed"
    if run.get("event") != REVIEW_EVENT:
        return "the triggering run was not a pull request event"
    return None


def _review_stop(review: dict, context: dict, run: dict) -> str | None:
    if review.get("status") != "ok":
        return "the review did not complete"
    if review.get("verdict") not in REWORK_VERDICTS:
        return "the verdict is not concerns or block"
    findings = review.get("findings")
    if not isinstance(findings, list) or not findings:
        return "the review has no findings"
    head_sha = review.get("head_sha")
    if not isinstance(head_sha, str) or not HEAD_SHA.fullmatch(head_sha):
        return "the review names no head commit"
    if context.get("number") != review.get("number") or context.get("head_sha") != head_sha:
        return "the review and the pull request context disagree"
    # A pull_request_target run carries the pull request's head commit, so the
    # artifacts must name the head the triggering run was started for.
    if run.get("head_sha") != head_sha:
        return "the triggering run was for another commit"
    return None


def _field(item: dict, name: str) -> dict:
    value = item.get(name)
    return value if isinstance(value, dict) else {}


def _pull_stop(pull: dict, repo: str) -> str | None:
    head = _field(pull, "head")
    head_repo = _field(head, "repo").get("full_name")
    if pull.get("state") != "open":
        return "the pull request is not open"
    if pull.get("draft") is not False:
        return "the pull request is a draft"
    if not isinstance(head_repo, str) or head_repo.lower() != repo.lower():
        return "the head branch lives in another repository"
    if _field(pull, "base").get("ref") != BASE_BRANCH:
        return "the pull request does not target main"
    if not is_agent_branch(head.get("ref")):
        return "the head branch is not agent/<name>"
    if DO_NOT_MERGE in _labels(pull):
        return "the pull request carries do-not-merge"
    if agent_issue(pull) is not None and linked_issue(pull, repo) is None:
        return "the body does not close the branch's issue"
    return None


def queue_head(pull: dict, repo: str) -> str | None:
    """The live head of a pull request whose queued review may still wait, or None."""
    head_sha = _field(pull, "head").get("sha")
    if _pull_stop(pull, repo) or not _labels(pull) & REWORK_LABELS:
        return None
    return head_sha if isinstance(head_sha, str) and HEAD_SHA.fullmatch(head_sha) else None


def decide(
    *,
    repo: str,
    run: dict,
    review: dict,
    context: dict,
    pull: dict,
    issue: dict | None,
    comments: object,
) -> Decision:
    """Decide the gate for one completed review.

    ``run`` is the triggering pr-review run (``path``, ``conclusion``, ``event``,
    ``head_sha``); ``review`` and ``context`` are its `pr-review` and
    `pr-context` artifacts; ``pull``, ``issue`` and ``comments`` are live
    REST payloads (comments as ``pr_github.comment_entry``). ``issue`` is
    None when no issue was fetched; only an `agent/issue-<n>` branch has one.
    """
    reason = _run_stop(run) or _review_stop(review, context, run) or _pull_stop(pull, repo)
    if reason:
        return _stop(reason)
    if handed_off(comments, review["head_sha"]):
        return _stop("the pull request was already handed to a person for this head")
    issue_number = linked_issue(pull, repo)
    if issue_number is not None:
        if not isinstance(issue, dict) or issue.get("number") != issue_number:
            return Decision(STOP, "the linked issue could not be read", needs_person=True)
        if "pull_request" in issue:
            return Decision(STOP, "the linked number is a pull request", needs_person=True)
        if READY_FOR_HUMAN in _labels(issue):
            return Decision(STOP, "the linked issue already waits for a person", needs_person=True)
    head_sha = review["head_sha"]
    found: dict = {"issue": issue_number, "head_sha": head_sha, "branch": pull["head"]["ref"]}
    if _field(pull, "head").get("sha") != head_sha:
        return _stop("the pull request moved past the reviewed head")
    rounds = round_heads(comments)
    if head_sha in rounds:
        return _stop(
            "a rework round already ran for this head; "
            "only a review of a new commit can start another"
        )
    if len(rounds) >= MAX_REWORK_ROUNDS:
        return Decision(HANDOFF, "the rework rounds are used up", **found)
    return Decision(PROCEED, "the review has findings to rework", round=len(rounds) + 1, **found)


def left_unfixed(pull: dict, comments: object) -> bool:
    """Whether the open pull request still stands on the head its last round started from."""
    reviewable = pull.get("state") == "open" and not pull.get("draft")
    return reviewable and round_heads(comments)[-1:] == [_field(pull, "head").get("sha")]


def round_marker(round_number: int, head_sha: str) -> str:
    return format_marker(REWORK_ROUND, round=round_number, head=head_sha)


def handoff_comment(head_sha: str) -> str:
    return f"""\
{format_marker(REWORK_HANDOFF, head=head_sha)}
> *This was generated by AI.*

The automated review of commit `{head_sha[:7]}` still has findings after \
{MAX_REWORK_ROUNDS} rework rounds, so no further rework run starts. The pull \
request, and its issue if it has one, now waits for a person: read the findings \
in the review comment, then fix them here or close the pull request.
"""


def round_comment(round_number: int, head_sha: str) -> str:
    return f"""\
{round_marker(round_number, head_sha)}
> *This was generated by AI.*

Rework round {round_number} of {MAX_REWORK_ROUNDS} starts for commit \
`{head_sha[:7]}`: a run fixes only the findings of the review comment and \
pushes to this branch.
"""


def queued_comment(head_sha: str) -> str:
    return f"""\
{format_marker(REWORK_QUEUED, head=head_sha)}
> *This was generated by AI.*

Another rework run is working, so the rework of commit `{head_sha[:7]}` waits. \
A rework run starts for it once no rework run is working, unless a newer \
commit, a close or another verdict comes first.
"""


def started_comment(head_sha: str) -> str:
    return f"""\
> *This was generated by AI.*

A rework run was dispatched for commit `{head_sha[:7]}`. \
If no rework round comment follows within the hour, start the rework workflow \
by hand for this pull request.
"""
