"""The shape of the PR context: the record one fetch of a pull request produces.

``pr_github.py`` fills it, and the risk policy, the review and the publish plan
read it, passing it between workflow steps as ``context.json``. This module
owns what the record contains: every field with its type, the status
vocabularies, the caps and predicates on base contents, one strict builder and
one check that reports every problem it finds. It is a plain JSON dict, not a
class, because the record round-trips through a file. Additive fields keep
``SCHEMA_VERSION`` at 1.

The check returns findings and never raises. A finding names a field path and
the expected type or range, never a record value.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeGuard

from pr_github_client import REPO_PATTERN

SCHEMA_VERSION = 1

# --- Vocabulary --------------------------------------------------------------

PR_STATES = ("open", "closed")
DIFF_STATUSES = ("complete", "truncated", "unavailable")
DELTA_STATUSES = ("complete", "truncated")
LINKED_ISSUE_STATUSES = ("ok", "unavailable", "outside_author")
# The review verdicts and finding severities, mildest first, which a previous
# review in the context carries too.
VERDICTS = ("pass", "concerns", "block")
SEVERITIES = ("info", "warning", "blocker")
# GitHub reports three more file statuses than the fetcher keeps; it folds them
# into the statuses on the right.
STATUS_ALIASES = {"copied": "added", "changed": "modified", "unchanged": "modified"}
# What a context may carry, as wide as GitHub's own list: the fetcher emits the
# folded statuses only, but a context read from a file may hold the others.
FILE_STATUSES = frozenset({"added", "removed", "modified", "renamed", *STATUS_ALIASES})

# --- Caps --------------------------------------------------------------------

# The one cap on base contents: the fetcher stops at it and the review request
# keeps at most this much, so nothing is fetched only to be dropped.
DIFF_LIMIT = 400 * 1024
BASE_FILE_LIMIT = 20
BASE_BYTES_LIMIT = 100_000
BASE_PATH_LIMIT = 5000

# --- Sources -----------------------------------------------------------------

# The skills whose small edits stay medium (ADR-0025), read from the base commit
# into ``protected_skills_file``. A repository without the file protects every
# skill.
PROTECTED_SKILLS_PATH = ".github/protected-skills.txt"
# What a pull request may change and still merge itself (ADR-0044), read the
# same way into ``self_merge_paths_file``. Without the file nothing may.
SELF_MERGE_PATHS_PATH = ".github/self-merge-paths.txt"


def is_line_count(value: object) -> TypeGuard[int]:
    """Whether ``value`` is a usable additions or deletions count of a changed file."""
    return _is_integer(value) and value >= 0


def is_nonempty_string(value: object) -> bool:
    """Whether ``value`` is a string with at least one character."""
    return isinstance(value, str) and bool(value)


def wants_base_content(entry: dict) -> bool:
    """Whether a changed-file entry is one whose base content the review is sent."""
    return entry.get("status") in {"modified", "renamed"} and not entry.get("binary")


# --- Findings ----------------------------------------------------------------


@dataclass(frozen=True)
class Finding:
    """One problem in a context: where it is and what was expected there.

    ``path`` is the field name, then the entry index inside a list, then the
    entry's own field: ``("files", 3, "status")``. An empty path is the whole
    context. The expectation is a type or range, so no finding holds a value.
    """

    path: tuple[str | int, ...]
    expected: str

    def __str__(self) -> str:
        return f"{_render_path(self.path)}: expected {self.expected}"


def _render_path(path: tuple[str | int, ...]) -> str:
    rendered = ""
    for step in path:
        if isinstance(step, int):
            rendered += f"[{step}]"
        else:
            rendered += f".{step}" if rendered else step
    return rendered or "context"


# --- Field types -------------------------------------------------------------

_MISSING = object()


@dataclass(frozen=True)
class _Scalar:
    expected: str
    accepts: Callable[[object], bool]

    def findings(self, value: object, path: tuple[str | int, ...]) -> list[Finding]:
        return [] if self.accepts(value) else [Finding(path, self.expected)]


@dataclass(frozen=True)
class _ListOf:
    entry: _Scalar | _Object

    def findings(self, value: object, path: tuple[str | int, ...]) -> list[Finding]:
        if not isinstance(value, list):
            return [Finding(path, "a list")]
        return [
            finding
            for index, item in enumerate(value)
            for finding in self.entry.findings(item, (*path, index))
        ]


@dataclass(frozen=True)
class _Object:
    fields: dict[str, _Scalar | _ListOf | _Object]
    optional: frozenset[str] = frozenset()

    def findings(self, value: object, path: tuple[str | int, ...]) -> list[Finding]:
        if not isinstance(value, dict):
            return [Finding(path, "an object")]
        return [
            finding
            for name, kind in self.fields.items()
            if not (name in self.optional and name not in value)
            for finding in kind.findings(value.get(name, _MISSING), (*path, name))
        ]


def _is_string(value: object) -> bool:
    return isinstance(value, str)


def _is_boolean(value: object) -> bool:
    return isinstance(value, bool)


def _is_integer(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_positive_integer(value: object) -> bool:
    return _is_integer(value) and value > 0


def _is_repo(value: object) -> bool:
    return isinstance(value, str) and REPO_PATTERN.fullmatch(value) is not None


def _is_string_map(value: object) -> bool:
    return isinstance(value, dict) and all(
        isinstance(key, str) and isinstance(item, str) for key, item in value.items()
    )


def _is_line_map(value: object) -> bool:
    return isinstance(value, dict) and all(
        is_nonempty_string(path)
        and isinstance(lines, list)
        and all(_is_positive_integer(line) for line in lines)
        for path, lines in value.items()
    )


def _one_of(values: tuple[str, ...] | frozenset[str]) -> _Scalar:
    # Sorted for a frozenset so the finding text is stable.
    listed = values if isinstance(values, tuple) else tuple(sorted(values))
    # The str check comes first: ``in`` on a frozenset hashes the value, and a
    # list or dict read from a file would raise instead of becoming a finding.
    return _Scalar(
        f"one of {', '.join(listed)}", lambda value: isinstance(value, str) and value in values
    )


_STRING = _Scalar("a string", _is_string)
_NONEMPTY_STRING = _Scalar("a non-empty string", is_nonempty_string)
_STRING_OR_NULL = _Scalar("a string or null", lambda value: value is None or _is_string(value))
_BOOLEAN = _Scalar("a boolean", _is_boolean)

_FILE_ENTRY = _Object(
    {
        "path": _NONEMPTY_STRING,
        "status": _one_of(FILE_STATUSES),
        "additions": _Scalar("a non-negative integer", is_line_count),
        "deletions": _Scalar("a non-negative integer", is_line_count),
        "binary": _BOOLEAN,
        "renamed_from": _Scalar(
            "a non-empty string or null", lambda value: value is None or is_nonempty_string(value)
        ),
    }
)
_COMMENT_ENTRY = _Object(
    {
        "id": _Scalar("an integer", _is_integer),
        "body": _STRING,
        "author": _STRING,
        "author_association": _STRING,
    }
)
_LINKED_ISSUE_ENTRY = _Object(
    {
        "number": _Scalar("a positive integer", _is_positive_integer),
        "status": _one_of(LINKED_ISSUE_STATUSES),
        "title": _STRING,
        "body": _STRING,
        "brief": _STRING,
    }
)
_PREVIOUS_FINDING = _Object(
    {
        "path": _STRING,
        "line": _Scalar(
            "a positive integer or null", lambda v: v is None or _is_positive_integer(v)
        ),
        "severity": _one_of(SEVERITIES),
        "message": _STRING,
        "suggestion": _STRING,
    }
)
# The bot's review of an earlier head and the diff since; absent on a first review.
_PREVIOUS_REVIEW = _Object(
    {
        "head_sha": _NONEMPTY_STRING,
        "verdict": _one_of(VERDICTS),
        "findings": _ListOf(_PREVIOUS_FINDING),
        "delta": _STRING,
        "delta_status": _one_of(DELTA_STATUSES),
        "changed_lines": _Scalar(
            "an object mapping paths to lists of positive integers", _is_line_map
        ),
    },
    optional=frozenset({"changed_lines"}),
)

# Every field of the context. A field list here is the whole contract: the
# fetcher builds through ``build_context``, whose parameters follow it.
_CONTEXT = _Object(
    {
        "schema_version": _Scalar(
            f"the integer {SCHEMA_VERSION}", lambda v: v == SCHEMA_VERSION and _is_integer(v)
        ),
        "repo": _Scalar("a string as OWNER/REPO", _is_repo),
        "number": _Scalar("a positive integer", _is_positive_integer),
        "title": _STRING,
        "body": _STRING,
        "author": _STRING,
        "state": _one_of(PR_STATES),
        "head_sha": _NONEMPTY_STRING,
        "head_ref": _STRING,
        "base_ref": _STRING,
        "default_branch": _STRING,
        "draft": _BOOLEAN,
        "fork": _BOOLEAN,
        "node_id": _NONEMPTY_STRING,
        "mergeable": _Scalar(
            "a boolean or null", lambda value: value is None or _is_boolean(value)
        ),
        "auto_merge_active": _BOOLEAN,
        "labels": _ListOf(_STRING),
        "files": _ListOf(_FILE_ENTRY),
        "diff": _STRING,
        "diff_status": _one_of(DIFF_STATUSES),
        "base_files": _Scalar("an object mapping strings to strings", _is_string_map),
        "base_paths": _ListOf(_STRING),
        "base_paths_truncated": _BOOLEAN,
        "comments": _ListOf(_COMMENT_ENTRY),
        "reviews": _Object({"changes_requested": _BOOLEAN, "inline_review_on_head": _BOOLEAN}),
        "protected_skills_file": _STRING_OR_NULL,
        # Optional: a run of an older pin wrote none, and its readers go on.
        "self_merge_paths_file": _STRING_OR_NULL,
        "linked_issues": _ListOf(_LINKED_ISSUE_ENTRY),
        # Whether the maintainer's own label event added the `human:released`
        # the pull request carries (pr_release.py, issue #1199).
        "human_released": _BOOLEAN,
        "previous_review": _PREVIOUS_REVIEW,
    },
    optional=frozenset({"linked_issues", "previous_review", "self_merge_paths_file"}),
)

FIELDS = tuple(_CONTEXT.fields)
OPTIONAL_FIELDS = _CONTEXT.optional


# --- Public interface --------------------------------------------------------


def build_context(
    *,
    repo: str,
    number: int,
    title: str,
    body: str,
    author: str,
    state: str,
    head_sha: str,
    head_ref: str,
    base_ref: str,
    default_branch: str,
    draft: bool,
    fork: bool,
    node_id: str,
    mergeable: bool | None,
    auto_merge_active: bool,
    labels: list[str],
    files: list[dict],
    diff: str,
    diff_status: str,
    base_files: dict[str, str],
    base_paths: list[str],
    base_paths_truncated: bool,
    comments: list[dict],
    reviews: dict,
    protected_skills_file: str | None,
    human_released: bool,
    self_merge_paths_file: str | None = None,
    linked_issues: list[dict] | None = None,
    previous_review: dict | None = None,
) -> dict:
    """The PR context for these values; ``linked_issues`` and ``previous_review`` are
    left out when ``None``.

    Every other field is required, so a field added to the shape makes each producer
    fail to build until it supplies it. The builder does not validate: run
    ``check_context`` on a context that crosses a file boundary.
    """
    context = {
        "schema_version": SCHEMA_VERSION,
        "repo": repo,
        "number": number,
        "title": title,
        "body": body,
        "author": author,
        "state": state,
        "head_sha": head_sha,
        "head_ref": head_ref,
        "base_ref": base_ref,
        "default_branch": default_branch,
        "draft": draft,
        "fork": fork,
        "node_id": node_id,
        "mergeable": mergeable,
        "auto_merge_active": auto_merge_active,
        "labels": labels,
        "files": files,
        "diff": diff,
        "diff_status": diff_status,
        "base_files": base_files,
        "base_paths": base_paths,
        "base_paths_truncated": base_paths_truncated,
        "comments": comments,
        "reviews": reviews,
        "protected_skills_file": protected_skills_file,
        "self_merge_paths_file": self_merge_paths_file,
        "human_released": human_released,
    }
    if linked_issues is not None:
        context["linked_issues"] = linked_issues
    if previous_review is not None:
        context["previous_review"] = previous_review
    return context


def check_context(context: object) -> list[Finding]:
    """Every problem in ``context``, as findings; empty when it fits the shape.

    Fields the shape does not list are ignored, so a newer fetcher's record
    still passes an older consumer.
    """
    return _CONTEXT.findings(context, ())


def describe_findings(findings: list[Finding]) -> str:
    """One message naming every finding, for a caller that rejects the context."""
    return "context does not match the PR context shape: " + "; ".join(
        str(finding) for finding in findings
    )
