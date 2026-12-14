#!/usr/bin/env python3
"""The automated issue triage, one subcommand per stage of issue-triage.yml.

- ``assess`` (read token, no model): fetch the issue, its comments and its
  label events, decide with ``issue_triage_policy.assess`` whether the
  trigger may start a model run, and write the context JSON.
- ``triage`` (model token, no GitHub token): ask the model through the
  read-only ``claude -p`` workspace call and write the triage artifact.
- ``publish`` (write token, no model): re-fetch the labels, post the triage
  comment and move the state label; the bot sets ``needs-info`` or
  ``ready-for-human``, ``ready-for-agent`` under the daily cap of ADR-0039
  (issue_triage_ready.py), or keeps ``needs-triage``. An unavailable triage
  gets one notice per issue instead, edited by later unavailable runs. A
  reporter's reply moves ``needs-info`` back to ``needs-triage`` even when
  no triage ran. Without ``--write`` it prints the plan only.

Standard library only.
"""

from __future__ import annotations

import os
import re
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import pr_cli
import pr_github_client
from factory_handoff import ISSUE_TRIAGE_UNAVAILABLE, NEEDS_TRIAGE, READY_FOR_AGENT, read_markers
from issue_triage_answer import (
    NO_CREDENTIAL_REASON,
    UNAVAILABLE_REASON,
    AnswerError,
    FactorySource,
    artifact,
    build_request,
    parse_answer,
    render_comment,
    render_notice,
    unavailable_reason,
)
from issue_triage_policy import (
    READY_FOR_AGENT_CAP_VARIABLE,
    TRIGGERS,
    ReadyForAgentGate,
    assess,
    daily_cap,
    parse_time,
    plan_labels,
    ready_for_agent_gate,
    unchanged_since_assessment,
)
from issue_triage_ready import count_or_none, start_queue
from pr_github import author_login, comment_entry
from pr_github_client import get_json, paginate
from pr_review_claude import API_KEY_ENV, NO_CREDENTIAL, TOKEN_ENV, ProviderError, run_claude

SCRIPT = "issue_triage.py"
SCHEMA_VERSION = 1
# ADR-0013's budget. The prompt's steps (AGENTS.md, GLOSSARY.md and ADRs, the
# redundancy grep, .out-of-scope/, tracing a bug claim) take more reads than
# the review's 10 turns, which stopped larger triages with error_max_turns.
TRIAGE_MAX_TURNS = 40

USAGE = f"""\
usage: issue_triage.py assess  --repo O/R --issue N --trigger T --output FILE
       issue_triage.py triage  --context FILE --workspace DIR
                              [--factory-dir DIR --factory-repo O/R --factory-sha SHA]
       issue_triage.py publish --repo O/R --context FILE [--triage FILE]
                               [--run-url URL] [--write]

Triage one GitHub issue in three stages. `assess` prints a JSON summary and
writes the full context to FILE. `triage` prints the triage artifact; a
missing credential or a failed `claude` call is status `unavailable` with a
normalized reason, an off-format answer `invalid`, both with exit 0. `publish`
prints its plan and applies it only with --write; an unavailable triage gets
one notice comment per issue. A ready-for-agent label `publish` sets under
the daily cap dispatches implementer-queue.yml; a failed dispatch only warns.

  --repo O/R        repository as OWNER/REPO
  --issue N         issue number
  --trigger T       one of {", ".join(TRIGGERS)}
  --output FILE     where `assess` writes the context JSON
  --context FILE    context JSON written by `assess`
  --workspace DIR   checkout the model may read (Read, Grep, Glob only)
  --factory-dir DIR pinned factory checkout the model may also read
  --factory-repo O/R repository of that checkout
  --factory-sha SHA  40-hex commit of that checkout (all three factory flags go together)
  --triage FILE     artifact written by `triage`; omit it when no triage ran
  --run-url URL     link to the workflow run, shown in the comment
  --write           apply the plan; only inside GitHub Actions
  -h, --help        show this message
env: GITHUB_TOKEN (assess, publish), ANTHROPIC_API_KEY (triage, tried first) and/or
  CLAUDE_CODE_OAUTH_TOKEN (triage, fallback),
  ISSUE_TRIAGE_MODEL (Claude Code model alias or name, default sonnet),
  TRIAGE_READY_FOR_AGENT_DAILY_CAP (publish; bot ready-for-agent labels per
  24 hours, unset or 0: none)

examples:
  python3 scripts/issue_triage.py assess --repo fabiandistler/agents --issue 735 \\
      --trigger dispatch --output context.json
  python3 scripts/issue_triage.py triage --context context.json --workspace . > triage.json
  python3 scripts/issue_triage.py publish --repo fabiandistler/agents \\
      --context context.json --triage triage.json

{pr_cli.exit_help(0, 1, 2, 3, 4, 5, 6, 7)}
"""

