"""The implementer queue and a branch left behind: only commits of its own make it skip.

A sibling of test_implementer_queue.py, which holds the fake and is near the
20,000-byte file cap.
"""

from __future__ import annotations

import implementer_queue
from test_implementer_queue import REPO, dispatched_issue, run, start, waiting


def test_a_branch_with_no_commits_of_its_own_counts_as_absent():
    fake = waiting(12)
    fake.branches = {12}
    fake.ahead = {12: 0}
    outcome = start(fake)
    assert dispatched_issue(fake) == 12, "the claim reclaims such a branch"
    assert outcome.skipped == []
    assert f"/repos/{REPO}/compare/trunk...{'12'.zfill(40)}" in fake.reads


def test_a_branch_with_commits_of_its_own_is_still_skipped():
    fake = waiting(12, 13)
    fake.branches = {12, 13}
    fake.ahead = {12: 2, 13: 0}
    outcome = start(fake)
    assert dispatched_issue(fake) == 13
    assert outcome.skipped == [implementer_queue.Skip(12, "branch")]


def test_an_issue_without_a_branch_reads_no_comparison():
    fake = waiting(12)
    start(fake)
    assert dispatched_issue(fake) == 12
    assert not [path for path in fake.reads if "/compare/" in path]


def test_an_empty_branch_after_a_normal_run_is_dispatched():
    """A run that stopped at capacity after a claim left an empty branch behind."""
    fake = waiting(12)
    fake.runs = [run(12, conclusion="success")]
    fake.branches = {12}
    fake.ahead = {12: 0}
    start(fake)
    assert dispatched_issue(fake) == 12
