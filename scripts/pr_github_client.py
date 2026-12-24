"""The GitHub REST transport shared by the PR review pipeline and the factory tasks.

``GitHubClient`` is a small stdlib client with an injectable opener, so tests
run without a network. ``FetchError`` is the one error every GitHub call
raises; ``REPO_PATTERN`` is the OWNER/REPO shape every API path is built from.
A GET that meets a 502, 503 or 504 or a dropped connection is retried
(``RETRY_DELAYS_SECONDS``); a write is sent once. ``client_from_env`` builds
the client from the GITHUB_TOKEN environment variable. ``get_json``,
``iter_items`` and ``paginate`` decode the JSON a ``ReadClient`` returns.
``send_operation`` sends one ``Operation`` through a ``WriteClient``; an error
status arrives as ``FetchError`` from the client, and ``GraphQLRefused`` is
raised for a refused mutation.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

BASE_URL = "https://api.github.com"
TIMEOUT_SECONDS = 30
JSON_ACCEPT = "application/vnd.github+json"
USER_AGENT = "agents-pr-review"
API_VERSION = "2022-11-28"

# GitHub has no REST endpoint for some writes (auto-merge); they are GraphQL
# mutations sent to this path.
GRAPHQL_PATH = "/graphql"
REPO_PATTERN = re.compile(r"^[^/\s]+/[^/\s]+$")
PER_PAGE = 100
HTTP_NOT_FOUND = 404
# GitHub's own error text ("Resource not accessible by integration", "API rate
# limit exceeded ...") tells a missing scope from a limit; a cap keeps it one
# short line.
MAX_API_REASON = 200
# One 503 or dropped connection failed whole factory runs (#1447, #1481). A GET
# changes nothing, so it is safe to send again; a write that reached GitHub
# before the error would run twice, so writes are never retried.
TRANSIENT_STATUSES = frozenset({502, 503, 504})
# The waits before the second and the third GET attempt.
RETRY_DELAYS_SECONDS = (1.0, 3.0)


class FetchError(RuntimeError):
    """A GitHub request failed or returned an unusable payload."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class MissingTokenError(FetchError):
    """No token was supplied and no client was injected."""


class WriteError(RuntimeError):
    """A sent operation got an unusable response; an error status raises ``FetchError``."""


class GraphQLRefused(WriteError):
    """GitHub answered a GraphQL mutation with HTTP 200 and an errors list.

    ``errors`` holds GitHub's error entries as returned (each normally a dict
    with ``message`` and ``type``); it is empty when the body had no list.
    """

    def __init__(self, message: str, errors: list[object]) -> None:
        super().__init__(message)
        self.errors = errors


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


class WriteClient(Protocol):
    """The write surface ``send_operation`` needs; ``GitHubClient`` and fakes implement it."""

    def post(self, path: str, payload: dict[str, object] | None = None) -> Response: ...

    def patch(self, path: str, payload: dict[str, object] | None = None) -> Response: ...

    def delete(self, path: str, payload: dict[str, object] | None = None) -> Response: ...


class GitHubClient:
    """A small stdlib REST client with injectable transport for tests."""

    def __init__(
        self,
        token: str | None,
        opener: Callable[..., Any] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.token = token
        self._opener: Callable[..., Any] = opener or urllib.request.urlopen
        self._sleep = sleep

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
        delays = RETRY_DELAYS_SECONDS if method == "GET" else ()
        for delay in delays:
            try:
                return self._send(request, method, path)
            except FetchError as error:
                if not _transient(error):
                    raise
            self._sleep(delay)
        return self._send(request, method, path)

    def _send(self, request: urllib.request.Request, method: str, path: str) -> Response:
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
        # urlopen wraps errors while sending, not a connection the server drops
        # before it answers (http.client.RemoteDisconnected is a ConnectionResetError).
        except ConnectionResetError as error:
            raise FetchError(f"GitHub API request failed for {path}: {error}") from error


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


def _transient(error: FetchError) -> bool:
    """A 502, 503 or 504, or a connection error (``_send`` gives those no status)."""
    return error.status is None or error.status in TRANSIENT_STATUSES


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


def iter_items(
    client: ReadClient, path: str, params: dict[str, object] | None = None
) -> Iterator[dict]:
    """The items of the list at ``path``; the next page is read only when needed."""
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
            yield item
        if len(page_items) < PER_PAGE:
            return
        page += 1


def paginate(client: ReadClient, path: str, params: dict[str, object] | None = None) -> list[dict]:
    """GET every page of the list at ``path``; each item must be a JSON object."""
    return list(iter_items(client, path, params))


# --- Writes ------------------------------------------------------------------


@dataclass(frozen=True)
class Operation:
    """One HTTP request a write resolves to.

    ``tolerate`` names a status that counts as done: ``"missing"`` tolerates
    404, ``"already_exists"`` tolerates 422.
    """

    kind: str
    method: str
    path: str
    payload: dict[str, object] | None = None
    tolerate: str | None = None

    def as_json(self) -> dict:
        return {
            "kind": self.kind,
            "method": self.method,
            "path": self.path,
            "payload": self.payload,
        }


def _tolerated(operation: Operation, status: object) -> bool:
    if operation.tolerate == "already_exists" and status == 422:
        return True
    return operation.tolerate == "missing" and status == 404


def send_operation(client: WriteClient, operation: Operation) -> None:
    """Send one operation; a status it tolerates is not an error."""
    try:
        if operation.method == "POST":
            response = client.post(operation.path, operation.payload)
        elif operation.method == "PATCH":
            response = client.patch(operation.path, operation.payload)
        elif operation.method == "DELETE":
            response = client.delete(operation.path, operation.payload)
        else:  # pragma: no cover - callers only build the three methods above
            raise WriteError(f"unsupported method: {operation.method}")
    except FetchError as error:
        if _tolerated(operation, error.status):
            return
        raise
    if operation.path == GRAPHQL_PATH:
        _check_graphql(operation, response)


def _check_graphql(operation: Operation, response: Response) -> None:
    """GraphQL reports a refused mutation with HTTP 200 and an errors list."""
    try:
        body = response.json()
    except (UnicodeDecodeError, ValueError) as error:
        raise WriteError(f"{operation.kind}: GraphQL returned no JSON") from error
    errors = body.get("errors") if isinstance(body, dict) else None
    if not isinstance(body, dict) or errors:
        entries = errors if isinstance(errors, list) else []
        messages = [str(entry.get("message")) for entry in entries if isinstance(entry, dict)]
        raise GraphQLRefused(
            f"{operation.kind}: {'; '.join(messages) or 'unexpected response'}", entries
        )
