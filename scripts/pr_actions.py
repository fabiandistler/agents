"""Resolve a publish plan into the GitHub REST operations it means.

Each plan action maps to a fixed set of HTTP requests here; ``pr_apply.py``
sends them. A plan that names an unsupported action, an unknown label, or
anyone but the maintainer is rejected while resolving, before the first call,
so an unexpected plan can never half-apply.
"""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass

import pr_auto_merge
import pr_github_client
import pr_verdict_status
from factory_github import create_label_operation
from pr_github_client import GRAPHQL_PATH, Operation, WriteError
from pr_labels import AUTO_MERGE_BOT, LABELS, MAINTAINER_LOGIN

SCHEMA_VERSION = 1

# GitHub has no REST endpoint for auto-merge; both writes are GraphQL mutations
# to pr_github_client.GRAPHQL_PATH. The merge method is fixed to a merge commit.
# The enable mutation has no field for deleting the branch; who deletes it after the
# merge: docs/agents/pr-review-auto-merge.md, "After a bot merge".
MERGE_METHODS = {"merge": "MERGE"}
ENABLE_AUTO_MERGE = """
mutation(
  $pullRequestId: ID!, $mergeMethod: PullRequestMergeMethod!, $expectedHeadOid: GitObjectID!
) {
  enablePullRequestAutoMerge(input: {
    pullRequestId: $pullRequestId, mergeMethod: $mergeMethod, expectedHeadOid: $expectedHeadOid
  }) { clientMutationId }
}
""".strip()
DISABLE_AUTO_MERGE = """
mutation($pullRequestId: ID!) {
  disablePullRequestAutoMerge(input: {pullRequestId: $pullRequestId}) { clientMutationId }
}
""".strip()
HEAD_SHA_PATTERN = re.compile(r"[0-9a-f]{7,64}")


class PlanError(ValueError):
    """The plan is malformed or names an action the writer must not perform."""


# --- Plan validation ---------------------------------------------------------


def _validate_plan(plan: object) -> dict:
    if not isinstance(plan, dict):
        raise PlanError("plan is not a JSON object")
    if plan.get("schema_version", SCHEMA_VERSION) != SCHEMA_VERSION:
        raise PlanError("plan has an unsupported schema_version")
    repo = plan.get("repo")
    if not isinstance(repo, str) or not pr_github_client.REPO_PATTERN.fullmatch(repo):
        raise PlanError("plan repo must be OWNER/REPO")
    number = plan.get("number")
    if isinstance(number, bool) or not isinstance(number, int) or number <= 0:
        raise PlanError("plan is missing a positive integer number")
    if plan.get("status") not in ("planned", "aborted"):
        raise PlanError("plan status must be planned or aborted")
    actions = plan.get("actions")
    if not isinstance(actions, list):
        raise PlanError("plan actions must be a list")
    if not all(isinstance(action, dict) for action in actions):
        raise PlanError("every plan action must be a JSON object")
    return plan


def _string_list(value: object, name: str) -> list[str]:
    if not isinstance(value, list):
        raise PlanError(f"{name} must be a list")
    items: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise PlanError(f"{name} must contain non-empty strings")
        items.append(item)
    return items


# --- Action resolution -------------------------------------------------------


def _label_operations(plan: dict, action: dict) -> list[Operation]:
    add = _string_list(action.get("add"), "set_labels add")
    remove = _string_list(action.get("remove"), "set_labels remove")
    unknown = sorted(label for label in add if label not in LABELS)
    if unknown:
        raise PlanError(f"set_labels cannot create an unknown label: {unknown[0]}")
    overlap = sorted(set(add) & set(remove))
    if overlap:
        raise PlanError(f"set_labels both adds and removes {overlap[0]}")

    repo = plan["repo"]
    number = plan["number"]
    operations: list[Operation] = []
    for label in dict.fromkeys(add):
        operations.append(create_label_operation(repo, label, *LABELS[label]))
    if add:
        operations.append(
            Operation(
                kind="set_labels",
                method="POST",
                path=f"/repos/{repo}/issues/{number}/labels",
                payload={"labels": list(dict.fromkeys(add))},
            )
        )
    for label in dict.fromkeys(remove):
        quoted = urllib.parse.quote(label, safe="")
        operations.append(
            Operation(
                kind="set_labels",
                method="DELETE",
                path=f"/repos/{repo}/issues/{number}/labels/{quoted}",
                tolerate="missing",
            )
        )
    return operations


