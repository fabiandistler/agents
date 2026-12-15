"""The credential probe before each agent run's model step (ADR-0041).

A local server stands in for the runner's OIDC endpoint and the Anthropic
API. Only a successful one-token call chooses API credit; an empty switch, a
refused exchange, a refused call (the credit used up), a network error and
an OIDC answer cut off mid-body each choose the subscription. Nothing printed
holds a token or a response body.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import agent_run_credential
import pytest
from federation_testkit import (
    EXCHANGE_PATH,
    FAKE_ACCESS_TOKEN,
    FAKE_JWT,
    MESSAGES_PATH,
    REQUEST_TOKEN,
    FakeFederation,
    serve_federation,
)

SCRIPT = Path(__file__).resolve().parent / "agent_run_credential.py"
# The step outputs that choose API credit: every federation setting, by its exchange field.
API_CREDIT = {
    "federation_rule_id": "fdrl_test",
    "organization_id": "00000000-0000-0000-0000-000000000000",
    "service_account_id": "svac_test",
    "workspace_id": "wrkspc_test",
}
CREDIT_USED_UP = {
    "type": "error",
    "error": {"type": "invalid_request_error", "message": "Your credit balance is too low"},
}


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch):
    with serve_federation(monkeypatch) as fake:
        monkeypatch.setattr(agent_run_credential, "API_URL", fake.url)
        yield fake


def choose(capsys: pytest.CaptureFixture[str]) -> tuple[dict[str, str], str]:
    """The step outputs and the log of one probe; neither may hold a token."""
    assert agent_run_credential.main([]) == agent_run_credential.EXIT_OK
    printed, logged = capsys.readouterr()
    for token in (FAKE_JWT, FAKE_ACCESS_TOKEN, REQUEST_TOKEN):
        assert token not in printed + logged
    return dict(line.split("=", 1) for line in printed.splitlines()), logged


def test_a_successful_one_token_call_chooses_api_credit(api: FakeFederation, capsys):
    outputs, logged = choose(capsys)
    assert outputs == API_CREDIT
    assert "API credit" in logged
    exchange, call = api.api_requests
    assert exchange["path"] == EXCHANGE_PATH
    # The fields of a real exchange; their sources are cited next to `exchange` in _probe.
    assert exchange["body"] == {
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "assertion": FAKE_JWT,
        **API_CREDIT,
    }
    assert call["path"] == MESSAGES_PATH
    assert call["headers"]["authorization"] == f"Bearer {FAKE_ACCESS_TOKEN}"
    assert call["body"]["model"] == agent_run_credential.PROBE_MODEL
    assert call["body"]["max_tokens"] == 1
    assert [request["query"]["audience"] for request in api.oidc_requests] == [
        ["https://api.anthropic.com"]
    ]


@pytest.mark.parametrize("status", [400, 402, 429])
def test_a_refused_one_token_call_chooses_the_subscription(api: FakeFederation, capsys, status):
    api.answers[MESSAGES_PATH] = (status, CREDIT_USED_UP)
    outputs, logged = choose(capsys)
    assert outputs == {}
    assert f"the one-token call was refused (HTTP {status})" in logged
    assert "credit balance" not in logged, "the response body stays out of the log"


def test_a_refused_exchange_chooses_the_subscription_without_a_call(api: FakeFederation, capsys):
    api.answers[EXCHANGE_PATH] = (
        401,
        {"error": "invalid_grant", "error_description": "jti_reused"},
    )
    outputs, logged = choose(capsys)
    assert outputs == {}
    assert [request["path"] for request in api.api_requests] == [EXCHANGE_PATH]
    assert "the token exchange was refused (HTTP 401)" in logged
    assert "jti_reused" not in logged


def test_an_exchange_without_an_access_token_chooses_the_subscription(api: FakeFederation, capsys):
    api.answers[EXCHANGE_PATH] = (200, {"token_type": "Bearer"})
    outputs, logged = choose(capsys)
    assert outputs == {}
    assert "without an access token" in logged
    assert len(api.api_requests) == 1


def test_an_empty_switch_chooses_the_subscription_without_a_request(
    api: FakeFederation, capsys, monkeypatch
):
    monkeypatch.setenv("ANTHROPIC_FEDERATION_RULE_ID", " ")
    outputs, logged = choose(capsys)
    assert outputs == {}
    assert "ANTHROPIC_FEDERATION_RULE_ID is empty" in logged
    assert api.oidc_requests == [] and api.api_requests == []


def test_a_network_error_chooses_the_subscription(api: FakeFederation, capsys, monkeypatch):
    # Port 9 (discard) has no listener on the test host.
    monkeypatch.setattr(agent_run_credential, "API_URL", "http://127.0.0.1:9")
    outputs, logged = choose(capsys)
    assert outputs == {}
    assert "the token exchange failed (URLError)" in logged


def test_an_oidc_answer_cut_off_mid_body_chooses_the_subscription(api: FakeFederation, capsys):
    # http.client.IncompleteRead: neither a URLError nor any other OSError.
    api.oidc_cut_short = True
    outputs, logged = choose(capsys)
    assert outputs == {}
    assert "the GitHub OIDC token request failed: IncompleteRead" in logged
    assert len(api.oidc_requests) == 1 and api.api_requests == []


def test_without_an_oidc_token_the_probe_chooses_the_subscription(
    api: FakeFederation, capsys, monkeypatch
):
    # A job without id-token: write gets no request URL.
    monkeypatch.delenv("ACTIONS_ID_TOKEN_REQUEST_URL")
    outputs, logged = choose(capsys)
    assert outputs == {}
    assert "id-token: write" in logged
    assert api.api_requests == []


@pytest.mark.parametrize("value", ["fdrl_test\nworkspace_id=other", "fdrl test"])
def test_a_variable_that_is_no_id_chooses_the_subscription(
    api: FakeFederation, capsys, monkeypatch, value
):
    # A newline would add a step output of its own.
    monkeypatch.setenv("ANTHROPIC_FEDERATION_RULE_ID", value)
    outputs, logged = choose(capsys)
    assert outputs == {}
    assert "holds more than an ID" in logged
    assert api.oidc_requests == []


def test_an_empty_workspace_stays_out_of_the_exchange_and_the_outputs(
    api: FakeFederation, capsys, monkeypatch
):
    monkeypatch.setenv("ANTHROPIC_WORKSPACE_ID", "")
    outputs, _ = choose(capsys)
    expected = {name: value for name, value in API_CREDIT.items() if name != "workspace_id"}
    assert outputs == expected
    assert "workspace_id" not in api.api_requests[0]["body"]


def test_an_unknown_flag_is_a_usage_error(assert_exit_cause):
    run = subprocess.run(  # noqa: S603 -- the script under test, fixed argv
        [sys.executable, str(SCRIPT), "--bogus"], capture_output=True, text=True, check=False
    )
    _, stderr = assert_exit_cause(run, 2)
    assert "--bogus" in stderr
