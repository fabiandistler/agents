"""Tests for the action-kind table in pr_actions and the typed auto-merge outcome.

Every kind's operations, result detail and withhold rule live in one record
(``pr_actions.KINDS``); the writer names no kind, and no module compares an
auto-merge state with a string literal.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pr_actions
import pr_auto_merge
import pytest
from pr_actions import PlanError
from pr_apply_testkit import make_plan

SCRIPTS = Path(__file__).resolve().parent
# The kinds a plan carries; pr_publish.yml writes them into plan JSON with jq.
KIND_NAMES = {
    "post_inline_review",
    "set_labels",
    "upsert_comment",
    "request_reviewer",
    "assign",
    "enable_auto_merge",
    "disable_auto_merge",
    "set_status",
}


def test_every_kind_in_the_table_has_a_resolver_and_a_detail():
    assert set(pr_actions.KINDS) == KIND_NAMES
    for record in pr_actions.KINDS.values():
        assert callable(record.resolve)
        assert callable(record.detail)


def test_the_three_withhold_rules_belong_to_their_kinds():
    withholding = {kind for kind, record in pr_actions.KINDS.items() if record.withheld}

    assert withholding == {"set_status", "enable_auto_merge", "set_labels"}


def test_the_plan_validator_refuses_a_kind_missing_from_the_table():
    plan = make_plan([{"kind": "merge_now"}])

    with pytest.raises(PlanError, match="unsupported action kind: merge_now"):
        pr_actions.resolve_plan(plan)


def _string_constants(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def test_the_writer_names_no_action_kind():
    assert _string_constants(SCRIPTS / "pr_apply.py") & KIND_NAMES == set()


def _compares_with_refused(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            operands = [node.left, *node.comparators]
            if any(isinstance(op, ast.Constant) and op.value == "refused" for op in operands):
                return True
    return False


@pytest.mark.parametrize(
    "path",
    [path for path in sorted(SCRIPTS.glob("*.py")) if not path.name.startswith("test_")],
    ids=lambda path: path.name,
)
def test_no_module_compares_an_auto_merge_state_with_the_string_refused(path):
    assert not _compares_with_refused(ast.parse(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize(
    ("result", "outcome"),
    [
        ({"kind": "enable_auto_merge", "ok": True, "armed": True}, "ARMED"),
        ({"kind": "enable_auto_merge", "ok": True, "armed": False}, "REFUSED"),
        ({"kind": "enable_auto_merge", "ok": False, "detail": "HTTP 502"}, "FAILED"),
        ({"kind": "set_status", "ok": True, "detail": "set"}, None),
    ],
    ids=["armed", "refused", "failed", "another kind"],
)
def test_the_outcome_reads_the_result_the_writer_reports(result, outcome):
    expected = None if outcome is None else pr_auto_merge.AutoMergeOutcome[outcome]

    assert pr_auto_merge.AutoMergeOutcome.of(result) is expected


def test_each_outcome_round_trips_through_its_result_fields():
    for outcome in pr_auto_merge.AutoMergeOutcome:
        result = {"kind": "enable_auto_merge", "ok": True, **outcome.result_fields()}

        assert pr_auto_merge.AutoMergeOutcome.of(result) is outcome