def _comment_operations(plan: dict, action: dict) -> list[Operation]:
    body = action.get("body")
    if not isinstance(body, str) or not body.strip():
        raise PlanError("upsert_comment needs a non-empty body")
    comment_id = action.get("comment_id")
    if action.get("unchanged") is True:
        return []
    if comment_id is None:
        return [
            Operation(
                kind="upsert_comment",
                method="POST",
                path=f"/repos/{plan['repo']}/issues/{plan['number']}/comments",
                payload={"body": body},
            )
        ]
    if isinstance(comment_id, bool) or not isinstance(comment_id, int) or comment_id <= 0:
        raise PlanError("upsert_comment comment_id must be a positive integer or null")
    return [
        Operation(
            kind="upsert_comment",
            method="PATCH",
            path=f"/repos/{plan['repo']}/issues/comments/{comment_id}",
            payload={"body": body},
        )
    ]


def _comment_fallback(plan: dict, action: dict) -> tuple[str, list[Operation]] | None:
    """Resolve the alternate sticky comment before the writer makes any requests."""
    if "fallback_body" not in action:
        return None
    alternate = {
        **action,
        "body": action["fallback_body"],
        "unchanged": action.get("fallback_unchanged"),
    }
    return "post_inline_review", _comment_operations(plan, alternate)


def _inline_review_operations(plan: dict, action: dict) -> list[Operation]:
    head = plan.get("head_sha")
    if not isinstance(head, str) or not HEAD_SHA_PATTERN.fullmatch(head):
        raise PlanError("post_inline_review needs the assessed head SHA")
    comments = action.get("comments")
    if not isinstance(comments, list) or not comments or not all(map(_inline_comment, comments)):
        raise PlanError("post_inline_review needs comments with a path, line and body")
    return [
        Operation(
            kind="post_inline_review",
            method="POST",
            path=f"/repos/{plan['repo']}/pulls/{plan['number']}/reviews",
            payload={
                "commit_id": head,
                "event": "COMMENT",
                "body": "Automated review findings.",
                "comments": [
                    {"path": c["path"], "line": c["line"], "side": "RIGHT", "body": c["body"]}
                    for c in comments
                ],
            },
        )
    ]


def _inline_comment(comment: object) -> bool:
    if not isinstance(comment, dict):
        return False
    line = comment.get("line")
    return (
        type(line) is int
        and line > 0
        and all(
            isinstance(value, str) and value.strip()
            for value in (comment.get("path"), comment.get("body"))
        )
    )


def _maintainer(action: dict) -> str:
    login = action.get("login")
    if login != MAINTAINER_LOGIN:
        raise PlanError(f"{action['kind']} refuses any login other than {MAINTAINER_LOGIN}")
    return MAINTAINER_LOGIN


def _request_reviewer_operations(plan: dict, action: dict) -> list[Operation]:
    return [
        Operation(
            kind="request_reviewer",
            method="POST",
            path=f"/repos/{plan['repo']}/pulls/{plan['number']}/requested_reviewers",
            payload={"reviewers": [_maintainer(action)]},
        )
    ]


def _assign_operations(plan: dict, action: dict) -> list[Operation]:
    return [
        Operation(
            kind="assign",
            method="POST",
            path=f"/repos/{plan['repo']}/issues/{plan['number']}/assignees",
            payload={"assignees": [_maintainer(action)]},
        )
    ]


def _node_id(action: dict) -> str:
    node_id = action.get("pull_request_id")
    if not isinstance(node_id, str) or not node_id:
        raise PlanError(f"{action['kind']} needs the pull request node id")
    return node_id


def _graphql_operation(kind: str, query: str, variables: dict[str, object]) -> list[Operation]:
    return [
        Operation(
            kind=kind,
            method="POST",
            path=GRAPHQL_PATH,
            payload={"query": query, "variables": variables},
        )
    ]


