"""Workload identity federation in the `claude -p` transport (ADR-0041).

With ANTHROPIC_FEDERATION_RULE_ID set, a call first runs on a GitHub OIDC
token that the CLI exchanges for API access, and falls back to the API key or
the subscription token as ADR-0036 does for the key. A local HTTP server
stands in for the runner's OIDC endpoint.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pr_review
import pr_review_claude
import pytest
from pr_context_testkit import make_context
from pr_review_testkit import FAKE_TOKEN, ClaudeCalls, install_fake_claude, result_json

FAKE_KEY = "sk-ant-test-key-value"
FAKE_JWT = "eyJ-test-identity-token"
REQUEST_TOKEN = "runner-request-token"  # noqa: S105
FEDERATION = {
    "ANTHROPIC_FEDERATION_RULE_ID": "fdrl_test",
    "ANTHROPIC_ORGANIZATION_ID": "00000000-0000-0000-0000-000000000000",
    "ANTHROPIC_SERVICE_ACCOUNT_ID": "svac_test",
    "ANTHROPIC_WORKSPACE_ID": "wrkspc_test",
}
OUT_OF_CREDITS = result_json(text="Credit balance is too low", is_error=True, api_error_status=400)


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ClaudeCalls:
    return install_fake_claude(tmp_path, monkeypatch)


@pytest.fixture
def oidc(monkeypatch: pytest.MonkeyPatch):
    """Serve the runner's OIDC endpoint and configure federation; return its requests."""
    requests: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requests.append(
                {
                    "query": parse_qs(urlsplit(self.path).query),
                    "auth": self.headers["Authorization"],
                }
            )
            body = json.dumps({"value": FAKE_JWT}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/token?api-version=2.0"
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_URL", url)
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", REQUEST_TOKEN)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    for name, value in FEDERATION.items():
        monkeypatch.setenv(name, value)
    yield requests
    server.shutdown()
    server.server_close()


def credentials(call: dict) -> tuple:
    return (call["api_key"], call["token"], call["federation"])


def test_federation_goes_first_and_sees_only_its_own_settings(fake_claude, oidc, monkeypatch):
    monkeypatch.setenv(pr_review_claude.API_KEY_ENV, FAKE_KEY)
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    assert artifact["status"] == "ok"
    federated = {**FEDERATION, "ANTHROPIC_IDENTITY_TOKEN": FAKE_JWT}
    assert [credentials(call) for call in fake_claude.all()] == [(None, None, federated)]
    assert oidc == [
        {
            "query": {"api-version": ["2.0"], "audience": ["https://api.anthropic.com"]},
            "auth": f"Bearer {REQUEST_TOKEN}",
        }
    ]


def test_a_failed_federation_call_falls_back_without_its_settings(
    fake_claude, oidc, monkeypatch, capsys
):
    monkeypatch.setenv("FAKE_CLAUDE_FEDERATION_STDOUT", OUT_OF_CREDITS)
    monkeypatch.setenv("FAKE_CLAUDE_FEDERATION_EXIT", "1")
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    assert artifact["status"] == "ok"
    calls = [credentials(call) for call in fake_claude.all()]
    assert calls[1:] == [(None, FAKE_TOKEN, {})], "the fallback must not see federation"
    logged = capsys.readouterr().err
    assert "workload identity federation call failed" in logged
    assert "Credit balance is too low" in logged
    assert FAKE_JWT not in logged


def test_without_an_oidc_endpoint_the_call_falls_back_to_the_next_credential(
    fake_claude, oidc, monkeypatch, capsys
):
    # A job without id-token: write gets no request URL.
    monkeypatch.delenv("ACTIONS_ID_TOKEN_REQUEST_URL")
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    assert artifact["status"] == "ok"
    assert [credentials(call) for call in fake_claude.all()] == [(None, FAKE_TOKEN, {})]
    assert "id-token: write" in capsys.readouterr().err


def test_a_failed_oidc_request_falls_back_without_naming_the_endpoint(
    fake_claude, oidc, monkeypatch, capsys
):
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_URL", "http://127.0.0.1:9/token?api-version=2.0")
    assert pr_review.review(make_context(), token=FAKE_TOKEN)["status"] == "ok"
    assert [credentials(call) for call in fake_claude.all()] == [(None, FAKE_TOKEN, {})]
    logged = capsys.readouterr().err
    assert "OIDC token request failed" in logged
    assert REQUEST_TOKEN not in logged


def test_without_the_rule_id_the_call_runs_as_before(fake_claude, oidc, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_FEDERATION_RULE_ID")
    monkeypatch.setenv(pr_review_claude.API_KEY_ENV, FAKE_KEY)
    assert pr_review.review(make_context(), token=FAKE_TOKEN)["status"] == "ok"
    assert [credentials(call) for call in fake_claude.all()] == [(FAKE_KEY, None, {})]
    assert oidc == []


def test_an_answer_that_echoes_the_identity_token_is_refused(fake_claude, oidc, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_STDOUT", result_json(text=f"leak: {FAKE_JWT}"))
    request = {"model": "sonnet", "messages": [{"content": "system"}, {"content": "user"}]}
    with pytest.raises(pr_review_claude.ProviderError, match="contains a credential"):
        pr_review_claude.run_claude(request, FAKE_TOKEN)
    assert len(fake_claude.all()) == 1


def test_federation_alone_is_a_credential_for_the_review(fake_claude, oidc, monkeypatch):
    monkeypatch.delenv(pr_review_claude.TOKEN_ENV, raising=False)
    assert pr_review.review(make_context())["status"] == "ok"
    assert len(fake_claude.all()) == 1
