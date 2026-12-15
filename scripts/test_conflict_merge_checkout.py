"""What ``push`` refuses in the checkout it commits from (spec #1461, seam 2).

A conflicted path git left as one side's file without a marker, a HEAD or
MERGE_HEAD the check script moved, and a credential saved in the checkout's git
config each keep the remote's branch where it was.
"""

from __future__ import annotations

import json

import conflict_merge_push as cmp
import pytest
from test_conflict_merge_push import (
    BRANCH,
    CONFLICTED,
    Checkout,
    FakePull,
    _bare,
    _checkout,
    _git,
    conflicted_checkout,
    resolve_checkout,
)

BINARY = "logo.bin"
DELETED_ON_MAIN = "other.txt"


@pytest.fixture
def resolved(tmp_path, monkeypatch) -> Checkout:
    return resolve_checkout(conflicted_checkout(tmp_path, monkeypatch))


@pytest.fixture
def one_sided(tmp_path, monkeypatch) -> Checkout:
    """Besides the text conflict: a binary add/add and a modify/delete conflict, merged."""
    checkout = _checkout(tmp_path, monkeypatch, {CONFLICTED: "notes: main\n"})
    seed = tmp_path / "seed"
    _git(seed, "switch", "-q", BRANCH)
    (seed / BINARY).write_bytes(b"\0branch")
    (seed / DELETED_ON_MAIN).write_text("other: branch\n", encoding="utf-8")
    _git(seed, "add", BINARY, DELETED_ON_MAIN)
    _git(seed, "commit", "-qm", "branch binary")
    checkout.head = _git(seed, "rev-parse", "HEAD")
    _git(seed, "switch", "-q", "main")
    (seed / BINARY).write_bytes(b"\0main")
    _git(seed, "add", BINARY)
    _git(seed, "rm", "-q", DELETED_ON_MAIN)
    _git(seed, "commit", "-qm", "main binary")
    checkout.main = _git(seed, "rev-parse", "HEAD")
    _git(seed, "push", "-q", "origin", "main", BRANCH)
    _git(checkout.clone, "pull", "-q", "--ff-only")
    _git(checkout.clone, "fetch", "-q", "origin", "main")
    assert checkout.classify() == cmp.EXIT_OK
    checkout.start_merge()
    checkout.resolve()
    return checkout


def test_a_conflict_left_as_one_side_is_a_retryable_failure(one_sided, assert_exit_cause):
    stdout, stderr = assert_exit_cause(one_sided.push(FakePull(sha=one_sided.head)), cmp.EXIT_RETRY)
    assert json.loads(stdout)["paths"] == [BINARY, DELETED_ON_MAIN]
    assert BINARY in stderr and DELETED_ON_MAIN in stderr
    assert one_sided.outcome() is None
    assert one_sided.remote_tip() == one_sided.head


def test_a_side_the_model_stages_or_deletes_is_pushed(one_sided):
    _git(one_sided.clone, "add", BINARY)
    (one_sided.clone / DELETED_ON_MAIN).unlink()
    assert one_sided.push(FakePull(sha=one_sided.head)) == cmp.EXIT_OK
    assert one_sided.outcome()["outcome"] == cmp.PUSHED
    tip = one_sided.remote_tip()
    assert _bare(one_sided.remote, "ls-tree", "--name-only", tip).split() == [
        ".gitignore",
        BINARY,
        CONFLICTED,
    ]


def test_a_text_conflict_resolved_to_one_side_must_be_staged(resolved, assert_exit_cause):
    resolved.resolve("notes: main\n")
    _, stderr = assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_RETRY)
    assert CONFLICTED in stderr
    _git(resolved.clone, "add", CONFLICTED)
    assert resolved.push(FakePull(sha=resolved.head)) == cmp.EXIT_OK
    assert resolved.outcome()["outcome"] == cmp.PUSHED


@pytest.mark.parametrize(
    ("move", "cause"),
    [
        ("git update-ref HEAD HEAD~1", "HEAD is no longer the gate's head"),
        ("git update-ref MERGE_HEAD HEAD", "no merge of"),
    ],
)
def test_a_check_that_moves_head_or_merge_head_pushes_nothing(
    resolved, assert_exit_cause, move, cause
):
    # `git reset --soft` is refused during a merge; update-ref is not.
    resolved.set_check(move)
    _, stderr = assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_FAILED)
    assert cause in stderr
    assert resolved.outcome() is None
    assert resolved.remote_tip() == resolved.head