def _enable_auto_merge_operations(plan: dict, action: dict) -> list[Operation]:
    node_id = _node_id(action)
    method = action.get("method")
    if method not in MERGE_METHODS:
        raise PlanError(f"enable_auto_merge accepts only the methods {sorted(MERGE_METHODS)}")
    head = action.get("expected_head_oid")
    if not isinstance(head, str) or not HEAD_SHA_PATTERN.fullmatch(head):
        raise PlanError("enable_auto_merge needs expected_head_oid as a commit SHA")
    if head != plan.get("head_sha"):
        raise PlanError("enable_auto_merge must pin the head commit the plan assessed")
    variables: dict[str, object] = {
        "pullRequestId": node_id,
        "mergeMethod": MERGE_METHODS[method],
        "expectedHeadOid": head,
    }
    return _graphql_operation("enable_auto_merge", ENABLE_AUTO_MERGE, variables)


def _disable_auto_merge_operations(plan: dict, action: dict) -> list[Operation]:
    variables: dict[str, object] = {"pullRequestId": _node_id(action)}
    return _graphql_operation("disable_auto_merge", DISABLE_AUTO_MERGE, variables)


def _status_operations(plan: dict, action: dict) -> list[Operation]:
    # The job holds `statuses: write`, which could set any context on any
    # commit; the plan may set one context, on the head it assessed.
    sha = action.get("sha")
    if not isinstance(sha, str) or not HEAD_SHA_PATTERN.fullmatch(sha):
        raise PlanError("set_status needs sha as a commit SHA")
    if sha != plan.get("head_sha"):
        raise PlanError("set_status must target the head commit the plan assessed")
    if action.get("context") != pr_verdict_status.CONTEXT:
        raise PlanError(f"set_status may only set the context {pr_verdict_status.CONTEXT}")
    state = action.get("state")
    if state not in pr_verdict_status.STATES:
        raise PlanError(f"set_status accepts only the states {list(pr_verdict_status.STATES)}")
    description = action.get("description")
    if (
        not isinstance(description, str)
        or not description.strip()
        or len(description) > pr_verdict_status.MAX_DESCRIPTION
    ):
        raise PlanError(
            "set_status needs a description of at most "
            f"{pr_verdict_status.MAX_DESCRIPTION} characters"
        )
    if state == "failure" and not description.startswith(pr_verdict_status.GATE_PREFIX):
        raise PlanError(
            f"set_status sets failure only for the review gate ({pr_verdict_status.GATE_PREFIX!r})"
        )
    payload: dict[str, object] = {
        "state": state,
        "context": pr_verdict_status.CONTEXT,
        "description": description,
    }
    target_url = action.get("target_url")
    if target_url is not None:
        if not isinstance(target_url, str) or not target_url.startswith("https://"):
            raise PlanError("set_status target_url must be an https URL or null")
        payload["target_url"] = target_url
    return [
        Operation(
            kind="set_status",
            method="POST",
            path=f"/repos/{plan['repo']}/statuses/{sha}",
            payload=payload,
        )
    ]


# --- Result details and withhold rules ---------------------------------------


def _label_detail(operations: list[Operation]) -> str:
    created = sum(1 for operation in operations if operation.tolerate == "already_exists")
    added = sum(
        1 for operation in operations if operation.method == "POST" and operation.tolerate is None
    )
    removed = sum(1 for operation in operations if operation.method == "DELETE")
    return f"created {created}, added {added}, removed {removed}"


def _written_labels(sent: list[Operation]) -> dict[str, object]:
    """The labels the sent operations put on or took off the pull request.

    A failure stops the action, so they can be fewer than the plan asked for.
    """
    added: list[str] = []
    removed: list[str] = []
    for operation in sent:
        if operation.method == "DELETE":
            removed.append(urllib.parse.unquote(operation.path.rsplit("/", 1)[-1]))
        elif operation.tolerate is None and operation.payload is not None:
            labels = operation.payload["labels"]
            if not isinstance(labels, list):  # pragma: no cover - the resolver builds a list
                raise WriteError("set_labels sent a label payload that is not a list")
            added.extend(str(label) for label in labels)
    return {"added": added, "removed": removed}


def _comment_detail(operations: list[Operation]) -> str:
    if not operations:
        return "comment is current"
    if operations[0].method == "PATCH":
        return f"updated comment {operations[0].path.rsplit('/', 1)[-1]}"
    return "posted a comment"


