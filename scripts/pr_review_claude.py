"""Run one model call through the unmodified Claude Code CLI (`claude -p`).

The PR review and the issue triage both call the model here. The CLI
authenticates with the maintainer's subscription token. Anthropic permits a
subscription only inside its own binary, so the request never goes to the API
directly. With an API key as well, the call tries the key first, so the
monthly API credits of the Console organization linked to a Max plan pay for
it, and falls back to the subscription token when that call fails (ADR-0036).
With ANTHROPIC_FEDERATION_RULE_ID set, the first call runs on workload
identity federation instead: the job's GitHub OIDC token, which the CLI
exchanges for API access (ADR-0041); the key and the token are its fallbacks.

By default the CLI runs with every tool disabled, the system prompt replaced
and an empty working directory: injected text in the payload can sway the
answer but cannot run a command or read the token. With a ``workspace`` the
CLI gets only the read-only file tools (Read, Grep, Glob) in restricted mode,
which confines them to the configured directories and refuses process files such as
``/proc/self/environ``. An answer that echoes the token is refused either way.

Standard library only.
"""

from __future__ import annotations

import http.client
import itertools
import json
import os
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"  # noqa: S105 -- a variable name, not a secret
API_KEY_ENV = "ANTHROPIC_API_KEY"
# Names only, as a literal: a message built from the variable names reads as a
# secret to CodeQL's clear-text-logging query.
NO_CREDENTIAL = (
    "neither ANTHROPIC_FEDERATION_RULE_ID nor ANTHROPIC_API_KEY nor CLAUDE_CODE_OAUTH_TOKEN is set"
)
# The switch (ADR-0041): with it set, the first call runs on federation.
FEDERATION_RULE_ENV = "ANTHROPIC_FEDERATION_RULE_ID"
# What the CLI reads for federation, the switch first; only a federated call sees them.
FEDERATION_ENVS = (
    FEDERATION_RULE_ENV,
    "ANTHROPIC_ORGANIZATION_ID",
    "ANTHROPIC_SERVICE_ACCOUNT_ID",
    "ANTHROPIC_WORKSPACE_ID",
)
IDENTITY_TOKEN_ENV = "ANTHROPIC_IDENTITY_TOKEN"  # noqa: S105 -- a variable name
# The runner's OIDC endpoint, present in a job with id-token: write. The CLI
# never sees them: the model must not mint identity tokens of its own.
OIDC_REQUEST_ENVS = ("ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_ID_TOKEN_REQUEST_TOKEN")
OIDC_AUDIENCE = "https://api.anthropic.com"
OIDC_TIMEOUT_SECONDS = 30
# Every credential variable; each attempt starts from an environment without them.
CREDENTIAL_ENVS = (
    TOKEN_ENV,
    API_KEY_ENV,
    *FEDERATION_ENVS,
    IDENTITY_TOKEN_ENV,
    "ANTHROPIC_IDENTITY_TOKEN_FILE",
    *OIDC_REQUEST_ENVS,
)
# Error subtypes a second credential cannot change: the model ran out of turns.
NO_FALLBACK_SUBTYPES = frozenset({"error_max_turns"})
CLAUDE_COMMAND = "claude"
TIMEOUT_SECONDS = 300
MAX_REASON_CHARS = 300
# The read-only tools a workspace call gets; nothing that runs code or writes.
WORKSPACE_TOOLS = "Read,Grep,Glob"
# The review's budget (ADR-0023, 40 since #1444); a caller that needs another passes its own.
WORKSPACE_MAX_TURNS = 40
WORKSPACE_TIMEOUT_SECONDS = 600


# HTTP statuses of a provider limit: 429 a usage or rate limit, 529 an overload.
# The review needs only a re-run after the reset, nothing is broken.
PROVIDER_LIMIT_STATUSES = (429, 529)


class ProviderError(Exception):
    """The `claude` call failed; `pr_review.review` turns it into unavailable.

    ``api_status`` is the HTTP status the CLI reported for the provider API
    (its ``api_error_status``), or None when it reported none. ``subtype`` is
    the error result's ``subtype`` as the CLI wrote it, unchecked, or None.
    """

    def __init__(
        self, message: str, api_status: int | None = None, *, subtype: object = None
    ) -> None:
        super().__init__(message)
        self.api_status = api_status
        self.subtype = subtype


class CliCallFailed(ProviderError):
    """The CLI ran and reported a failed call (an exhausted credit balance, a
    revoked key, a usage limit), or no OIDC token for federation was issued,
    so the next credential may still succeed.
    A missing CLI, a timeout or an answer that echoes a secret is a plain
    ProviderError: another credential would not help."""


class OidcTokenUnavailable(CliCallFailed):
    """The runner issued no GitHub OIDC token, so federation cannot start.

    For a CLI call that is a failed attempt like any other: the next
    credential may still succeed. The message names the cause, never a token.
    """


