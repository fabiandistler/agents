"""Block coding agents from adding `human:released`: the merge guard's label checks.

`human:released` releases a pull request the ADR-0032 review gate holds, and
only the maintainer releases. An agent session under the maintainer's token
looks like the maintainer to GitHub, so `scripts/pr_merge_guard.py` runs these
checks on every tool call it sees. They parse no shell: the merge guard hands
them flag values, the method and path of a REST call, and the texts it sends.

Blocked: `gh pr edit` and `gh issue edit` with `--add-label`, `gh pr create
--label`; `gh api` or `curl` POST, PUT or PATCH to `repos/<o>/<r>/issues/<n>` or
its `/labels` whose arguments or body file name the label; and any tool call
whose `labels` argument names it, unless the tool name ends in `remove_label` or
`remove_labels`.

Allowed: removing the label, any other label, reads, and creating, editing or
deleting the label definition (`repos/<o>/<r>/labels`).

Gap: GraphQL mutations that take label node IDs (`addLabelsToLabelable`,
`labelIds` on `updateIssue`/`updatePullRequest`/`createIssue`).
Without network access the guard cannot tell which label an ID names. Stdlib-only.
"""

from __future__ import annotations

import re
from collections.abc import Callable

# The merge guard's flag parser: values of the named flags in an argument list.
FlagValues = Callable[[list[str], set[str]], list[str]]

RELEASE_REASON = (
    "Blocked by pr_merge_guard: {what}. `human:released` releases a pull request "
    "the review gate holds (ADR-0032), and only the maintainer releases. Stop here "
    "and ask the user to read the review and add the label. Do not retry or work "
    "around this check."
)
ISSUE_LABELS_PATH = re.compile(r"(?:^|/)repos/[^/\s]+/[^/\s]+/issues/[^/\s]+(?:/labels)?/?$")
RELEASE_LABEL = re.compile(r"human(?::|%3A)released", re.IGNORECASE)
# Fallback for shell text the lexer rejects (an unbalanced quote).
LABEL_FLAG_TEXT = re.compile(r"--(?:add-)?label\b[^\n;|&]*human:released", re.IGNORECASE)
# A tool that only removes labels, such as `mcp__gh__remove_label`.
REMOVE_LABELS_TOOL = re.compile(r"(?:^|_)remove_labels?$", re.IGNORECASE)


class ReleaseReason(str):
    """A block reason for adding `human:released`, shown with RELEASE_REASON."""


def labels_write(method: str, path: str) -> bool:
    """Whether a REST call can set labels on an issue or pull request."""
    return method in {"POST", "PUT", "PATCH"} and bool(ISSUE_LABELS_PATH.search(path))


def check_texts(texts: list[str], what: str) -> ReleaseReason | None:
    """Block a labels write whose arguments or body name the label."""
    if any(RELEASE_LABEL.search(text) for text in texts):
        return ReleaseReason(f"{what} adds the label `human:released`")
    return None


def check_label_values(values: list[str], what: str) -> ReleaseReason | None:
    """Block when one value, or one item of a comma-separated value, is the label."""
    labels = [label.strip() for value in values for label in value.split(",")]
    if any(RELEASE_LABEL.fullmatch(label) for label in labels):
        return ReleaseReason(f"{what} adds the label `human:released`")
    return None


def check_gh(words: list[str], args: list[str], flag_values: FlagValues) -> ReleaseReason | None:
    """`gh pr|issue edit --add-label` and `gh pr|issue create --label`."""
    if words[:2] in (["pr", "edit"], ["issue", "edit"]):
        return check_label_values(flag_values(args, {"--add-label"}), f"`gh {words[0]} edit`")
    if words[:2] in (["pr", "create"], ["issue", "create"]):
        return check_label_values(flag_values(args, {"--label", "-l"}), f"`gh {words[0]} create`")
    return None


def check_tool_input(tool: str, tool_input: dict) -> ReleaseReason | None:
    """A tool call (MCP or other) whose `labels` argument names the label."""
    labels = tool_input.get("labels")
    if isinstance(labels, str):
        labels = [labels]
    if not isinstance(labels, list) or REMOVE_LABELS_TOOL.search(tool):
        return None
    values = [label for label in labels if isinstance(label, str)]
    return check_label_values(values, f"the tool `{tool}`")


def check_fallback(text: str) -> ReleaseReason | None:
    if LABEL_FLAG_TEXT.search(text):
        return ReleaseReason("a `gh` call adds the label `human:released`")
    return None
