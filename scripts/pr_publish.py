#!/usr/bin/env python3
"""Publish the review of one pull request: plan it, and with --write apply it.

The command reads the risk decision and the review artifact, plans the labels,
the sticky comment, the reviewer, the auto-merge decision and the
`pr-review/verdict` commit status (``pr_plan.py``), and with ``--write``
re-fetches the pull request and applies the fresh plan through ``pr_apply.py``.
Without ``--write`` nothing is written.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pr_apply
import pr_auto_merge
import pr_cli
import pr_github
import pr_github_client
import pr_plan
import pr_skip
import pr_summary
import pr_verdict_status
from pr_review_claude import PROVIDER_LIMIT_STATUSES

AUTO_MERGE_ENV = "PR_AUTO_MERGE"
# Starts the one ::error:: line an exit 8 from a provider limit prints; the Fix
# task reads it from the check-run annotations and files no issue (ADR-0016).
PROVIDER_LIMIT_PREFIX = "REVIEW UNAVAILABLE: provider limit"


def _dispatched() -> bool:
    """Whether a `workflow_dispatch` run made the review, as the retry sweep does (ADR-0029)."""
    return os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"


def publish_live(
    repo: str,
    number: int,
    assessment: dict,
    review: dict,
    write: bool = False,
    client=None,
    status_url: str | None = None,
):
    """Fetch, plan and optionally apply one pull request.

    Without ``write`` the return value is the plan. With ``write`` it is the
    plan when the plan aborts, otherwise the results wrapper. When GitHub
    refuses to arm auto-merge because the pull request is already mergeable or
    has a failing check, the wrapper gains ``follow_up``: a replan from a third
    fetch that drops the bot's label, asks for a human and says so in the
    comment (decision D).
    ``client`` is a ``GitHubClient`` or a fake implementing
    ``get/post/patch/delete``; the fetches and the writes use it, so tests
    never touch the network. ``status_url`` is the run page the verdict status
    links to.
    """
    assessment = pr_plan.validate_assessment(assessment)
    review = pr_plan.validate_review(review)
    token = _token(write, client)

    context = pr_github.fetch_context(repo, number, token=token, client=client)
    plan = pr_plan.plan_publish(
        context,
        assessment,
        review,
        auto_merge=os.environ.get(AUTO_MERGE_ENV),
        status_url=status_url,
        skip_prefixes=pr_skip.prefixes_from_env(),
        dispatched=_dispatched(),
    )
    if not write or plan["status"] == "aborted":
        return plan

    fresh = pr_github.fetch_context(repo, number, token=token, client=client)
    plan = pr_plan.plan_publish(
        fresh,
        assessment,
        review,
        auto_merge=os.environ.get(AUTO_MERGE_ENV),
        status_url=status_url,
        skip_prefixes=pr_skip.prefixes_from_env(),
        dispatched=_dispatched(),
    )
    if plan["status"] == "aborted":
        return plan
    applied = _apply(plan, token, client)
    outcomes = {pr_auto_merge.AutoMergeOutcome.of(result) for result in applied["results"]}
    if pr_auto_merge.AutoMergeOutcome.REFUSED not in outcomes:
        return applied

    after = pr_github.fetch_context(repo, number, token=token, client=client)
    inline_failed = any(
        item["kind"] == "post_inline_review" and not item["ok"] for item in applied["results"]
    )
    follow_up = pr_plan.plan_publish(
        after,
        assessment,
        {**review, "inline_failed": inline_failed},
        auto_merge=os.environ.get(AUTO_MERGE_ENV),
        auto_merge_refused=True,
        status_url=status_url,
        skip_prefixes=pr_skip.prefixes_from_env(),
        dispatched=_dispatched(),
    )
    if follow_up["status"] == "aborted":
        return {**applied, "follow_up": {"plan": follow_up, "results": []}}
    results = pr_apply.apply_plan(follow_up, _writer(token, client))
    return {
        **applied,
        "follow_up": {"plan": follow_up, "results": results},
        "ok": applied["ok"] and all(result["ok"] for result in results),
    }


def hold_live(repo: str, number: int, event: str, write: bool = False, client=None):
    """Fetch, plan and optionally apply the auto-merge hold of one pull request.

    The hold needs no review: the workflow runs it on every push and when
    ``do-not-merge`` is added; ``event`` names which (``pr_plan.HOLD_EVENTS``).
    Return values follow ``publish_live``.
    """
    token = _token(write, client)
    plan = pr_plan.plan_hold(
        pr_github.fetch_context(repo, number, token=token, client=client),
        event,
        skip_prefixes=pr_skip.prefixes_from_env(),
    )
    if not write or plan["status"] == "aborted":
        return plan
    return _apply(plan, token, client)


def release_live(
    repo: str, number: int, write: bool = False, client=None, status_url: str | None = None
):
    """Fetch, plan and optionally apply the review gate after a ``human:released`` label.

    Runs no review: the verdict comes from the head's ``pr-review/verdict``
    status (``pr_plan.plan_release``). Return values follow ``publish_live``.
    """
    token = _token(write, client)
    context = pr_github.fetch_context(repo, number, token=token, client=client)
    status = _verdict_status(_writer(token, client), repo, context["head_sha"])
    plan = pr_plan.plan_release(context, status, status_url)
    if not write or plan["status"] == "aborted":
        return plan
    return _apply(plan, token, client)


def _verdict_status(client, repo: str, sha: str) -> dict | None:
    """The latest ``pr-review/verdict`` status on ``sha``; None when it has none."""
    path = f"/repos/{repo}/commits/{sha}/status"
    combined = pr_github_client.get_json(client, path, params={"per_page": 100})
    statuses = combined.get("statuses") if isinstance(combined, dict) else None
    if not isinstance(statuses, list):
        raise pr_github_client.FetchError(f"GitHub API returned an unexpected payload for {path}")
    found = [
        s for s in statuses if isinstance(s, dict) and s.get("context") == pr_verdict_status.CONTEXT
    ]
    return found[0] if found else None


def _token(write: bool, client) -> str | None:
    token = os.environ.get("GITHUB_TOKEN") or None
    if write and client is None and token is None:
        raise pr_github_client.MissingTokenError("GITHUB_TOKEN is not set")
    return token


def _writer(token: str | None, client):
    return client if client is not None else pr_github_client.GitHubClient(token)


def _apply(plan: dict, token: str | None, client) -> dict:
    results = pr_apply.apply_plan(plan, _writer(token, client))
    return {
        "schema_version": pr_plan.SCHEMA_VERSION,
        "plan": plan,
        "results": results,
        "ok": all(result["ok"] for result in results),
    }


# --- CLI ---------------------------------------------------------------------

USAGE = f"""usage: pr_publish.py --context FILE --assessment FILE --review FILE
       pr_publish.py --live --repo O/R --pr N (--assessment F --review F|--hold --event E) [--write]

