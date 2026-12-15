"""The rules of the Fix task, free of I/O: one issue per factory failure signature.

A failed factory run (implementer, skill-audit, issue-triage, pr-review,
rework, retro, implementer-queue, review-retry, consolidation, conflict-merge)
is reduced to a signature: the workflow path, the job and step of the first failure, and a
normalized reason. The reason is the first annotation starting with
``RUN FAILED`` (``agent_run_report.py`` prints it),
otherwise the job's first error annotation. Numbers, SHAs, URLs and ``#<n>`` become placeholders,
so two runs failing the same way share a signature and one issue.

A pr-review run that failed only because ``pr_publish.py --fail-on-unavailable``
exited 8 after a provider limit (HTTP 429 or 529) files nothing: its pull request
already carries ``review:unavailable`` and ``needs-review``.

``plan`` decides the one write for a run: a comment on the open issue with the
signature's marker, or a new issue. ``scripts/factory_failure.py`` fetches the
facts and applies the plan; see ADR-0016 and docs/agents/triage-labels.md.
"""

from __future__ import annotations

import hashlib
import re

from agent_run_report import FAILED_PREFIX
from factory_handoff import (
    CONFLICT_MERGE_WORKFLOW,
    CONSOLIDATION_WORKFLOW,
    FIX_ISSUE,
    FIX_RUN,
    IMPLEMENTER_QUEUE_WORKFLOW,
    IMPLEMENTER_WORKFLOW,
    ISSUE_TRIAGE_WORKFLOW,
    READY_FOR_HUMAN,
    RETRO_WORKFLOW,
    REVIEW_RETRY_WORKFLOW,
    REVIEW_WORKFLOW,
    REWORK_WORKFLOW,
    SKILL_AUDIT_WORKFLOW,
    WORKFLOW_BOT_LOGIN,
    MarkerKind,
    format_marker,
    implementer_run_issue,
    read_markers,
    workflow_path,
)
from pr_cli import EXIT_REVIEW_UNAVAILABLE
from pr_comment import fenced_block
from pr_publish import PROVIDER_LIMIT_PREFIX

LABEL = "factory-failure"
LABEL_COLOR = "b60205"
LABEL_DESCRIPTION = "A factory workflow run failed; filed by the Fix task"
# `ready-for-human`, not `needs-triage`: the issue triage skips issues opened
# by a bot, so `needs-triage` would wait for a triage that never runs.
ISSUE_LABELS = (LABEL, "bug", READY_FOR_HUMAN)
# Issues and comments the workflow's GITHUB_TOKEN writes carry this author; a
# marker quoted by anyone else never counts.
AUTHOR = WORKFLOW_BOT_LOGIN

WATCHED_WORKFLOWS = tuple(
    workflow_path(file_name)
    for file_name in (
        IMPLEMENTER_WORKFLOW,
        SKILL_AUDIT_WORKFLOW,
        ISSUE_TRIAGE_WORKFLOW,
        REVIEW_WORKFLOW,
        REWORK_WORKFLOW,
        RETRO_WORKFLOW,
        IMPLEMENTER_QUEUE_WORKFLOW,
        REVIEW_RETRY_WORKFLOW,
        CONSOLIDATION_WORKFLOW,
        CONFLICT_MERGE_WORKFLOW,
    )
)
IMPLEMENTER = workflow_path(IMPLEMENTER_WORKFLOW)
REVIEW = workflow_path(REVIEW_WORKFLOW)
FAILED_CONCLUSIONS = ("failure", "timed_out")
# GitHub's own annotation for the publish step's exit code.
REVIEW_UNAVAILABLE_EXIT = f"Process completed with exit code {EXIT_REVIEW_UNAVAILABLE}."
REVIEW_LIMITED = "the review was unavailable because of a provider limit; nothing is broken"

MAX_REASON = 200
NO_REASON = "(no error annotation)"
UNKNOWN = "(unknown)"
_URL = re.compile(r"https?://\S+")
_ISSUE_REF = re.compile(r"#[0-9]+")
# Hex of SHA length with at least one digit, so plain words like "defaced" stay.
_SHA = re.compile(r"\b(?=[0-9a-f]*[0-9])[0-9a-f]{7,64}\b", re.IGNORECASE)
_DIGITS = re.compile(r"[0-9]+")


