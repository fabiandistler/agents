"""Read factory criteria from the checkout containing the running script."""

from __future__ import annotations

from instruction_fragments import REPO_ROOT, InstructionFragmentError, parse_fragment

# Fragments 20-60, the coding criteria every factory job that judges or writes code loads.
CODING_CRITERIA_SOURCES = (
    "instructions/20-coding-standards.md",
    "instructions/25-module-design.md",
    "instructions/30-python.md",
    "instructions/40-r.md",
    "instructions/45-shell-scripts.md",
    "instructions/50-dev-practices.md",
    "instructions/55-bug-fixing.md",
    "instructions/60-code-comments.md",
)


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