def federation_configured() -> bool:
    """Whether the switch to workload identity federation is set."""
    return bool(os.environ.get(FEDERATION_RULE_ENV, "").strip())


def federation_settings() -> dict[str, str]:
    """The federation variables that are set, by name, the switch first."""
    return {name: os.environ[name] for name in FEDERATION_ENVS if os.environ.get(name)}


def _federation_credential() -> dict[str, str]:
    """The federation settings plus a fresh GitHub OIDC token for one CLI call.

    The CLI exchanges the token once, and the exchange refuses a reused one,
    so each call gets its own.
    """
    return {**federation_settings(), IDENTITY_TOKEN_ENV: github_oidc_token()}


def github_oidc_token() -> str:
    """A fresh GitHub OIDC token for the Anthropic audience, from the runner.

    Every request mints a new token, so each exchange can have its own.
    """
    url = os.environ.get(OIDC_REQUEST_ENVS[0])
    request_token = os.environ.get(OIDC_REQUEST_ENVS[1])
    if not (url and request_token):
        raise OidcTokenUnavailable("no GitHub OIDC token: the job lacks id-token: write")
    separator = "&" if urllib.parse.urlsplit(url).query else "?"
    audience = urllib.parse.urlencode({"audience": OIDC_AUDIENCE})
    request = urllib.request.Request(  # noqa: S310 -- the runner's own https endpoint
        f"{url}{separator}{audience}", headers={"Authorization": f"Bearer {request_token}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=OIDC_TIMEOUT_SECONDS) as response:  # noqa: S310 -- as above
            answer = json.load(response)
    # OSError covers URLError and timeouts; a body cut off mid-read raises an
    # HTTPException (IncompleteRead) instead, and either must reach the next credential.
    except (OSError, http.client.HTTPException, ValueError) as err:
        raise OidcTokenUnavailable(
            f"the GitHub OIDC token request failed: {type(err).__name__}"
        ) from err
    identity_token = answer.get("value") if isinstance(answer, dict) else None
    if not isinstance(identity_token, str) or not identity_token:
        raise OidcTokenUnavailable("the GitHub OIDC token response has no token")
    return identity_token


def claude_command(
    request: dict,
    read_only_tools: bool = False,
    *,
    read_only_directory: Path | None = None,
    max_turns: int = WORKSPACE_MAX_TURNS,
) -> list[str]:
    """Return the argv for one `claude -p` call.

    Without ``read_only_tools`` the call is tool-less and single-turn. With
    it, the call may read the working directory over up to ``max_turns``
    turns, confined by ``--restricted``. An extra directory is available only
    in that mode.
    The user payload goes to stdin, never into argv.
    """
    system = request["messages"][0]["content"]
    # The payload is untrusted and the job holds a secret: no tool that runs
    # code, writes or reaches the network, ever.
    tools = WORKSPACE_TOOLS if read_only_tools else ""
    turns = max_turns if read_only_tools else 1
    command = [
        CLAUDE_COMMAND,
        "--print",
        "--output-format",
        "json",
        "--tools",
        tools,
    ]
    if read_only_tools:
        command.append("--restricted")
        if read_only_directory is not None:
            command.extend(["--add-dir", str(read_only_directory)])
    return command + [
        "--system-prompt",
        system,
        "--model",
        request["model"],
        "--max-turns",
        str(turns),
        "--no-session-persistence",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--setting-sources",
        "",
    ]


def cli_reason(stdout: str, stderr: str) -> str:
    """Return the CLI's own error description as one bounded line.

    An error result carries the CLI's message (an expired token, a usage limit,
    an unknown model), not the review, so it is safe to log.
    """
    parsed = _error_result(stdout)
    if parsed is not None:
        parts = [
            f"{field}={parsed[field]}"
            for field in ("subtype", "api_error_status")
            if parsed.get(field) is not None
        ]
        if isinstance(parsed.get("result"), str):
            parts.append(parsed["result"])
        text = " ".join(parts)
    else:
        lines = [line for line in stderr.splitlines() if line.strip()]
        text = lines[-1] if lines else ""
    return " ".join(text.split())[:MAX_REASON_CHARS] or "(no reason given)"


def cli_api_status(stdout: str) -> int | None:
    """Return the provider API's HTTP status from an error result, or None."""
    parsed = _error_result(stdout)
    status = None if parsed is None else parsed.get("api_error_status")
    return status if isinstance(status, int) and not isinstance(status, bool) else None


def _error_result(stdout: str) -> dict | None:
    """The CLI's JSON result when it reports an error, else None."""
    try:
        parsed = json.loads(stdout)
    except ValueError:
        return None
    if isinstance(parsed, dict) and parsed.get("is_error") is True:
        return parsed
    return None


def _run_cli(
    command: list[str], payload: str, workdir: str, environment: dict, timeout: int
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(  # noqa: S603 -- fixed argv, no shell
            command,
            input=payload,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            cwd=workdir,
            env=environment,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as err:
        raise ProviderError("the claude CLI is not installed") from err
    except subprocess.TimeoutExpired as err:
        raise ProviderError("the claude CLI timed out") from err


def run_claude(
    request: dict,
    oauth_token: str | None,
    workspace: Path | None = None,
    *,
    read_only_directory: Path | None = None,
    api_key: str | None = None,
    max_turns: int = WORKSPACE_MAX_TURNS,
) -> str:
    """Return the model's answer to ``request``.

    ``workspace`` is a directory the model may read with the read-only tools
    over up to ``max_turns`` turns; without one the call runs tool-less and
    single-turn in an empty directory. Settings files,
    CLAUDE.md, hooks and MCP servers are never loaded.

    The call runs on federation when its switch is set, then on ``api_key``,
    then on ``oauth_token``, each given one: when the CLI reports an attempt
    failed, the next credential gets the same request once. Each attempt sees
    exactly one credential.
    """
    attempts = []
    if federation_configured():
        attempts.append(("workload identity federation", _federation_credential))
    if api_key:
        attempts.append(("API key", lambda: {API_KEY_ENV: api_key}))
    if oauth_token:
        attempts.append((TOKEN_ENV, lambda: {TOKEN_ENV: oauth_token}))
    if not attempts:
        raise ProviderError(NO_CREDENTIAL)
    secrets = [secret for secret in (api_key, oauth_token) if secret]
    for (label, credential), (next_label, _next) in itertools.pairwise(attempts):
        try:
            return _run_on(credential, secrets, request, workspace, read_only_directory, max_turns)
        except CliCallFailed as error:
            # A recovery, not a failure: the run goes on with the next credential.
            print(
                f"pr_review_claude: the {label} call failed, using {next_label}: {error}",
                file=sys.stderr,
            )
    return _run_on(attempts[-1][1], secrets, request, workspace, read_only_directory, max_turns)


def _run_on(
    credential: Callable[[], dict[str, str]],
    secrets: list[str],
    request: dict,
    workspace: Path | None,
    read_only_directory: Path | None,
    max_turns: int,
) -> str:
    """One attempt on the variables ``credential()`` builds; the identity token is a secret too."""
    variables = credential()
    identity_token = variables.get(IDENTITY_TOKEN_ENV)
    if identity_token:
        secrets = [*secrets, identity_token]
    return _attempt(request, variables, secrets, workspace, read_only_directory, max_turns)


def _call_failure(message: str, stdout: str) -> ProviderError:
    """The error for a call the CLI reported as failed: one the other
    credential may fix, unless its subtype says the model itself stopped."""
    result = _error_result(stdout)
    subtype = None if result is None else result.get("subtype")
    if subtype in NO_FALLBACK_SUBTYPES:
        return ProviderError(message, cli_api_status(stdout), subtype=subtype)
    return CliCallFailed(message, cli_api_status(stdout), subtype=subtype)


def _attempt(
    request: dict,
    credential: dict[str, str],
    secrets: list[str],
    workspace: Path | None,
    read_only_directory: Path | None,
    max_turns: int,
) -> str:
    """One CLI call that sees only ``credential`` of the credentials."""
    environment = {name: value for name, value in os.environ.items() if name not in CREDENTIAL_ENVS}
    environment.update(credential)
    payload = request["messages"][1]["content"]
    if workspace is not None:
        if read_only_directory is not None:
            # Additional directories provide evidence only, even if the caller opted in.
            environment.pop("CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD", None)
        command = claude_command(
            request,
            read_only_tools=True,
            read_only_directory=read_only_directory,
            max_turns=max_turns,
        )
        completed = _run_cli(
            command, payload, str(workspace), environment, WORKSPACE_TIMEOUT_SECONDS
        )
    else:
        # An empty working directory: no CLAUDE.md, settings or hooks from a checkout.
        with tempfile.TemporaryDirectory(prefix="claude-call-") as workdir:
            completed = _run_cli(
                claude_command(request), payload, workdir, environment, TIMEOUT_SECONDS
            )
    if completed.returncode != 0:
        raise _call_failure(
            f"the claude CLI exited with status {completed.returncode}: "
            f"{cli_reason(completed.stdout, completed.stderr)}",
            completed.stdout,
        )
    try:
        parsed = json.loads(completed.stdout)
    except ValueError as err:
        raise CliCallFailed("the claude CLI output is not JSON") from err
    if not isinstance(parsed, dict) or parsed.get("is_error") is not False:
        raise _call_failure(
            f"the claude CLI reported an error: {cli_reason(completed.stdout, completed.stderr)}",
            completed.stdout,
        )
    content = parsed.get("result")
    if not isinstance(content, str) or not content.strip():
        raise CliCallFailed("the claude CLI returned an empty answer")
    # The answer is published; one that carries a secret must never leave the job.
    if any(secret in content for secret in secrets):
        raise ProviderError("the claude CLI answer contains a credential")
    return content
