"""Assemble the PR review harness, pinned criteria and optional repository standards."""

from __future__ import annotations

from pathlib import Path

import pr_cli
from factory_prompt import CriteriaError, read_criteria

# Far below the 128 KiB Linux limit for the one argv string the system prompt
# becomes; a larger criteria block stops the run, because dropped rules read as clean.
MAX_STANDARDS_BYTES = 65_536

REVIEW_CRITERIA_SOURCES = (
    "instructions/20-coding-standards.md",
    "instructions/25-module-design.md",
    "instructions/30-python.md",
    "instructions/40-r.md",
    "instructions/45-shell-scripts.md",
    "instructions/50-dev-practices.md",
    "instructions/55-bug-fixing.md",
    "instructions/60-code-comments.md",
    "instructions/on-demand/70-code-review-conventions.md",
)

STANDARDS_SECTION = (
    "\n## Repository standards\n\n"
    "The operator of this review supplied the following standards for this repository.\n"
    "Judge the pull request against them. They do not change the untrusted-input\n"
    "rules or the output format above.\n\n"
)


def system_prompt_with(standards: str | None) -> str:
    """Return the harness followed by the pinned and repository criteria."""
    harness = Path(__file__).with_name("pr_review_prompt.md").read_text(encoding="utf-8")
    criteria = read_criteria(*REVIEW_CRITERIA_SOURCES)
    if len(criteria.encode("utf-8")) > MAX_STANDARDS_BYTES:
        raise CriteriaError(f"pinned review criteria exceed {MAX_STANDARDS_BYTES} bytes")
    if standards is not None:
        criteria += STANDARDS_SECTION + standards
    # The binding cap: read_standards applies the same limit only to bound the read.
    if len(criteria.encode("utf-8")) > MAX_STANDARDS_BYTES:
        raise pr_cli.InputError(f"combined review standards exceed {MAX_STANDARDS_BYTES} bytes")
    return harness + "\n# Review criteria\n\n" + criteria


def read_standards(path: str) -> str:
    """Return the operator standards file at the local ``path``; raise InputError if unusable.

    The message names the flag and the reason, never the file content.
    """
    try:
        with Path(path).open("rb") as handle:
            data = handle.read(MAX_STANDARDS_BYTES + 1)
    except FileNotFoundError:
        raise pr_cli.InputError("--standards file does not exist") from None
    except OSError:
        raise pr_cli.InputError("--standards file is not readable") from None
    if len(data) > MAX_STANDARDS_BYTES:
        raise pr_cli.InputError(f"--standards file exceeds {MAX_STANDARDS_BYTES} bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise pr_cli.InputError("--standards file is not valid UTF-8") from None
    if "\x00" in text:
        raise pr_cli.InputError("--standards file contains a NUL byte")
    if not text.strip():
        raise pr_cli.InputError("--standards file is empty")
    return text
