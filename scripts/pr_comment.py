"""Render the review bot's sticky pull request comment.

One comment per pull request carries the risk, the verdict, the summary, the
risk reasons and any findings without a diff location. A collapsed copy of
inline findings also serves Consolidation. At risk medium or high a human reviews before
merge, so the comment of a review that ran opens with questions for that human
and collapses the bot's verdict, summary and findings below them. A medium pull
request the bot armed in the medium tier merges without one, so its comment
says that in one sentence instead (ADR-0038); status
notices, risk reasons and the footer stay visible. A review that did not run
has no findings to anchor on, so its comment asks no questions at any risk.
It is found again through the handoff protocol reader (``factory_handoff``),
which counts its marker only in a comment by the workflow bot, and updated in
place; an unchanged body plans no action.
"""

from __future__ import annotations

import re

import pr_auto_merge
import pr_review_limit
from factory_handoff import REVIEW_STICKY, format_marker, read_markers
from pr_review_response import SEVERITIES, name_paths

COMMENT_MARKER = format_marker(REVIEW_STICKY)


def _single_line(value: object) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _render_finding(finding: dict) -> str:
    path = _single_line(finding.get("path")).replace("`", "'") or "(unknown file)"
    line = finding.get("line")
    location = f"{path}:{line}" if isinstance(line, int) and not isinstance(line, bool) else path
    return f"- `{location}` — " + finding_body(finding, "\n  - ")


def finding_body(finding: dict, fix_separator: str = "\n\n") -> str:
    """The same severity, message and fix in a sticky or inline comment."""
    severity = finding.get("severity")
    severity = severity if severity in SEVERITIES else "info"
    message = _single_line(finding.get("message")) or "(no message)"
    suggestion = _single_line(finding.get("suggestion"))
    return f"**{severity}**: {message}" + (
        f"{fix_separator}Fix: {suggestion}" if suggestion else ""
    )


def _code_path(path: str) -> str:
    plain = _single_line(path).replace("`", "'")
    return f"`{plain}`"


def _partial_notice(omissions: dict) -> str:
    reasons = []
    if omissions.get("diff_cut") is True:
        last = omissions.get("diff_last_full_file")
        reason = "the diff was cut to the review limits or is unavailable"
        if last:
            reason += f"; the last file shown in full is {_code_path(last)}"
        not_in_full = omissions.get("diff_files_not_in_full") or []
        if not_in_full:
            reason += f"; not shown in full: {name_paths(not_in_full, _code_path)}"
        reasons.append(reason)
    if omissions.get("diff_markup_removed") is True:
        reasons.append("hidden markup was removed from the diff")
    cause = (
        "; and ".join(reasons)
        if reasons
        else "the input was truncated or hidden markup was removed from the diff"
    )
    return (
        f"> **Partial review.** Parts of the diff were not reviewed: {cause}. Auto-merge stays off."
    )


def _base_missing_notice(missing: list[str], partial: bool) -> str:
    named = name_paths(missing, _code_path)
    complete = "" if partial else " The diff was reviewed in full."
    return (
        f"> **Sent without base content:** {named}. It did not fit the review limits or "
        f"could not be fetched.{complete} Findings that depend on the unchanged lines of "
        "these files may be missing."
    )


def fenced_block(text: str) -> list[str]:
    """A ```text block around `text`, fenced longer than any backtick run in it."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return [f"{fence}text", text.rstrip(), fence]


def _status_consequence(context: dict, status: str) -> str:
    if status == "unavailable":
        return "Auto-merge stays off until a review succeeds."
    if context.get("draft") is True:
        return "Auto-merge stays off until the pull request is ready for review."
    if context.get("fork") is True:
        return "Fork pull requests are never auto-merged."
    return "Auto-merge stays off until a review succeeds."


HUMAN_REVIEW_RISKS = ("medium", "high")

MEDIUM_TIER_NOTICE = (
    "> This pull request auto-merges in the medium tier (ADR-0038) once the required checks pass."
)

HUMAN_QUESTIONS = (
    "Does the diff do what the issue asked, and nothing more?",
    "Does it break a constraint or boundary of the system that tests cannot see?",
    "Is there complexity the issue did not ask for: extra validation, options, layers?",
    "Did existing tests get weaker: deleted assertions, new skips, rewritten snapshots?",
)


def _question_lines(risk: str) -> list[str]:
    """Questions a human answers before reading the bot's view, against anchoring (#1197)."""
    lines = ["", f"**Before you open the bot's findings** (risk: {risk})"]
    lines += [f"{number}. {question}" for number, question in enumerate(HUMAN_QUESTIONS, 1)]
    return lines


def _summary_lines(review: dict, summary: str) -> list[str]:
    """The bot's summary of a successful review, or its unparsed response."""
    if summary:
        return ["", summary]
    raw = review.get("raw")
    if isinstance(raw, str) and raw.strip():
        return [
            "",
            "The model response could not be parsed, so it is shown verbatim:",
            "",
            *fenced_block(raw),
        ]
    return []


