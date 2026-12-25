"""Render the review bot's sticky pull request comment.

One comment per pull request carries the risk, the verdict, the summary, the
risk reasons and any findings without a diff location. A collapsed copy of
inline findings also serves Consolidation. At risk medium or high a human reviews before
merge, so the comment of a review that ran names only the risk in its heading
and collapses the bot's verdict, summary and findings (#1197, #1600). A reading
card opens the comment instead (``pr_card_comment``) and collapses them at any
risk. The line below the heading says whose turn it is (``pr_turn``). Status
notices, risk reasons and the footer stay visible. A review that did not run has no verdict
to collapse at any risk.
It is found again through the handoff protocol reader (``factory_handoff``),
which counts its marker only in a comment by the workflow bot, and updated in
place; an unchanged body plans no action.
"""

from __future__ import annotations

import re

import pr_auto_merge
import pr_card_comment
import pr_review_limit
from factory_handoff import REVIEW_STICKY, format_marker, read_markers
from pr_review_response import SEVERITIES, name_paths
from pr_turn import AGENT, Turn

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


def _heading(risk: str, review: dict, collapse_bot_view: bool) -> str:
    status = review["status"]
    if status != "ok":
        return f"## Automated PR review: risk **{risk}**, review {status}"
    if collapse_bot_view:
        return f"## Automated PR review: risk **{risk}**"
    return f"## Automated PR review: risk **{risk}**, verdict **{review['verdict']}**"


def _collapsed_bot_view_lines(review: dict, summary: str) -> list[str]:
    """The bot's view of a successful review, collapsed so the human reads the diff first."""
    finding_count = len(review.get("findings") or []) + len(review.get("inline_findings") or [])
    return [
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
    context: dict, policy: dict, review: dict, auto_merge_state: str, turn: Turn
) -> str:
    risk = policy["effective_risk"]
    status = review["status"]
    card = review.get("card")
    summary = _single_line(review.get("summary"))
    # Without a successful review there is no verdict to collapse.
    collapse_bot_view = status == "ok" and (card is not None or risk in HUMAN_REVIEW_RISKS)
    heading = f"{pr_card_comment.HEADING}{card['lane']}" if card is not None else None
    lines = [COMMENT_MARKER, heading or _heading(risk, review, collapse_bot_view)]
    lines += [turn.line] if turn.line else []
    lines += ["", f"Reviewed commit `{context['head_sha'][:7]}`."]
    if card is not None:
        if turn.whose == AGENT:
            # The code changes first; the next review asks again what is left to read.
            card = {**card, "places": [], "live_only": ""}
        lines += pr_card_comment.card_lines(card, context["repo"], context["head_sha"])

    if status in ("unavailable", "skipped"):
        lines += _status_lines(context, review, status, summary)
    elif not collapse_bot_view:
        lines += _summary_lines(review, summary)
    if collapse_bot_view:
        lines += _collapsed_bot_view_lines(review, summary)

    lines += _input_notices(review, auto_merge_state)

    lines += ["", "**Risk reasons**", ""]
    lines += [f"- {_single_line(reason)}" for reason in policy["reasons"]]
    if risk != policy["risk"]:
        lines.append(f"- review: raised the risk from {policy['risk']} to {risk}")

    if status == "ok" and not collapse_bot_view:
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
    policy: dict,
    review: dict,
    auto_merge_state: str,
    turn: Turn,
    fallback_review: dict | None = None,
) -> dict | None:
    """Plan the sticky comment and its alternate body for a rejected inline review.

    ``policy`` is the path policy with the ``effective_risk`` after the review.
    """
    body = _render_comment(context, policy, review, auto_merge_state, turn)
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
        listed = {**fallback_review, "inline_failed": True}
        fallback_body = _render_comment(context, policy, listed, auto_merge_state, turn)
        action["fallback_body"] = fallback_body
        action["unchanged"] = unchanged
        action["fallback_unchanged"] = (
            existing is not None and existing.get("body") == fallback_body
        )
    return action