def normalize_reason(text: str) -> str:
    """One capped line with run-specific values replaced by placeholders."""
    line = _URL.sub("<url>", text)
    line = _ISSUE_REF.sub("#<n>", line)
    line = _SHA.sub("<sha>", line)
    line = _DIGITS.sub("<n>", line)
    line = " ".join(line.split())
    return line[:MAX_REASON] if line else NO_REASON


def first_failure(jobs: list[dict]) -> dict:
    """The first failed job and its first failed step, by name, and the job id."""
    failed = [job for job in jobs if job.get("conclusion") in ("failure", "timed_out")]
    if not failed:
        failed = [job for job in jobs if job.get("conclusion") not in ("success", "skipped")]
    if not failed:
        return {"job": UNKNOWN, "step": UNKNOWN, "job_id": None}
    job = failed[0]
    steps = job.get("steps") or []
    step = next((s for s in steps if s.get("conclusion") == "failure"), None)
    if step is None:
        step = next((s for s in steps if s.get("conclusion") in ("cancelled", "timed_out")), None)
    return {
        "job": str(job.get("name") or UNKNOWN),
        "step": str((step or {}).get("name") or UNKNOWN),
        "job_id": job.get("id"),
    }


def failure_reason(annotations: list[dict]) -> str:
    """The first line of the RUN FAILED annotation, else of the first error one."""
    messages = [str(a.get("message") or "").strip() for a in annotations]
    chosen = next((m for m in messages if m.startswith(FAILED_PREFIX)), None)
    if chosen is None:
        chosen = next(
            (
                str(a.get("message") or "").strip()
                for a in annotations
                if a.get("annotation_level") == "failure" and str(a.get("message") or "").strip()
            ),
            "",
        )
    return chosen.splitlines()[0] if chosen else ""


def review_limited(path: str, jobs: list[dict], annotations: list[dict]) -> bool:
    """True when a pr-review run failed only because the provider was at its limit.

    The run's one failed job is the first failed one, whose ``annotations``
    these are. Each of its error annotations must be the provider-limit line
    ``pr_publish.py`` prints or GitHub's line for its exit 8, and the
    provider-limit line must be among them: any other error is filed.
    """
    if path != REVIEW:
        return False
    if len([job for job in jobs if job.get("conclusion") in FAILED_CONCLUSIONS]) != 1:
        return False
    errors = [
        str(a.get("message") or "").strip()
        for a in annotations
        if a.get("annotation_level") == "failure"
    ]
    return any(error.startswith(PROVIDER_LIMIT_PREFIX) for error in errors) and all(
        error.startswith(PROVIDER_LIMIT_PREFIX) or error == REVIEW_UNAVAILABLE_EXIT
        for error in errors
    )


def signature(path: str, job: str, step: str, reason: str) -> dict:
    """The signature fields and the marker their hash makes."""
    fields = {"workflow": path, "job": job, "step": step, "reason": normalize_reason(reason)}
    digest = hashlib.sha256("\n".join(fields.values()).encode("utf-8")).hexdigest()[:16]
    return {**fields, "hash": digest, "marker": format_marker(FIX_ISSUE, hash=digest)}


def run_record(run: dict) -> str:
    """The marker that records one run attempt on an issue."""
    return format_marker(FIX_RUN, run_id=run["id"], attempt=run["attempt"])


def fix_issue_number(run: dict) -> int | None:
    """The issue an implementer run works on, read from its run-name."""
    if run.get("path") != IMPLEMENTER:
        return None
    return implementer_run_issue(run.get("display_title"))


def _bot_marked(kind: MarkerKind, entries: list[dict], marker: str) -> list[dict]:
    """The entries the bot wrote that carry ``marker``, a ``kind`` marker, in entry order."""
    return [
        dict(read.entry)
        for read in read_markers(kind, entries)
        if any(format_marker(kind, **fields) == marker for fields in read.markers)
    ]