FLAGS = {
    "assess": (("--repo", "--issue", "--trigger", "--output"), ()),
    "triage": (
        ("--context", "--workspace", "--factory-dir", "--factory-repo", "--factory-sha"),
        (),
    ),
    "publish": (("--repo", "--context", "--triage", "--run-url"), ("--write",)),
}
REQUIRED = {
    "assess": ("repo", "issue", "trigger", "output"),
    "triage": ("context", "workspace"),
    "publish": ("repo", "context"),
}


def _label_names(entry: dict) -> list[str]:
    labels = entry.get("labels")
    if not isinstance(labels, list):
        raise pr_github_client.FetchError("GitHub API returned an issue without labels")
    return [label["name"] for label in labels if isinstance(label, dict) and "name" in label]


def _fetch_issue(client, repo: str, number: int) -> dict:
    issue = get_json(client, f"/repos/{repo}/issues/{number}")
    if not isinstance(issue, dict):
        raise pr_github_client.FetchError("GitHub API returned an unexpected issue payload")
    return issue


# --- assess ------------------------------------------------------------------


def _time(entry: dict) -> str:
    created_at = entry.get("created_at")
    if not isinstance(created_at, str):
        raise pr_github_client.FetchError("GitHub API returned an item without created_at")
    try:
        parse_time(created_at)
    except ValueError as error:
        raise pr_github_client.FetchError(
            "GitHub API returned an item with a malformed created_at"
        ) from error
    return created_at


def _label_event(entry: dict) -> dict:
    label = entry.get("label")
    actor = entry.get("actor")
    if not isinstance(label, dict) or not isinstance(label.get("name"), str):
        raise pr_github_client.FetchError("GitHub API returned a labeled event without a label")
    if not isinstance(actor, dict) or not isinstance(actor.get("type"), str):
        raise pr_github_client.FetchError("GitHub API returned a labeled event without an actor")
    return {"label": label["name"], "actor_type": actor.get("type"), "created_at": _time(entry)}


def fetch_context(client, repo: str, number: int, trigger: str) -> dict:
    """Fetch issue ``number`` and decide whether ``trigger`` may triage it."""
    issue = _fetch_issue(client, repo, number)
    comments = [
        {"author": author_login(entry), "body": entry.get("body") or "", "created_at": _time(entry)}
        for entry in paginate(client, f"/repos/{repo}/issues/{number}/comments")
    ]
    label_events = [
        _label_event(entry)
        for entry in paginate(client, f"/repos/{repo}/issues/{number}/events")
        if entry.get("event") == "labeled"
    ]
    labels = _label_names(issue)
    user = issue.get("user")
    if not isinstance(user, dict):
        user = {}
    facts = {
        "state": issue.get("state"),
        "is_pull_request": "pull_request" in issue,
        "author_type": user.get("type"),
        "author_association": issue.get("author_association"),
        "labels": labels,
        "label_events": label_events,
    }
    decision = assess(facts, comments, trigger)
    return {
        "schema_version": SCHEMA_VERSION,
        "repo": repo,
        "number": number,
        "trigger": trigger,
        "author": author_login(issue),
        "title": issue.get("title") or "",
        "body": issue.get("body") or "",
        "other_labels": [label for label in labels if label not in decision["states"]],
        "comments": comments,
        **decision,
    }


# --- triage ------------------------------------------------------------------


def triage(
    context: dict,
    workspace: Path,
    transport=None,
    token: str | None = None,
    *,
    factory: FactorySource | None = None,
) -> dict:
    """Ask the model about an eligible context; never raises for a failed call."""
    if context.get("eligible") is not True:
        raise pr_cli.InputError("the context is not eligible for triage")
    oauth_token = token if token is not None else os.environ.get(TOKEN_ENV)
    api_key = os.environ.get(API_KEY_ENV)
    if not (oauth_token or api_key):
        print(f"{SCRIPT}: {NO_CREDENTIAL}", file=sys.stderr)
        return artifact(context, "unavailable", reason=NO_CREDENTIAL_REASON)
    request = build_request(context, factory)
    try:
        if transport is None:
            text = run_claude(
                request,
                oauth_token,
                workspace=workspace,
                read_only_directory=factory.directory if factory is not None else None,
                api_key=api_key,
                max_turns=TRIAGE_MAX_TURNS,
            )
        else:
            text = transport(request)
    except ProviderError as error:
        # The run stays green on a failed call, so this line is the only trace of why.
        print(f"{SCRIPT}: {error}", file=sys.stderr)
        reason = unavailable_reason(error.subtype, error.api_status)
        return artifact(context, "unavailable", reason=reason)
    try:
        return artifact(context, "ok", parse_answer(text))
    except AnswerError as error:
        print(f"{SCRIPT}: the answer is off-format: {error}", file=sys.stderr)
        return artifact(context, "invalid")


