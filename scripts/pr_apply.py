#!/usr/bin/env python3
"""Apply a publish plan through the GitHub REST API.

This is the only module in the pipeline that writes. It takes the plan JSON
produced by ``pr_publish.py``, resolves every action into HTTP operations
(``pr_actions.py``), and executes them through an injected ``GitHubClient``.
Resolution rejects an unexpected plan before the first call.
"""

from __future__ import annotations

import os
import sys

import pr_actions
import pr_cli
import pr_github_client
from factory_github import send_operation
from pr_actions import ActionKind, PlanError
from pr_github_client import GraphQLRefused, Operation, WriteClient, WriteError

# --- Execution ---------------------------------------------------------------


def _apply_action(client: WriteClient, kind: str, operations: list[Operation]) -> dict:
    """Send one action's operations and return its result.

    The first failure stops the action. A GraphQL refusal that the kind's
    record accepts is no failure (decision D for an auto-merge enable).
    """
    record: ActionKind = pr_actions.KINDS[kind]
    if not operations and kind == "upsert_comment":
        return {"kind": kind, "ok": True, "detail": "comment is current"}
    sent: list[Operation] = []
    try:
        for operation in operations:
            send_operation(client, operation)
            sent.append(operation)
    except pr_github_client.FetchError as error:
        ok = False
        detail = f"{error} (HTTP {error.status})" if error.status is not None else str(error)
        if kind == "post_inline_review" and error.status == 422:
            return {"kind": kind, "ok": False, "detail": detail, "rejected": True}
    except GraphQLRefused as refused:
        accepted = record.refusal(refused.errors) if record.refusal is not None else None
        if accepted is not None:
            return {"kind": kind, "ok": True, **accepted}
        ok, detail = False, str(refused)
    except WriteError as error:
        ok, detail = False, str(error)
    else:
        ok, detail = True, record.detail(operations)
    return {"kind": kind, "ok": ok, "detail": detail, **record.written(sent)}


def _withheld(action: dict, results: list[dict]) -> str | None:
    """Why an action that depends on the earlier ones is not sent, or None.

    The kind's record holds the rule (``pr_actions.KINDS``).
    """
    rule = pr_actions.KINDS[action["kind"]].withheld
    if rule is None:
        return None
    return rule(action, {result["kind"] for result in results if not result["ok"]})


def apply_plan(plan: dict, client: WriteClient) -> list[dict]:
    """Apply every action in ``plan`` and return one result per action.

    A failed action does not stop the next one, except for the actions
    ``_withheld`` names; each of those yields a failed result instead.
    """
    resolved = pr_actions.resolve_plan(plan)
    fallbacks = [pr_actions.inline_fallback_operations(plan, action) for action, _ in resolved]
    results: list[dict] = []
    rejected = False
    for (action, operations), fallback in zip(resolved, fallbacks, strict=True):
        detail = _withheld(action, results)
        if detail is not None:
            results.append({"kind": action["kind"], "ok": False, "detail": detail})
            continue
        if rejected and fallback is not None:
            operations = fallback
        outcome = _apply_action(client, action["kind"], operations)
        rejected |= outcome.get("rejected") is True
        results.append(outcome)
    return results


def resolve_operations(plan: object) -> list[Operation]:
    """Resolve a plan into HTTP operations without sending anything."""
    resolved = pr_actions.resolve_plan(plan)
    return [operation for _, operations in resolved for operation in operations]


def report_failed(script: str, results: list[dict]) -> None:
    """One stderr line per failed result, so a log without the JSON names the cause.

    The detail holds the method, the API path and the HTTP status or GitHub's
    message, never a request body such as the sticky comment.
    """
    for result in results:
        if not result["ok"]:
            print(f"{script}: {result['kind']} failed: {result['detail']}", file=sys.stderr)


# --- CLI ---------------------------------------------------------------------

USAGE = f"""usage: pr_apply.py --plan FILE [--write]

Apply a pr_publish plan through the GitHub REST API. Without --write it prints
the resolved HTTP operations and makes no network call.

  --plan FILE   plan JSON from pr_publish.py
  --write       apply the plan; needs GITHUB_ACTIONS=true and GITHUB_TOKEN
  -h, --help    show this message

examples:
  python3 scripts/pr_apply.py --plan plan.json
  GITHUB_TOKEN=... python3 scripts/pr_apply.py --plan plan.json --write

{pr_cli.exit_help(0, 1, 2, 3, 5, 7)}
"""


def main(argv: list[str] | None = None, client: WriteClient | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    try:
        options = pr_cli.parse_flags(arguments, ("--plan",), ("--write",))
        if options is not None and options["plan"] is None:
            raise pr_cli.UsageError("--plan is required")
    except pr_cli.UsageError as error:
        return pr_cli.usage_failure("pr_apply.py", USAGE, error)
    if options is None:
        print(USAGE, end="")
        return pr_cli.EXIT_OK

    write = options["write"] is True
    token = os.environ.get("GITHUB_TOKEN") or None
    if write and os.environ.get("GITHUB_ACTIONS") != "true":
        print("pr_apply.py: --write is only available inside GitHub Actions", file=sys.stderr)
        return pr_cli.EXIT_OUTSIDE_ACTIONS
    if write and token is None:
        print("pr_apply.py: --write needs GITHUB_TOKEN", file=sys.stderr)
        return pr_cli.EXIT_MISSING_TOKEN

    try:
        plan = pr_cli.read_json_object(str(options["plan"]), "--plan")
        if not write:
            operations = resolve_operations(plan)
        else:
            results = apply_plan(plan, client or pr_github_client.GitHubClient(token))
    except (pr_cli.InputError, PlanError) as error:
        print(f"pr_apply.py: {error}", file=sys.stderr)
        return pr_cli.EXIT_BAD_INPUT

    if not write:
        pr_cli.print_json(
            {
                "schema_version": pr_actions.SCHEMA_VERSION,
                "repo": plan.get("repo"),
                "number": plan.get("number"),
                "status": plan.get("status"),
                "write": False,
                "operations": [operation.as_json() for operation in operations],
            }
        )
        return pr_cli.EXIT_OK

    ok = all(result["ok"] for result in results)
    pr_cli.print_json(
        {
            "schema_version": pr_actions.SCHEMA_VERSION,
            "repo": plan.get("repo"),
            "number": plan.get("number"),
            "write": True,
            "results": results,
            "ok": ok,
        }
    )
    report_failed("pr_apply.py", results)
    return pr_cli.EXIT_OK if ok else pr_cli.EXIT_ACTION_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