Plan the labels, the sticky comment, the reviewer, the auto-merge decision and
the pr-review/verdict status of one pull request. Prints JSON; --write applies it.

  --context FILE      fresh context JSON from pr_github.py
  --assessment FILE   risk decision JSON from pr_risk.py
  --review FILE       review artifact JSON from pr_review.py
  --live --repo O/R --pr N  re-fetch pull request N of OWNER/REPO; needs GITHUB_TOKEN
  --hold              without a review: only disable the bot's auto-merge (any under do-not-merge)
  --event E           with --hold: synchronize (also removes review:* labels) or labeled
  --release           without a review: re-evaluate pr-review/verdict after human:released
  --write             apply the plan; needs --live and GITHUB_ACTIONS=true
  --summary FILE      append a Markdown summary to FILE; --quiet omits its JSON (not --hold)
  --status-url URL    https link for the pr-review/verdict status (not --hold)
  --fail-on-unavailable  exit 8 after publishing an unavailable review (not --hold)
env: PR_AUTO_MERGE=true|medium plans auto-merge; PR_SKIP_HEAD_PREFIXES=a/,b/ aborts those heads
examples:
  python3 scripts/pr_publish.py --context c.json --assessment a.json --review r.json
  python3 scripts/pr_publish.py --live --repo o/r --pr 1 --assessment a.json --review r.json --write

