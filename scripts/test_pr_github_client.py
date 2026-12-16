"""Tests for the REST client and the CLI of scripts/pr_github.py; none touches the network."""

from __future__ import annotations

import http.client
import io
import json
import subprocess
import sys
import urllib.error
from email.message import Message

import pr_github
import pr_github_client
import pytest
from pr_github_fake import NUMBER, REPO, SCRIPT, FakeClient, FakePullRequest, api_file, fetch


def test_missing_token_without_an_injected_client_raises_before_any_request(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    with pytest.raises(pr_github_client.MissingTokenError):
        pr_github.fetch_context(REPO, NUMBER)

    with pytest.raises(pr_github_client.MissingTokenError):
        pr_github.fetch_context(REPO, NUMBER, token="")


@pytest.mark.parametrize("token", [None, ""])
def test_client_from_env_without_a_token_raises_missing_token(monkeypatch, token):
    if token is None:
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    else:
        monkeypatch.setenv("GITHUB_TOKEN", token)

    with pytest.raises(pr_github_client.MissingTokenError, match="GITHUB_TOKEN is not set"):
        pr_github_client.client_from_env()


def test_client_from_env_returns_an_injected_client_without_reading_the_token(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    injected = FakeClient(FakePullRequest())

    assert pr_github_client.client_from_env(injected) is injected


def test_client_from_env_builds_a_github_client_from_the_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "dummy")

    client = pr_github_client.client_from_env()

    assert isinstance(client, pr_github_client.GitHubClient)
    assert client.token == "dummy"  # noqa: S105 - not a credential


class FakeHTTPResponse:
    def __init__(self, body: bytes, status: int = 200, headers: dict | None = None) -> None:
        self._body = body
        self.status = status
        self.headers = headers or {}

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None


def test_github_client_sends_auth_and_parses_json():
    captured = {}

    def opener(request, timeout=None):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeHTTPResponse(b'{"ok": true}')

    client = pr_github_client.GitHubClient("s3cret-token", opener=opener)

    response = client.get("/repos/o/r", params={"page": 2})

    assert response.json() == {"ok": True}
    request = captured["request"]
    assert request.full_url == "https://api.github.com/repos/o/r?page=2"
    assert request.get_header("Authorization") == "Bearer s3cret-token"
    assert request.get_header("Accept") == "application/vnd.github+json"
    assert captured["timeout"] == 30


@pytest.mark.parametrize(
    ("method", "payload"),
    [
        ("post", {"a": 1}),
        ("patch", {"a": 1}),
        ("delete", None),
    ],
)
def test_client_write_helpers_send_the_named_method(method, payload):
    captured = {}

    def opener(request, timeout=None):
        captured["request"] = request
        return FakeHTTPResponse(b"{}")

    client = pr_github_client.GitHubClient("token", opener=opener)

    getattr(client, method)("/repos/o/r/thing", payload)

    request = captured["request"]
    assert request.get_method() == method.upper()
    if payload is None:
        assert request.data is None
    else:
        assert json.loads(request.data) == payload


def test_http_error_becomes_fetch_error_without_leaking_the_token():
    def opener(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url,
            403,
            "Forbidden",
            Message(),
            io.BytesIO(b'{"message": "nope"}'),
        )

    client = pr_github_client.GitHubClient("s3cret-token", opener=opener)

    with pytest.raises(pr_github_client.FetchError) as info:
        client.get("/repos/o/r")

    assert info.value.status == 403
    assert "403" in str(info.value)
    assert "s3cret-token" not in str(info.value)


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (
            b'{"message": "Resource not accessible by integration"}',
            ": Resource not accessible by integration",
        ),
        (b'{"message": "line one\\n  line two"}', ": line one line two"),
        (b"<html>not json</html>", ""),
        (b'{"errors": []}', ""),
        (b'["a list"]', ""),
        (b"", ""),
    ],
)
def test_http_error_names_the_method_and_githubs_reason(body, reason):
    # GET and POST on /issues/<n>/comments failed with the same text, so a 403
    # did not tell the list from the comment; GitHub's message says why.
    def opener(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 403, "Forbidden", Message(), io.BytesIO(body)
        )

    client = pr_github_client.GitHubClient("token", opener=opener)

    with pytest.raises(pr_github_client.FetchError) as info:
        client.post("/repos/o/r/issues/7/comments", {"body": "x"})

    assert (
        str(info.value) == f"GitHub API returned 403 for POST /repos/o/r/issues/7/comments{reason}"
    )
    assert info.value.status == 403


