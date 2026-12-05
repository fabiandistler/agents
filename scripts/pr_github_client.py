"""The GitHub REST transport shared by the PR review pipeline.

``GitHubClient`` is a small stdlib client with an injectable opener, so tests
run without a network. ``FetchError`` is the one error every GitHub call
raises; ``REPO_PATTERN`` is the OWNER/REPO shape every API path is built from.
``client_from_env`` builds the client from the GITHUB_TOKEN environment
variable. ``get_json`` and ``paginate`` decode the JSON a ``ReadClient`` returns.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

BASE_URL = "https://api.github.com"
TIMEOUT_SECONDS = 30
JSON_ACCEPT = "application/vnd.github+json"
USER_AGENT = "agents-pr-review"
API_VERSION = "2022-11-28"

REPO_PATTERN = re.compile(r"^[^/\s]+/[^/\s]+$")
PER_PAGE = 100
HTTP_NOT_FOUND = 404
# GitHub's own error text ("Resource not accessible by integration", "API rate
# limit exceeded ...") tells a missing scope from a limit; a cap keeps it one
# short line.
MAX_API_REASON = 200


class FetchError(RuntimeError):
    """A GitHub request failed or returned an unusable payload."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class MissingTokenError(FetchError):
    """No token was supplied and no client was injected."""


@dataclass(frozen=True)
class Response:
    """The parts of an HTTP response this pipeline reads."""

    status: int
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


class ReadClient(Protocol):
    """The read surface ``fetch_context`` needs; ``GitHubClient`` and fakes implement it."""

    def get(
        self,
        path: str,
        params: dict[str, object] | None = None,
        accept: str | None = None,
    ) -> Response: ...


class GitHubClient:
    """A small stdlib REST client with injectable transport for tests."""

    def __init__(
        self,
        token: str | None,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        self.token = token
        self._opener: Callable[..., Any] = opener or urllib.request.urlopen

    def get(
        self,
        path: str,
        params: dict[str, object] | None = None,
        accept: str | None = None,
    ) -> Response:
        return self._request("GET", path, params=params, accept=accept)

    def post(self, path: str, payload: dict[str, object] | None = None) -> Response:
        return self._request("POST", path, payload=payload)

    def patch(self, path: str, payload: dict[str, object] | None = None) -> Response:
        return self._request("PATCH", path, payload=payload)

    def delete(self, path: str, payload: dict[str, object] | None = None) -> Response:
        return self._request("DELETE", path, payload=payload)

    def _request(
        self,
        method: str,
        path: str,
        params: dict[str, object] | None = None,
        accept: str | None = None,
        payload: dict[str, object] | None = None,
    ) -> Response:
        url = BASE_URL + path
        if params:
            url = f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
        headers = {
            "Accept": accept or JSON_ACCEPT,
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": USER_AGENT,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        # BASE_URL is fixed; repo and number are validated before this call.
        request = urllib.request.Request(  # noqa: S310
            url, data=data, headers=headers, method=method
        )
        try:
            with self._opener(request, timeout=TIMEOUT_SECONDS) as response:
                return Response(
                    status=response.status,
                    body=response.read(),
                    headers=dict(response.headers),
                )
        except urllib.error.HTTPError as error:
            raise FetchError(
                f"GitHub API returned {error.code} for {method} {path}{_api_reason(error)}",
                status=error.code,
            ) from error
        except urllib.error.URLError as error:
            raise FetchError(f"GitHub API request failed for {path}: {error.reason}") from error


InjectedClient = TypeVar("InjectedClient")


def client_from_env(client: InjectedClient | None = None) -> InjectedClient | GitHubClient:
    """``client`` when a test injected one, else a ``GitHubClient`` for GITHUB_TOKEN.

    The token comes from the environment. Raises ``MissingTokenError`` when neither is there.
    """
    if client is not None:
        return client
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise MissingTokenError("GITHUB_TOKEN is not set")
    return GitHubClient(token)


def _api_reason(error: urllib.error.HTTPError) -> str:
    """``": <message>"`` from GitHub's JSON error body, or "" when it has none."""
    try:
        payload = json.loads(error.read().decode("utf-8"))
    except (OSError, ValueError):
        return ""
    message = payload.get("message") if isinstance(payload, dict) else None
    if not isinstance(message, str) or not message.strip():
        return ""
    return ": " + " ".join(message.split())[:MAX_API_REASON]


def get_json(client: ReadClient, path: str, params: dict[str, object] | None = None) -> Any:
    """GET ``path`` and decode the JSON body; ``FetchError`` on anything else."""
    response = client.get(path, params=params)
    try:
        return response.json()
    except ValueError as error:
        raise FetchError(f"GitHub API returned invalid JSON for {path}") from error


def paginate(client: ReadClient, path: str, params: dict[str, object] | None = None) -> list[dict]:
    """GET every page of the list at ``path``; each item must be a JSON object."""
    items: list[dict] = []
    page = 1
    while True:
        page_items = get_json(
            client, path, params={**(params or {}), "per_page": PER_PAGE, "page": page}
        )
        if not isinstance(page_items, list):
            raise FetchError(f"GitHub API returned an unexpected payload for {path}")
        for item in page_items:
            if not isinstance(item, dict):
                raise FetchError(f"GitHub API returned a non-object item for {path}")
            items.append(item)
        if len(page_items) < PER_PAGE:
            return items
        page += 1
