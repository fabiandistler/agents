"""Shared PR context builders for the tests (test_pr_*.py).

``make_context`` builds a complete context through ``pr_context.build_context``,
so its defaults pass ``pr_context.check_context`` and a field added to the shape
fails every test until the defaults supply it. Override a field with a keyword;
pass ``MISSING`` to leave one out and build a malformed context::

    make_context(labels=["risk:low"])
    make_context(head_sha=MISSING)
"""

from __future__ import annotations

import difflib
from typing import Any

from pr_context import build_context

# The marker that removes a field from the context; no real field value is this.
MISSING = object()


def file_entry(
    path: str,
    *,
    status: str = "modified",
    additions: int = 1,
    deletions: int = 0,
    binary: bool = False,
    renamed_from: str | None = None,
) -> dict:
    """A changed-file entry of a context with every field set."""
    return {
        "path": path,
        "status": status,
        "additions": additions,
        "deletions": deletions,
        "binary": binary,
        "renamed_from": renamed_from,
    }


def file_edit(path: str, base: str, new: str) -> tuple[dict, str]:
    """The file entry and the GitHub-style diff section of one modified file."""
    lines = list(
        difflib.unified_diff(
            base.split("\n"), new.split("\n"), f"a/{path}", f"b/{path}", lineterm=""
        )
    )
    body = [line for line in lines[2:] if not line.startswith("@@")]
    entry = file_entry(
        path,
        additions=sum(line.startswith("+") for line in body),
        deletions=sum(line.startswith("-") for line in body),
    )
    header = f"diff --git a/{path} b/{path}\nindex 1111111..2222222 100644\n"
    return entry, header + "\n".join(lines) + "\n"


def make_context(**overrides: object) -> dict:
    """An open, docs-only pull request context that passes ``check_context``.

    ``linked_issues`` and ``previous_review`` are absent by default, as the fetcher
    leaves them out unless asked. A field name the shape does not have raises ``TypeError``.
    """
    defaults = _default_fields()
    removed = [name for name, value in overrides.items() if value is MISSING]
    # The builder needs every field, so a removed one is built and dropped after.
    fields: dict[str, Any] = {
        **defaults,
        **overrides,
        **{name: defaults.get(name) for name in removed},
    }
    context = build_context(**fields)
    for name in removed:
        # ``linked_issues`` is already absent when it is built as None.
        context.pop(name, None)
    return context


def _default_fields() -> dict[str, Any]:
    # Built per call so no test shares or mutates another's lists and dicts.
    return {
        "repo": "fabiandistler/agents",
        "number": 42,
        "title": "A change",
        "body": "",
        "author": "someone-else",
        "state": "open",
        "head_sha": "abc1234",
        "head_ref": "fix/x",
        "base_ref": "main",
        "default_branch": "main",
        "draft": False,
        "fork": False,
        "node_id": "PR_kwDOtest42",
        "mergeable": True,
        "auto_merge_active": False,
        "labels": [],
        "files": [file_entry("docs/guide.md")],
        "diff": "",
        "diff_status": "complete",
        "base_files": {},
        "base_paths": [],
        "base_paths_truncated": False,
        "comments": [],
        "reviews": {"changes_requested": False, "inline_review_on_head": False},
        # No list: every skill is protected, as in a repository without one.
        "protected_skills_file": None,
        # Frees the default file, so the default pull request merges itself.
        "self_merge_paths_file": "docs/*\n",
        "human_released": False,
    }