def test_http_error_caps_githubs_reason():
    long_reason = "x" * 1000

    def opener(request, timeout=None):
        body = json.dumps({"message": long_reason}).encode("utf-8")
        raise urllib.error.HTTPError(
            request.full_url, 422, "Unprocessable", Message(), io.BytesIO(body)
        )

    client = pr_github_client.GitHubClient("token", opener=opener)

    with pytest.raises(pr_github_client.FetchError) as info:
        client.get("/repos/o/r")

    capped = "x" * pr_github_client.MAX_API_REASON
    assert str(info.value) == f"GitHub API returned 422 for GET /repos/o/r: {capped}"


def test_network_error_becomes_fetch_error():
    def opener(request, timeout=None):
        raise urllib.error.URLError("connection refused")

    client = pr_github_client.GitHubClient("token", opener=opener, sleep=lambda seconds: None)

    with pytest.raises(pr_github_client.FetchError) as info:
        client.get("/repos/o/r")

    assert "connection refused" in str(info.value)


def _status_error(request, status: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(request.full_url, status, "error", Message(), io.BytesIO(b""))


class ScriptedOpener:
    """Answers each request with the next outcome: an HTTP status or an exception to raise."""

    def __init__(self, *outcomes: int | BaseException) -> None:
        self.outcomes = list(outcomes)
        self.methods: list[str] = []

    def __call__(self, request, timeout=None):
        self.methods.append(request.get_method())
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        if outcome >= 400:
            raise _status_error(request, outcome)
        return FakeHTTPResponse(b'{"ok": true}', status=outcome)


def _retrying_client(opener: ScriptedOpener) -> tuple[pr_github_client.GitHubClient, list[float]]:
    slept: list[float] = []
    return pr_github_client.GitHubClient("token", opener=opener, sleep=slept.append), slept


@pytest.mark.parametrize("status", [502, 503, 504])
def test_get_retries_a_transient_status_and_returns_the_next_success(status):
    # Rework gate run 49319794802 failed on one 503 for an issue's comments (#1447).
    opener = ScriptedOpener(status, 200)
    client, slept = _retrying_client(opener)

    response = client.get("/repos/o/r/issues/1/comments")

    assert response.json() == {"ok": True}
    assert opener.methods == ["GET", "GET"]
    assert slept == [pr_github_client.RETRY_DELAYS_SECONDS[0]]


def test_get_gives_up_after_three_transient_statuses():
    opener = ScriptedOpener(503, 503, 503)
    client, slept = _retrying_client(opener)

    with pytest.raises(pr_github_client.FetchError) as info:
        client.get("/repos/o/r")

    assert info.value.status == 503
    assert len(opener.methods) == 3
    assert slept == list(pr_github_client.RETRY_DELAYS_SECONDS)


@pytest.mark.parametrize(
    "error",
    [
        http.client.RemoteDisconnected("Remote end closed connection without response"),
        ConnectionResetError("connection reset by peer"),
        urllib.error.URLError("temporary failure in name resolution"),
    ],
)
def test_get_retries_a_connection_error_and_then_raises_fetch_error(error):
    # Implementer-queue run 49428217676 died on a raw RemoteDisconnected (#1481).
    opener = ScriptedOpener(error, error, error)
    client, _ = _retrying_client(opener)

    with pytest.raises(pr_github_client.FetchError) as info:
        client.get("/repos/o/r/issues")

    assert len(opener.methods) == 3
    assert info.value.status is None
    assert "/repos/o/r/issues" in str(info.value)


def test_get_does_not_retry_a_status_that_is_not_transient():
    opener = ScriptedOpener(404)
    client, slept = _retrying_client(opener)

    with pytest.raises(pr_github_client.FetchError):
        client.get("/repos/o/r")

    assert len(opener.methods) == 1
    assert slept == []


@pytest.mark.parametrize("method", ["post", "patch", "delete"])
@pytest.mark.parametrize(
    "outcome", [503, http.client.RemoteDisconnected("Remote end closed connection")]
)
def test_writes_are_never_retried(method, outcome):
    # A write that reached GitHub before the error would run twice.
    opener = ScriptedOpener(outcome, 200)
    client, slept = _retrying_client(opener)

    with pytest.raises(pr_github_client.FetchError):
        getattr(client, method)("/repos/o/r/issues/1/comments", {"body": "x"})

    assert opener.methods == [method.upper()]
    assert slept == []


def test_cli_writes_the_context_and_exits_zero(tmp_path, monkeypatch, capsys):
    context = fetch(FakeClient())
    monkeypatch.setattr(
        pr_github, "fetch_context", lambda repo, number, token=None, linked_issues=False: context
    )
    output = tmp_path / "context.json"

    code = pr_github.main(["--pr", str(NUMBER), "--repo", REPO, "--output", str(output)])

    assert code == 0
    assert json.loads(output.read_text(encoding="utf-8")) == context
    assert json.loads(capsys.readouterr().out)["output"] == str(output)


def test_cli_prints_a_bounded_summary_without_output(monkeypatch, capsys):
    # The full context carries the diff (up to 400 KB); stdout gets a summary.
    context = fetch(
        FakeClient(
            FakePullRequest(
                file_pages=([api_file("docs/guide.md")],), diff="+" + "x" * 300_000 + "\n"
            )
        )
    )
    monkeypatch.setattr(
        pr_github, "fetch_context", lambda repo, number, token=None, linked_issues=False: context
    )

    code = pr_github.main(["--pr", str(NUMBER), "--repo", REPO])

    out = capsys.readouterr().out
    assert code == 0
    assert len(out) < 1000
    summary = json.loads(out)
    assert "diff" not in summary
    assert summary["number"] == NUMBER
    assert summary["head_sha"] == "abc123"
    assert summary["files"] == 1
    assert summary["diff_status"] == "complete"
    assert summary["diff_bytes"] == 300_002
    assert summary["output"] is None


def test_cli_maps_missing_token_to_exit_five(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    code = pr_github.main(["--pr", str(NUMBER), "--repo", REPO])

    assert code == 5


def test_cli_maps_fetch_failure_to_exit_four(monkeypatch):
    def fail(repo, number, token=None, linked_issues=False):
        raise pr_github_client.FetchError("boom")

    monkeypatch.setattr(pr_github, "fetch_context", fail)

    assert pr_github.main(["--pr", str(NUMBER), "--repo", REPO]) == 4


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--pr", str(NUMBER)],
        ["--repo", REPO],
        ["--pr", "zero", "--repo", REPO],
        ["--pr", "0", "--repo", REPO],
        ["--pr", str(NUMBER), "--repo", "no-slash"],
        ["--pr", str(NUMBER), "--repo", REPO, "--unknown"],
    ],
)
def test_cli_usage_errors_exit_two(argv):
    assert pr_github.main(argv) == 2


def test_cli_output_write_failure_exits_six(tmp_path, monkeypatch):
    monkeypatch.setattr(
        pr_github,
        "fetch_context",
        lambda repo, number, token=None, linked_issues=False: {"schema_version": 1, "files": []},
    )

    assert pr_github.main(["--pr", str(NUMBER), "--repo", REPO, "--output", str(tmp_path)]) == 6


def test_cli_help_is_short_and_documents_exit_codes():
    result = subprocess.run(  # noqa: S603 -- fixed interpreter and script path, no shell
        [sys.executable, str(SCRIPT), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert len(result.stdout.splitlines()) < 25
    assert "usage:" in result.stdout
    assert "exit:" in result.stdout
    assert result.stderr == ""