def _status_detail(operations: list[Operation]) -> str:
    return f"set {pr_verdict_status.CONTEXT} to {(operations[0].payload or {})['state']}"


# A green set_status and an auto-merge enable each let the merge go ahead, so a
# run that failed to publish its verdict sends neither; the red job is the
# signal, and re-running it sends them. A refused enable leaves auto-merge off,
# the safe side, so it does not withhold the status; it stays a failed result.
# Removing auto-merge:bot after a failed disable would leave an armed
# auto-merge that every later run takes for a human's, so the label stays for
# the next run to retry the disable. A failed inline review blocks neither: its
# sticky fallback then lists every finding, and a failed sticky write still does.


def _status_withheld(action: dict, failed: set[str]) -> str | None:
    if failed - {"enable_auto_merge", "post_inline_review"} and action.get("state") == "success":
        return "not set: an earlier action failed, so the verdict is not published"
    return None


def _enable_withheld(action: dict, failed: set[str]) -> str | None:
    if failed - {"post_inline_review"}:
        return "not sent: an earlier action failed, so auto-merge stays off"
    return None


def _labels_withheld(action: dict, failed: set[str]) -> str | None:
    if "disable_auto_merge" in failed and AUTO_MERGE_BOT in action.get("remove", []):
        return f"not sent: the disable failed, so {AUTO_MERGE_BOT} stays for the next run"
    return None


def _no_fields(_sent: list[Operation]) -> dict[str, object]:
    return {}


@dataclass(frozen=True)
class ActionKind:
    """What the writer needs to know about one action kind.

    ``resolve`` turns a plan action into operations; ``detail`` names the sent
    operations in one result line; ``withheld`` gives the reason the action is
    not sent after the failed kinds so far, or None. ``fallback`` resolves alternate
    operations when its named prerequisite failed. ``written`` adds result
    fields from the operations sent before success or failure; ``refusal``
    turns a GraphQL refusal into the fields of a result that is no failure,
    or None to keep it a failure.
    """

    resolve: Callable[[dict, dict], list[Operation]]
    detail: Callable[[list[Operation]], str]
    withheld: Callable[[dict, set[str]], str | None] | None = None
    written: Callable[[list[Operation]], dict[str, object]] = _no_fields
    refusal: Callable[[object], dict[str, object] | None] | None = None
    fallback: Callable[[dict, dict], tuple[str, list[Operation]] | None] | None = None


# Every action kind a plan may carry. A kind missing here is refused before
# the first call. The write order is pr_plan's.
KINDS: dict[str, ActionKind] = {
    "set_labels": ActionKind(
        _label_operations, _label_detail, withheld=_labels_withheld, written=_written_labels
    ),
    "post_inline_review": ActionKind(
        _inline_review_operations, lambda _operations: "posted an inline review"
    ),
    "upsert_comment": ActionKind(_comment_operations, _comment_detail, fallback=_comment_fallback),
    "request_reviewer": ActionKind(
        _request_reviewer_operations, lambda _operations: f"requested {MAINTAINER_LOGIN}"
    ),
    "assign": ActionKind(_assign_operations, lambda _operations: f"assigned {MAINTAINER_LOGIN}"),
    "enable_auto_merge": ActionKind(
        _enable_auto_merge_operations,
        lambda _operations: "enabled auto-merge with a merge commit",
        withheld=_enable_withheld,
        written=pr_auto_merge.enable_written,
        refusal=pr_auto_merge.enable_refusal,
    ),
    "disable_auto_merge": ActionKind(
        _disable_auto_merge_operations, lambda _operations: "disabled auto-merge"
    ),
    "set_status": ActionKind(_status_operations, _status_detail, withheld=_status_withheld),
}


def _resolve_action(plan: dict, action: dict) -> list[Operation]:
    kind = action.get("kind")
    record = KINDS.get(kind) if isinstance(kind, str) else None
    if record is None:
        raise PlanError(f"unsupported action kind: {kind}")
    return record.resolve(plan, action)


def resolve_plan(plan: object) -> list[tuple[dict, list[Operation]]]:
    """Validate ``plan`` and pair each action with its operations; an aborted plan has none."""
    validated = _validate_plan(plan)
    if validated["status"] == "aborted":
        return []
    return [(action, _resolve_action(validated, action)) for action in validated["actions"]]
