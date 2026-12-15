"""What ``push`` refuses in the checkout it commits from (spec #1461, seam 2).

A conflicted path git left as one side's file without a marker, a HEAD or
MERGE_HEAD the check script moved, and a credential saved in the checkout's git
config each keep the remote's branch where it was.
"""

from __future__ import annotations

import base64
import json
import subprocess

import conflict_merge_push as cmp
import pytest
from test_conflict_merge_push import (
    BRANCH,
    CONFLICTED,
    PUSH_TOKEN,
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


def test_the_push_alone_gets_the_token_through_its_environment(resolved, monkeypatch):
    runs: list[tuple[list[str], dict]] = []
    real = subprocess.run

    def recording(argv, **kwargs):
        runs.append((list(argv), kwargs.get("env") or {}))
        return real(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", recording)
    assert resolved.push(FakePull(sha=resolved.head)) == cmp.EXIT_OK
    assert resolved.outcome()["outcome"] == cmp.PUSHED
    basic = base64.b64encode(f"x-access-token:{PUSH_TOKEN}".encode()).decode()
    header = {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
        "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
    }
    for argv, env in runs:
        assert not any(PUSH_TOKEN in arg or basic in arg for arg in argv)
        given = header.items() <= env.items()
        assert given == ("push" in argv), argv
        if argv[0] == "bash":
            assert not any(PUSH_TOKEN in value or basic in value for value in env.values())


def _include_header(checkout: Checkout) -> None:
    """actions/checkout v6: the header lives in a file that .git/config includes."""
    included = checkout.root / "checkout-credentials.config"
    included.write_text(
        '[http "https://github.com/"]\n\textraheader = AUTHORIZATION: basic c2VjcmV0\n',
        encoding="utf-8",
    )
    _git(checkout.clone, "config", f"includeIf.gitdir:{checkout.clone}/.git.path", str(included))


@pytest.mark.parametrize(
    "save",
    [
        lambda c: _git(
            c.clone,
            "config",
            "http.https://github.com/.extraheader",
            "AUTHORIZATION: basic c2VjcmV0",
        ),
        _include_header,
        lambda c: _git(
            c.clone, "remote", "add", "mirror", "https://x-access-token:secret@github.com/o/r.git"
        ),
    ],
    ids=["extraheader", "included-extraheader", "password-in-url"],
)
def test_a_saved_credential_stops_push_before_the_check_script(resolved, assert_exit_cause, save):
    save(resolved)
    ran = resolved.root / "check-ran"
    resolved.set_check(f"touch {ran}")
    _, stderr = assert_exit_cause(resolved.push(FakePull(sha=resolved.head)), cmp.EXIT_USAGE)
    assert "persist-credentials: false" in stderr
    assert "secret" not in stderr and "c2VjcmV0" not in stderr
    assert not ran.exists()
    assert resolved.outcome() is None
    assert resolved.remote_tip() == resolved.head


def test_a_credential_helper_and_a_user_name_are_no_saved_credential(resolved):
    """claude-code-action's helper reads GH_TOKEN, which the check script does not get."""
    _git(resolved.clone, "config", "credential.https://github.com.helper", "!/no/such/helper")
    _git(resolved.clone, "remote", "add", "mirror", "https://x-access-token@github.com/o/r.git")
    assert resolved.push(FakePull(sha=resolved.head)) == cmp.EXIT_OK
    assert resolved.outcome()["outcome"] == cmp.PUSHED
