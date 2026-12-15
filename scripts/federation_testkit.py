"""A fake runner OIDC endpoint and a fake Anthropic API for the federation tests (ADR-0041).

One local HTTP server answers the runner's OIDC token request (GET) and the
API's token exchange and messages calls (POST). It records every request and
answers a POST path with the status and JSON a test sets in ``answers``; with
``oidc_cut_short`` the OIDC endpoint closes the connection mid-body.
test_pr_review_claude_federation.py uses the OIDC endpoint alone,
test_agent_run_credential.py all three.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

FAKE_JWT = "eyJ-test-identity-token"
REQUEST_TOKEN = "runner-request-token"  # noqa: S105
FAKE_ACCESS_TOKEN = "sk-ant-oat01-test-access-token"  # noqa: S105
FEDERATION = {
    "ANTHROPIC_FEDERATION_RULE_ID": "fdrl_test",
    "ANTHROPIC_ORGANIZATION_ID": "00000000-0000-0000-0000-000000000000",
    "ANTHROPIC_SERVICE_ACCOUNT_ID": "svac_test",
    "ANTHROPIC_WORKSPACE_ID": "wrkspc_test",
}
EXCHANGE_PATH = "/v1/oauth/token"
MESSAGES_PATH = "/v1/messages"


@dataclass
class FakeFederation:
    """The server's base URL, what it was asked, and what it answers per POST path."""

    url: str
    oidc_requests: list[dict] = field(default_factory=list)
    api_requests: list[dict] = field(default_factory=list)
    oidc_cut_short: bool = False
    answers: dict[str, tuple[int, object]] = field(
        default_factory=lambda: {
            EXCHANGE_PATH: (200, {"access_token": FAKE_ACCESS_TOKEN, "expires_in": 3600}),
            MESSAGES_PATH: (200, {"type": "message", "content": []}),
        }
    )


@contextmanager
def serve_federation(monkeypatch: pytest.MonkeyPatch) -> Generator[FakeFederation]:
    """Serve the fakes, point the runner's OIDC variables at them, set the federation ones."""
    fake: FakeFederation  # set below, before the server answers anything

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            query = parse_qs(urlsplit(self.path).query)
            fake.oidc_requests.append({"query": query, "auth": self.headers["Authorization"]})
            self._answer(200, {"value": FAKE_JWT}, cut_short=fake.oidc_cut_short)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            fake.api_requests.append(
                {
                    "path": self.path,
                    "headers": {name.lower(): value for name, value in self.headers.items()},
                    "body": json.loads(self.rfile.read(length) or b"null"),
                }
            )
            self._answer(*fake.answers[self.path])

        def _answer(self, status: int, payload: object, *, cut_short: bool = False) -> None:
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if cut_short:
                # The length announces the whole body; half of it arrives, then the close.
                self.wfile.write(body[: len(body) // 2])
                self.close_connection = True
                return
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    fake = FakeFederation(url=f"http://127.0.0.1:{server.server_port}")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_URL", f"{fake.url}/token?api-version=2.0")
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", REQUEST_TOKEN)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    for name, value in FEDERATION.items():
        monkeypatch.setenv(name, value)
    try:
        yield fake
    finally:
        server.shutdown()
        server.server_close()
