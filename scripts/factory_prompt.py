"""Read factory criteria from the checkout containing the running script."""

from __future__ import annotations

from instruction_fragments import REPO_ROOT, InstructionFragmentError, parse_fragment


class CriteriaError(ValueError):
    """A pinned source is missing or cannot supply valid criteria."""


def read_criteria(*sources: str) -> str:
    """Join Markdown sources in job-defined order, removing fragment frontmatter.

    Sources are checkout-relative paths declared by the job.
    """
    bodies = []
    for source in sources:
        try:
            text = (REPO_ROOT / source).read_text(encoding="utf-8")
            body = parse_fragment(text, source).body if text.startswith("---\n") else text
        except (OSError, UnicodeError, InstructionFragmentError):
            raise CriteriaError(f"cannot read pinned criteria {source}") from None
        if not body.strip() or "\x00" in body:
            raise CriteriaError(f"pinned criteria {source} are empty or contain a NUL byte")
        bodies.append(body.strip())
    return "\n\n".join(bodies) + "\n"