{pr_cli.exit_help(0, 1, 2, 3, 4, 5, 6, 7, 8)}
"""

VALUE_FLAGS = (
    "--context",
    "--pr",
    "--repo",
    "--assessment",
    "--review",
    "--summary",
    "--status-url",
    "--event",
)
SWITCHES = ("--live", "--write", "--hold", "--release", "--quiet", "--fail-on-unavailable")
# The modes that decide without a review artifact, and the flags each refuses.
_NO_REVIEW = (
    "--context",
    "--assessment",
    "--review",
    "--summary",
    "--quiet",
    "--fail-on-unavailable",
)
REVIEW_FREE_REFUSES = {
    "--hold": (*_NO_REVIEW, "--status-url", "--release"),
    "--release": (*_NO_REVIEW, "--event", "--hold"),
}


def _parse_arguments(argv: list[str]) -> dict | None:
    options = pr_cli.parse_flags(argv, VALUE_FLAGS, SWITCHES)
    if options is None:
        return None
    mode = "--release" if options["release"] is True else "--hold" if options["hold"] else None
    if mode is not None:
        refused = REVIEW_FREE_REFUSES[mode]
        if any(options[flag[2:].replace("-", "_")] not in (None, False) for flag in refused):
            raise pr_cli.UsageError(f"{mode} takes no {', '.join(refused)}")
        if options["live"] is not True:
            raise pr_cli.UsageError(f"{mode} requires --live")
        if mode == "--hold" and options["event"] is None:
            raise pr_cli.UsageError("--event is required with --hold")
        if mode == "--hold" and options["event"] not in pr_plan.HOLD_EVENTS:
            raise pr_cli.UsageError(f"--event must be one of {', '.join(pr_plan.HOLD_EVENTS)}")
    elif options["event"] is not None:
        raise pr_cli.UsageError("--event is only valid with --hold")
    else:
        for required in ("assessment", "review"):
            if options[required] is None:
                raise pr_cli.UsageError(f"--{required} is required")

    status_url = options["status_url"]
    if status_url is not None and not str(status_url).startswith("https://"):
        raise pr_cli.UsageError("--status-url must be an https URL")

    has_context = isinstance(options["context"], str)
    has_live = options["live"] is True
    if has_context and has_live:
        raise pr_cli.UsageError("--context and --live are mutually exclusive")
    if not has_context and not has_live:
        raise pr_cli.UsageError("one of --context or --live is required")
    if options["write"] is True and not has_live:
        raise pr_cli.UsageError("--write requires --live")
    if has_live:
        pr_cli.require_pull_request(options)
    elif options["pr"] is not None or options["repo"] is not None:
        raise pr_cli.UsageError("--pr and --repo are only valid with --live")
    return options


def main(argv: list[str] | None = None, client=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    try:
        options = _parse_arguments(arguments)
    except pr_cli.UsageError as error:
        return pr_cli.usage_failure("pr_publish.py", USAGE, error)
    if options is None:
        print(USAGE, end="")
        return pr_cli.EXIT_OK

    if options["write"] is True and os.environ.get("GITHUB_ACTIONS") != "true":
        print(
            "pr_publish.py: --write is only available inside GitHub Actions",
            file=sys.stderr,
        )
        return pr_cli.EXIT_OUTSIDE_ACTIONS

    if options["hold"] is True or options["release"] is True:
        try:
            payload = _review_free_live(options, client)
        except pr_github_client.MissingTokenError as error:
            print(f"pr_publish.py: {error}", file=sys.stderr)
            return pr_cli.EXIT_MISSING_TOKEN
        except pr_github_client.FetchError as error:
            print(f"pr_publish.py: live fetch failed: {error}", file=sys.stderr)
            return pr_cli.EXIT_FETCH_FAILED
        except pr_plan.ArtifactError as error:
            print(f"pr_publish.py: {error}", file=sys.stderr)
            return pr_cli.EXIT_BAD_INPUT
        return _emit(payload, options["write"] is True)

    try:
        assessment = pr_cli.read_json_object(str(options["assessment"]), "--assessment")
        review = pr_cli.read_json_object(str(options["review"]), "--review")
        if options["live"] is True:
            try:
                payload = publish_live(
                    str(options["repo"]),
                    int(options["pr"]),
                    assessment,
                    review,
                    write=options["write"] is True,
                    client=client,
                    status_url=options["status_url"],
                )
            except pr_github_client.MissingTokenError as error:
                print(f"pr_publish.py: {error}", file=sys.stderr)
                return pr_cli.EXIT_MISSING_TOKEN
            except pr_github_client.FetchError as error:
                print(f"pr_publish.py: live fetch failed: {error}", file=sys.stderr)
                _append_summary(
                    options["summary"], f"### PR review decision\n\n- live fetch failed: {error}\n"
                )
                return pr_cli.EXIT_FETCH_FAILED
        else:
            context = pr_cli.read_json_object(str(options["context"]), "--context")
            payload = pr_plan.plan_publish(
                context,
                assessment,
                review,
                auto_merge=os.environ.get(AUTO_MERGE_ENV),
                status_url=options["status_url"],
                skip_prefixes=pr_skip.prefixes_from_env(),
                dispatched=_dispatched(),
            )
    except (pr_cli.InputError, pr_plan.ArtifactError, pr_apply.PlanError) as error:
        print(f"pr_publish.py: {error}", file=sys.stderr)
        return pr_cli.EXIT_BAD_INPUT

    status = _emit(payload, options["write"] is True)
    summary = pr_summary.render_summary(payload, review, quiet=options["quiet"] is True)
    if not _append_summary(options["summary"], summary) and status == pr_cli.EXIT_OK:
        return pr_cli.EXIT_OUTPUT_FAILED
    if (
        options["fail_on_unavailable"] is True
        and status == pr_cli.EXIT_OK
        and _review_unavailable(payload, review)
    ):
        print("pr_publish.py: the review is unavailable (--fail-on-unavailable)", file=sys.stderr)
        _annotate_provider_limit(review)
        return pr_cli.EXIT_REVIEW_UNAVAILABLE
    return status


def _review_free_live(options: dict, client) -> dict:
    """Run --hold or --release, which decide without a review artifact."""
    repo, number, write = str(options["repo"]), int(options["pr"]), options["write"] is True
    if options["release"] is True:
        status_url = options["status_url"]
        return release_live(repo, number, write=write, client=client, status_url=status_url)
    return hold_live(repo, number, str(options["event"]), write=write, client=client)


def _annotate_provider_limit(review: dict) -> None:
    """Print the ::error:: line the Fix task reads when a provider limit made the review fail."""
    if review.get("provider_status") in PROVIDER_LIMIT_STATUSES:
        # On stderr, since stdout is the plan JSON the workflow saves.
        print(
            f"::error::{PROVIDER_LIMIT_PREFIX} (HTTP {review['provider_status']});"
            " re-run the review after the limit resets",
            file=sys.stderr,
        )


def _review_unavailable(payload: dict, review: dict) -> bool:
    """True when a failed model call left this pull request without a review.

    A plan aborted with head_skipped is not this run's pull request to review,
    so it never fails the run. A draft or fork review is `skipped`, not
    unavailable: no model call was due.
    """
    plan = payload.get("plan", payload)
    if plan.get("abort_reason") == pr_skip.ABORT_REASON:
        return False
    return review.get("status") == "unavailable"


def _emit(payload: dict, write: bool) -> int:
    pr_cli.print_json(payload)
    _report_failed_actions(payload)
    if write and payload.get("ok") is False:
        return pr_cli.EXIT_ACTION_FAILED
    return pr_cli.EXIT_OK


def _report_failed_actions(payload: dict) -> None:
    follow_up = payload.get("follow_up") or {}
    pr_apply.report_failed(
        "pr_publish.py", [*payload.get("results", []), *follow_up.get("results", [])]
    )


def _append_summary(path: object, text: str) -> bool:
    """Append ``text`` to the --summary file; False when it cannot be written."""
    if not isinstance(path, str):
        return True
    try:
        with Path(path).open("a", encoding="utf-8") as handle:
            handle.write(text)
    except OSError as error:
        print(f"pr_publish.py: cannot write --summary: {error}", file=sys.stderr)
        return False
    return True


if __name__ == "__main__":
    raise SystemExit(main())
