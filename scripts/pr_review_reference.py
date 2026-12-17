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
from pr_review_previous import render_previous_review


def render_reference(context: dict, room: int) -> str:
    """The reference sections of ``context`` within ``room`` bytes, in payload order."""
    # What the last round found comes first; the issue's contract comes before
    # the discussion.
    sections = render_previous_review(context.get("previous_review"), room)
    sections += render_linked_issues(
        context.get("linked_issues", []), room - len(sections.encode("utf-8"))
    )
    sections += render_comments(context["comments"], room - len(sections.encode("utf-8")))
    return sections