# --- publish -----------------------------------------------------------------


def _notice(result: dict, run_url: str | None) -> str:
    """The unavailable notice; the reason crossed a job boundary, so check it again."""
    reason = result.get("reason")
    if not isinstance(reason, str) or not UNAVAILABLE_REASON.fullmatch(reason):
        raise pr_cli.InputError("the unavailable triage artifact has no well-formed reason")
    return render_notice(reason, run_url)


def plan(
    context: dict,
    result: dict | None,
    current_labels: list[str],
    run_url: str | None,
    notice_id: int | None = None,
    gate: ReadyForAgentGate | None = None,
) -> dict:
    """The comment and label changes for one triage result, or why there are none.

    ``result`` is None when no triage ran. A usable result gets a comment and
    its label move. An unavailable one gets the notice, as an edit of the
    issue's existing notice ``notice_id`` when there is one, and keeps the
    labels. Without a usable result a reply still moves needs-info back to
    needs-triage (``requeue``). ``gate`` is the ``ready_for_agent_gate``
    decision for a ``ready-for-agent`` recommendation; when it sets the label,
    ``start_queue`` asks ``apply`` to dispatch the implementer queue.
    """
    if result is not None and result.get("number") != context.get("number"):
        raise pr_cli.InputError("the triage artifact belongs to another issue")
    status = (result or {}).get("status")
    requeue = context.get("requeue") is True
    skip = None
    if not unchanged_since_assessment(context["states"], current_labels):
        skip = "the state labels changed since the assessment"
    elif status not in ("ok", "unavailable") and not requeue:
        skip = context.get("skip_reason") or f"the triage is {status}"
    planned = {"number": context["number"], "skip_reason": skip, "comment": None}
    planned.update(comment_id=None, add=[], remove=[], start_queue=False)
    if skip is not None:
        return planned
    if result is not None and status == "ok":
        sets_label = gate is not None and gate.sets_label
        planned["comment"] = render_comment(result, context["author"], run_url, gate)
        planned["start_queue"] = sets_label
        return {**planned, **plan_labels(current_labels, result["state"], sets_label)}
    if result is not None and status == "unavailable":
        planned.update(comment=_notice(result, run_url), comment_id=notice_id)
    if requeue:
        planned.update(plan_labels(current_labels, NEEDS_TRIAGE))
    return planned


class ApplyError(RuntimeError):
    """A write to GitHub failed after the plan was made."""


def apply(client, repo: str, planned: dict) -> str | None:
    """Post the comment first, so a failed label write still leaves the reasoning.

    Returns None, or after a ``ready-for-agent`` label the queue dispatch's
    outcome: ``started``, or ``failed`` with the label left in place.
    """
    if planned["skip_reason"] is not None:
        return None
    path = f"/repos/{repo}/issues/{planned['number']}"
    try:
        if planned["comment_id"] is not None:
            comment_path = f"/repos/{repo}/issues/comments/{planned['comment_id']}"
            client.patch(comment_path, {"body": planned["comment"]})
        elif planned["comment"] is not None:
            client.post(f"{path}/comments", {"body": planned["comment"]})
        for label in planned["remove"]:
            client.delete(f"{path}/labels/{urllib.parse.quote(label, safe='')}")
        if planned["add"]:
            client.post(f"{path}/labels", {"labels": planned["add"]})
    except pr_github_client.FetchError as error:
        raise ApplyError(str(error)) from error
    if not planned["start_queue"]:
        return None
    return start_queue(client, repo)


def _notice_id(client, repo: str, number: int) -> int | None:
    """The id of the workflow bot's unavailable notice on the issue, if it posted one."""
    entries = [
        comment_entry(entry)
        for entry in paginate(client, f"/repos/{repo}/issues/{number}/comments")
    ]
    reads = read_markers(ISSUE_TRIAGE_UNAVAILABLE, entries)
    if not reads:
        return None
    comment_id = reads[0].entry["id"]
    if type(comment_id) is not int:
        raise pr_github_client.FetchError("GitHub API returned a comment without an id")
    return comment_id


