"""A fake runner OIDC endpoint for the federation tests (ADR-0041).

One local HTTP server answers the runner's OIDC token request (GET) and
records every request; with ``oidc_cut_short`` it closes the connection
mid-body. test_pr_review_claude_federation.py uses it.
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
FEDERATION = {
    "ANTHROPIC_FEDERATION_RULE_ID": "fdrl_test",
    "ANTHROPIC_ORGANIZATION_ID": "00000000-0000-0000-0000-000000000000",
    "ANTHROPIC_SERVICE_ACCOUNT_ID": "svac_test",
    "ANTHROPIC_WORKSPACE_ID": "wrkspc_test",
}


@dataclass
class FakeFederation:
    """The server's base URL, what it was asked, and whether it cuts its answer short."""

    url: str
    oidc_requests: list[dict] = field(default_factory=list)
    oidc_cut_short: bool = False


@contextmanager
def serve_federation(monkeypatch: pytest.MonkeyPatch) -> Generator[FakeFederation]:
    """Serve the fake, point the runner's OIDC variables at it, set the federation ones."""
    fake: FakeFederation  # set below, before the server answers anything

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            query = parse_qs(urlsplit(self.path).query)
            fake.oidc_requests.append({"query": query, "auth": self.headers["Authorization"]})
            body = json.dumps({"value": FAKE_JWT}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if fake.oidc_cut_short:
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
