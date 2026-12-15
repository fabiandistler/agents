"""Tests for the write path of scripts/pr_github_client.py; none touches the network."""

from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path

import pr_auto_merge
import pr_github_client
import pytest
from pr_github_client import GraphQLRefused, Operation, Response, WriteError, send_operation

SCRIPTS = Path(__file__).resolve().parent


class WriteFake:
    """Answers every write with one response or raises one FetchError."""

    def __init__(self, answer: Response | pr_github_client.FetchError) -> None:
        self.answer = answer
        self.calls: list[tuple[str, str]] = []

    def _send(self, method: str, path: str) -> Response:
        self.calls.append((method, path))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def post(self, path: str, payload: dict[str, object] | None = None) -> Response:
        return self._send("POST", path)

    def patch(self, path: str, payload: dict[str, object] | None = None) -> Response:
        return self._send("PATCH", path)

    def delete(self, path: str, payload: dict[str, object] | None = None) -> Response:
        return self._send("DELETE", path)


def graphql(payload: object) -> Response:
    return Response(status=200, body=json.dumps(payload).encode("utf-8"))


@pytest.mark.parametrize(
    ("tolerate", "status"),
    [("missing", 404), ("already_exists", 422)],
)
def test_a_tolerated_status_is_not_an_error(tolerate, status):
    operation = Operation("create_label", "POST", "/repos/o/r/labels", {}, tolerate)

    send_operation(WriteFake(pr_github_client.FetchError("gone", status=status)), operation)
    send_operation(WriteFake(Response(status=status)), operation)


def test_an_untolerated_error_status_raises():
    operation = Operation("create_label", "POST", "/repos/o/r/labels", {}, "missing")

    with pytest.raises(pr_github_client.FetchError):
        send_operation(WriteFake(pr_github_client.FetchError("taken", status=422)), operation)
    with pytest.raises(WriteError, match="POST /repos/o/r/labels returned 422"):
        send_operation(WriteFake(Response(status=422)), operation)


def test_a_graphql_errors_list_raises_with_github_entries():
    entries = [{"message": "Pull request Pull request is in clean status", "type": "UNPROCESSABLE"}]
    operation = Operation("enable_auto_merge", "POST", pr_github_client.GRAPHQL_PATH, {})

    with pytest.raises(GraphQLRefused) as raised:
        send_operation(WriteFake(graphql({"errors": entries})), operation)

    assert raised.value.errors == entries
    assert str(raised.value) == "enable_auto_merge: Pull request Pull request is in clean status"


def test_a_graphql_body_without_a_list_raises_with_no_entries():
    operation = Operation("disable_auto_merge", "POST", pr_github_client.GRAPHQL_PATH, {})

    with pytest.raises(GraphQLRefused) as raised:
        send_operation(WriteFake(graphql(["not", "an", "object"])), operation)

    assert raised.value.errors == []
    assert str(raised.value) == "disable_auto_merge: unexpected response"


def test_a_graphql_success_passes():
    operation = Operation("disable_auto_merge", "POST", pr_github_client.GRAPHQL_PATH, {})

    send_operation(WriteFake(graphql({"data": {}})), operation)


def test_send_operation_names_no_operation_kind_and_no_refusal_message():
    source = inspect.getsource(pr_github_client.send_operation) + inspect.getsource(
        pr_github_client._check_graphql
    )

    assert "enable_auto_merge" not in source
    for message in pr_auto_merge.STATUS_REFUSALS:
        assert message not in source


@pytest.mark.parametrize("module", ["retro_gate", "consolidation_gate", "factory_failure"])
def test_factory_tasks_do_not_import_the_pr_publisher(module):
    tree = ast.parse((SCRIPTS / f"{module}.py").read_text(encoding="utf-8"))
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}

    assert not imported & {"pr_apply", "pr_actions"}