def publish(options: dict, client, now: datetime | None = None) -> dict:
    context = pr_cli.read_json_object(str(options["context"]), "--context")
    result = None
    if options["triage"] is not None:
        result = pr_cli.read_json_object(str(options["triage"]), "--triage")
    repo = str(options["repo"])
    number = int(context["number"])
    cap = daily_cap(os.environ.get(READY_FOR_AGENT_CAP_VARIABLE))
    recommends_agent = (result or {}).get("status") == "ok" and (
        (result or {}).get("state") == READY_FOR_AGENT
    )
    used = None
    if cap > 0 and recommends_agent:
        used = count_or_none(client, repo, now or datetime.now(timezone.utc))
    # The labels are fetched after the count, right before the writes.
    current_labels = _label_names(_fetch_issue(client, repo, number))
    gate = None
    if recommends_agent:
        gate = ready_for_agent_gate(READY_FOR_AGENT, current_labels, cap, used)
    notice_id = None
    if result is not None and result.get("status") == "unavailable":
        notice_id = _notice_id(client, repo, number)
    planned = plan(context, result, current_labels, options["run_url"], notice_id, gate)
    queue = None
    if options["write"] is True:
        queue = apply(client, repo, planned)
    return {
        **planned,
        "ready_for_agent": gate.outcome if gate is not None else None,
        "queue_dispatch": queue,
        "written": options["write"] is True,
    }


# --- CLI ---------------------------------------------------------------------


def _factory_source(options: dict) -> FactorySource | None:
    directory, repository, sha = (options[f"factory_{field}"] for field in ("dir", "repo", "sha"))
    if directory is repository is sha is None:
        return None
    if not directory or not repository or not sha:
        raise pr_cli.UsageError("--factory-dir, --factory-repo and --factory-sha must go together")
    if not pr_github_client.REPO_PATTERN.fullmatch(repository):
        raise pr_cli.UsageError("--factory-repo must be OWNER/REPO")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise pr_cli.UsageError("--factory-sha must be a 40-character lowercase hex commit SHA")
    return FactorySource(Path(directory).resolve(), repository, sha)


def _parse(argv: list[str]) -> tuple[str, dict] | None:
    if not argv or argv[0] in ("-h", "--help"):
        return None
    command = argv[0]
    if command not in FLAGS:
        raise pr_cli.UsageError(f"unknown command: {command}")
    values, switches = FLAGS[command]
    options = pr_cli.parse_flags(argv[1:], values, switches)
    if options is None:
        return None
    missing = [f"--{name}" for name in REQUIRED[command] if options[name] is None]
    if missing:
        raise pr_cli.UsageError(f"{command} needs {', '.join(missing)}")
    if "repo" in options and not pr_github_client.REPO_PATTERN.fullmatch(str(options["repo"])):
        raise pr_cli.UsageError("--repo must be OWNER/REPO")
    if command == "assess":
        if options["trigger"] not in TRIGGERS:
            raise pr_cli.UsageError(f"--trigger must be one of {', '.join(TRIGGERS)}")
        if not str(options["issue"]).isdigit() or int(str(options["issue"])) <= 0:
            raise pr_cli.UsageError("--issue must be a positive integer")
    if command == "triage":
        options["factory"] = _factory_source(options)
    return command, options


def _run(command: str, options: dict, client) -> int:
    if command == "assess":
        context = fetch_context(
            pr_github_client.client_from_env(client),
            str(options["repo"]),
            int(str(options["issue"])),
            options["trigger"],
        )
        if not pr_cli.write_json_file(SCRIPT, "--output", str(options["output"]), context):
            return pr_cli.EXIT_OUTPUT_FAILED
        pr_cli.print_json({key: context[key] for key in ("number", "eligible", "skip_reason")})
        return pr_cli.EXIT_OK
    if command == "triage":
        context = pr_cli.read_json_object(str(options["context"]), "--context")
        pr_cli.print_json(
            triage(context, Path(str(options["workspace"])), factory=options["factory"])
        )
        return pr_cli.EXIT_OK
    if options["write"] is True and os.environ.get("GITHUB_ACTIONS") != "true":
        print(f"{SCRIPT}: --write is only available inside GitHub Actions", file=sys.stderr)
        return pr_cli.EXIT_OUTSIDE_ACTIONS
    pr_cli.print_json(publish(options, pr_github_client.client_from_env(client)))
    return pr_cli.EXIT_OK


def main(argv: list[str] | None = None, client=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    try:
        parsed = _parse(arguments)
    except pr_cli.UsageError as error:
        return pr_cli.usage_failure(SCRIPT, USAGE, error)
    if parsed is None:
        print(USAGE, end="")
        return pr_cli.EXIT_OK
    command, options = parsed
    try:
        return _run(command, options, client)
    except pr_cli.InputError as error:
        print(f"{SCRIPT}: {error}", file=sys.stderr)
        return pr_cli.EXIT_BAD_INPUT
    except pr_github_client.MissingTokenError as error:
        print(f"{SCRIPT}: {error}", file=sys.stderr)
        return pr_cli.EXIT_MISSING_TOKEN
    except pr_github_client.FetchError as error:
        print(f"{SCRIPT}: GitHub fetch failed: {error}", file=sys.stderr)
        return pr_cli.EXIT_FETCH_FAILED
    except ApplyError as error:
        print(f"{SCRIPT}: GitHub write failed: {error}", file=sys.stderr)
        return pr_cli.EXIT_ACTION_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
