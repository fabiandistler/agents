#!/usr/bin/env python3
"""Choose the credential of an agent run's model step: API credit or the subscription.

The claude-code-action tasks (the implementer, Rework, Retro, Consolidation
and the skill audit) run the model once, and a run cannot switch credentials
half-way, so this model-free step chooses before the run starts (ADR-0041).
With the caller's ANTHROPIC_FEDERATION_RULE_ID set, it exchanges a fresh
GitHub OIDC token for an API access token, as the action will, and asks the
cheapest current model for one output token: the cheapest call the API
refuses once the credit is used up. Token counting is free, but its
documented errors name no credit balance, so it cannot tell.

Only a successful call chooses API credit: stdout then carries the
federation settings as step outputs (`federation_rule_id=...`), which the
workflow hands to the action; it hands over the subscription token only
while `federation_rule_id` is empty. Anything else chooses the subscription
and prints nothing: an empty switch, no OIDC token, a refused exchange or
call, a network error. stderr names the choice and the reason, at most with
an HTTP status, never a token or a response body.

Standard library only.
"""

from __future__ import annotations

import argparse
import http.client
import json
import re
import sys
import urllib.error
import urllib.request

import pr_review_claude

API_URL = "https://api.anthropic.com"
JWT_BEARER_GRANT = "urn:ietf:params:oauth:grant-type:jwt-bearer"
API_VERSION = "2026-10-21"
# The cheapest current model on Anthropic's models overview, checked 2026-12-15.
PROBE_MODEL = "claude-haiku-5-5"
TIMEOUT_SECONDS = 30
# Every setting is an ID; nothing else may reach a step output line.
SETTING_PATTERN = re.compile(r"[A-Za-z0-9_-]+")
VARIABLE_PREFIX = "ANTHROPIC_"

EXIT_OK = 0

HELP_EPILOG = """\
env: ANTHROPIC_FEDERATION_RULE_ID (the switch; empty chooses the subscription),
  ANTHROPIC_ORGANIZATION_ID, ANTHROPIC_SERVICE_ACCOUNT_ID, ANTHROPIC_WORKSPACE_ID,
  and the runner's ACTIONS_ID_TOKEN_REQUEST_URL / _TOKEN (id-token: write).
stdout: for API credit, `federation_rule_id=...` and the other set settings,
  one per line, for $GITHUB_OUTPUT; for the subscription, nothing.
stderr: the choice and its reason.
exit codes: 0 a credential was chosen (either); 2 usage error.

examples:
  python3 scripts/agent_run_credential.py >> "$GITHUB_OUTPUT"
  python3 scripts/agent_run_credential.py --help
"""


class ProbeFailed(Exception):
    """API credit is not shown to be available; the message is the reason, safe to log."""


def output_name(variable: str) -> str:
    """ANTHROPIC_FEDERATION_RULE_ID -> federation_rule_id: the output and the exchange field."""
    return variable.removeprefix(VARIABLE_PREFIX).lower()


def choose_credential() -> dict[str, str]:
    """The step outputs that choose API credit, or {} for the subscription."""
    try:
        outputs = _probe()
    except ProbeFailed as reason:
        print(f"agent_run_credential: the subscription, because {reason}", file=sys.stderr)
        return {}
    print("agent_run_credential: API credit, the one-token call succeeded", file=sys.stderr)
    return outputs


def _probe() -> dict[str, str]:
    """The federation settings, once an exchange and a one-token call succeeded."""
    if not pr_review_claude.federation_configured():
        raise ProbeFailed(f"{pr_review_claude.FEDERATION_RULE_ENV} is empty")
    settings = {
        output_name(name): value for name, value in pr_review_claude.federation_settings().items()
    }
    if not all(SETTING_PATTERN.fullmatch(value) for value in settings.values()):
        raise ProbeFailed("a federation variable holds more than an ID")
    try:
        identity_token = pr_review_claude.github_oidc_token()
    except pr_review_claude.OidcTokenUnavailable as error:
        raise ProbeFailed(str(error)) from error
    # The field names are those of the exchange that succeeded in fabiandistler/home's
    # run 49495326489 (2026-12-15, Anthropic's sample workflow): a JSON POST of grant_type,
    # assertion, federation_rule_id, organization_id, service_account_id and workspace_id.
    # claude-code-action at the pinned 55f40d5 leaves the exchange to the CLI; its
    # base-action/src/workload-identity.ts (writeFederationProfile, lines 81-82) names
    # service_account_id and scope as body fields, and the factory sets no scope.
    exchange = {"grant_type": JWT_BEARER_GRANT, "assertion": identity_token, **settings}
    access_token = _post("/v1/oauth/token", exchange, {}, "the token exchange").get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise ProbeFailed("the token exchange answered without an access token")
    call = {"model": PROBE_MODEL, "max_tokens": 1, "messages": [{"role": "user", "content": "1"}]}
    headers = {"authorization": f"Bearer {access_token}", "anthropic-version": API_VERSION}
    _post("/v1/messages", call, headers, "the one-token call")
    return settings


def _post(path: str, body: dict, headers: dict[str, str], call: str) -> dict:
    """POST ``body`` as JSON and return the JSON object answered; ``call`` names it in a reason."""
    request = urllib.request.Request(  # noqa: S310 -- a fixed https URL
        API_URL + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"content-type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 -- as above
            answer = json.load(response)
    except urllib.error.HTTPError as error:
        # The status only: the body may echo the request.
        error.close()
        raise ProbeFailed(f"{call} was refused (HTTP {error.code})") from None
    except (OSError, http.client.HTTPException) as error:
        raise ProbeFailed(f"{call} failed ({type(error).__name__})") from None
    except ValueError:
        raise ProbeFailed(f"{call} answered with no JSON") from None
    if not isinstance(answer, dict):
        raise ProbeFailed(f"{call} answered with no JSON object")
    return answer


def _parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        description="Choose API credit or the subscription for an agent run's model step.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )


def main(argv: list[str] | None = None) -> int:
    _parser().parse_args(argv)
    for name, value in choose_credential().items():
        print(f"{name}={value}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
