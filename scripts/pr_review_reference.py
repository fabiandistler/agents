"""The reference sections at the end of the review payload.

The previous review, linked issues and pull request comments are reference
material, not code under review. They come after the diff and the base contents, into the room
the capped payload leaves, so their text never displaces a diff line and a cut
never makes the review partial. This module owns their order and how they
share that room: each section gets what the sections before it leave.
"""

from __future__ import annotations

from pr_review_comments import render_comments
from pr_review_linked_issues import render_linked_issues
from pr_review_previous import PREVIOUS_REVIEW_DROPPED, render_previous_review


def render_reference(context: dict, room: int) -> str:
    """The reference sections of ``context`` within ``room`` bytes, in payload order."""
    previous = context.get("previous_review")
    # The issue's contract and the discussion weigh more than the delta, which
    # repeats part of the diff: they get the room first, less the note that a
    # dropped previous review leaves, and the previous review takes the rest.
    reserve = len(PREVIOUS_REVIEW_DROPPED.encode("utf-8")) if previous is not None else 0
    issues = render_linked_issues(context.get("linked_issues", []), room - reserve)
    comments = render_comments(context["comments"], room - reserve - _size(issues))
    earlier = render_previous_review(previous, room - _size(issues) - _size(comments))
    # What the last round found comes first; the issue's contract comes before
    # the discussion.
    return earlier + issues + comments


def _size(text: str) -> int:
    return len(text.encode("utf-8"))