def _finding_lines(review: dict) -> list[str]:
    findings = review.get("findings") or []
    inline = review.get("inline_findings") or []
    if not findings and not inline:
        return []
    lines = ["", "**Findings**", ""]
    if review.get("inline_failed"):
        lines += ["The inline review could not be published. All findings are listed here.", ""]
    if findings and inline:
        lines += ["Findings without inline comments", ""]
    lines += [_render_finding(finding) for finding in findings]
    if inline:
        lines += [
            "",
            f"<details><summary>Inline findings ({len(inline)})</summary>",
            "",
            *(_render_finding(finding) for finding in inline),
            "",
            "</details>",
        ]
    return lines


def _status_lines(context: dict, review: dict, status: str, summary: str) -> list[str]:
    """The notice of a review that did not run: why, and what that means for auto-merge."""
    lines = ["", f"> {summary or f'Review {status}.'}", ">"]
    lines.append(f"> {_status_consequence(context, status)}")
    return lines + pr_review_limit.comment_lines(review, context["head_sha"])


def _heading(risk: str, review: dict, human_first: bool) -> str:
    status = review["status"]
    if status != "ok":
        return f"## Automated PR review: risk **{risk}**, review {status}"
    if human_first:
        return f"## Automated PR review: risk **{risk}**"
    return f"## Automated PR review: risk **{risk}**, verdict **{review['verdict']}**"


def _human_first_lines(risk: str, review: dict, summary: str) -> list[str]:
    """The questions, then the bot's view of a successful review collapsed below them."""
    finding_count = len(review.get("findings") or []) + len(review.get("inline_findings") or [])
    return _question_lines(risk) + [
        "",
        f"<details><summary>Bot verdict and findings ({finding_count})</summary>",
        "",
        f"Verdict: **{review['verdict']}**",
        *_summary_lines(review, summary),
        *_finding_lines(review),
        "",
        "</details>",
    ]


def _input_notices(review: dict, auto_merge_state: str) -> list[str]:
    """Notices on what the review could not see and on a refused auto-merge."""
    lines = []
    omissions = review.get("omissions") or {}
    partial = review.get("partial") is True
    if partial:
        lines += ["", _partial_notice(omissions)]
    missing = omissions.get("base_content_missing") or []
    if missing:
        lines += ["", _base_missing_notice(missing, partial)]
    if auto_merge_state == pr_auto_merge.AutoMergeOutcome.REFUSED:
        lines += [
            "",
            (
                "> **Auto-merge could not be armed.** GitHub reports the pull request as "
                "already mergeable or as having a failing check, so it waits for a human merge."
            ),
        ]
    return lines


def _render_comment(
    context: dict, risk: str, policy: dict, review: dict, auto_merge_state: str
) -> str:
    status = review["status"]
    summary = _single_line(review.get("summary"))
    tier_armed = pr_auto_merge.armed_in_medium_tier(risk, auto_merge_state)
    # Without a successful review there are no bot findings to anchor on, so no questions.
    # A pull request the bot armed in the medium tier asks no human either.
    human_first = status == "ok" and risk in HUMAN_REVIEW_RISKS and not tier_armed
    lines = [COMMENT_MARKER, _heading(risk, review, human_first)]
    lines += ["", f"Reviewed commit `{context['head_sha'][:7]}`."]

    if status in ("unavailable", "skipped"):
        lines += _status_lines(context, review, status, summary)
    elif not human_first:
        lines += _summary_lines(review, summary)
    if human_first:
        lines += _human_first_lines(risk, review, summary)

    lines += _input_notices(review, auto_merge_state)
    if tier_armed:
        lines += ["", MEDIUM_TIER_NOTICE]

    lines += ["", "**Risk reasons**", ""]
    lines += [f"- {_single_line(reason)}" for reason in policy["reasons"]]
    if risk != policy["risk"]:
        lines.append(f"- review: raised the risk from {policy['risk']} to {risk}")

    if status == "ok" and not human_first:
        lines += _finding_lines(review)

    lines += [
        "",
        "---",
        "Advisory only: this bot never approves a pull request and never merges one directly.",
    ]
    return "\n".join(lines)


def is_sticky_comment(comment: dict) -> bool:
    """Whether ``comment`` is this bot's own review comment, not a human one quoting its marker."""
    return bool(read_markers(REVIEW_STICKY, [comment]))


def _sticky_comment(context: dict) -> dict | None:
    comments = context.get("comments")
    reads = read_markers(REVIEW_STICKY, comments if isinstance(comments, list) else [])
    return dict(reads[0].entry) if reads else None


def comment_action(
    context: dict,
    risk: str,
    policy: dict,
    review: dict,
    auto_merge_state: str,
    fallback_review: dict | None = None,
) -> dict | None:
    """Plan the sticky comment and its alternate body for a rejected inline review."""
    body = _render_comment(context, risk, policy, review, auto_merge_state)
    existing = _sticky_comment(context)
    unchanged = existing is not None and existing.get("body") == body
    if unchanged and fallback_review is None:
        return None
    action = {
        "kind": "upsert_comment",
        "comment_id": existing.get("id") if existing is not None else None,
        "marker": COMMENT_MARKER,
        "body": body,
    }
    if fallback_review is not None:
        fallback_body = _render_comment(
            context, risk, policy, {**fallback_review, "inline_failed": True}, auto_merge_state
        )
        action["fallback_body"] = fallback_body
        action["unchanged"] = unchanged
        action["fallback_unchanged"] = (
            existing is not None and existing.get("body") == fallback_body
        )
    return action