def find_issues(issues: list[dict], marker: str) -> tuple[dict | None, dict | None]:
    """The open issue the bot filed with ``marker``, and the newest closed one."""
    matching = sorted(
        _bot_marked(FIX_ISSUE, issues, marker),
        key=lambda issue: issue["number"],
        reverse=True,
    )
    open_issue = next((issue for issue in matching if issue.get("state") == "open"), None)
    closed = next((issue for issue in matching if issue.get("state") != "open"), None)
    return open_issue, closed


def skip_reason(run: dict) -> str | None:
    """Why a run files nothing, or None when it should."""
    if run.get("path") not in WATCHED_WORKFLOWS:
        return "the workflow is not watched"
    if run.get("conclusion") not in FAILED_CONCLUSIONS:
        return f"the run concluded {run.get('conclusion')}, not failure or timed_out"
    return None


def _neutral(text: str) -> str:
    """Text with every @ broken by a zero-width space, so it mentions nobody."""
    return text.replace("@", "@\u200b")


def _comment(run: dict, failure: dict, record: str, date: str) -> str:
    return "\n".join(
        [
            record,
            (
                f"Failed again: [run {run['id']}, attempt {run['attempt']}]({run['url']})"
                f" on {date}, job `{_neutral(failure['job'])}`,"
                f" step `{_neutral(failure['step'])}`."
            ),
        ]
    )


def _issue(run: dict, failure: dict, sig: dict, record: str, closed: dict | None) -> dict:
    lines = [
        sig["marker"],
        record,
        (
            f"A factory run failed: [{run['name']} run {run['id']}, attempt {run['attempt']}]"
            f"({run['url']})."
        ),
        "",
        f"- Workflow: `{sig['workflow']}`",
        f"- Job: `{_neutral(failure['job'])}`",
        f"- Step: `{_neutral(failure['step'])}`",
        "",
        "Normalized reason:",
        "",
        *fenced_block(_neutral(sig["reason"])),
    ]
    if closed is not None:
        lines += ["", f"The same failure was filed before in #{closed['number']}, now closed."]
    lines += [
        "",
        "Later runs failing the same way are added as comments. A fix attempt is a person",
        "posting an agent brief here and adding `ready-for-agent` (ADR-0016).",
    ]
    title = f"{run['name']}: {failure['job']}/{failure['step']} failed"
    return {
        "kind": "create_issue",
        "title": _neutral(title),
        "body": "\n".join(lines),
        "labels": list(ISSUE_LABELS),
    }


def plan(
    run: dict,
    failure: dict,
    open_issue: dict | None,
    closed_issue: dict | None,
    fix_issue: dict | None,
    date: str,
) -> dict:
    """The one write for a failed run, or why there is none.

    ``failure`` holds ``job``, ``step`` and the raw ``reason``, and
    ``review_limited`` (see ``review_limited``) when it is true. ``open_issue``,
    ``closed_issue`` come from ``find_issues``; ``open_issue`` and
    ``fix_issue`` (the issue a fix-related implementer run works on) carry
    ``comments`` as ``{author, body}``. ``date`` is the day shown in a comment.
    """
    sig = signature(run.get("path") or "", failure["job"], failure["step"], failure["reason"])
    planned = {
        "run_id": run.get("id"),
        "attempt": run.get("attempt"),
        "signature": sig,
        "skip_reason": skip_reason(run),
        "action": None,
    }
    if planned["skip_reason"] is not None:
        return planned
    if failure.get("review_limited") is True:
        planned["skip_reason"] = REVIEW_LIMITED
        return planned
    record = run_record(run)
    target = None
    if fix_issue is not None and LABEL in fix_issue.get("labels", []):
        target = fix_issue
    elif open_issue is not None:
        target = open_issue
    if target is not None:
        if _bot_marked(FIX_RUN, [target, *target.get("comments", [])], record):
            planned["skip_reason"] = f"run {run['id']} attempt {run['attempt']} is recorded"
            return planned
        planned["action"] = {
            "kind": "comment",
            "number": target["number"],
            "body": _comment(run, failure, record, date),
        }
        return planned
    planned["action"] = _issue(run, failure, sig, record, closed_issue)
    return planned
