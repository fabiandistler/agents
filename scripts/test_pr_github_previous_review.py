"""Tests for the previous review in the PR context (scripts/pr_github_previous_review.py).

The pull request lives in the shared ``factory_github_fake``; the sticky comment
is rendered by the real publish plan, so a change of its format fails here.
"""

from __future__ import annotations

import pr_github
import pr_plan
import pytest
from pr_context import check_context
from pr_context_testkit import make_context
from pr_publish_testkit import (
    BOT_AUTHOR,
    NUMBER,
    REPO,
    make_assessment,
    make_review,
    publish_github,
)

OLD = "a" * 40
NEW = "b" * 40
COMPARE = f"{OLD[:7]}...{NEW}"
GUIDE_PATCH = "@@ -10,3 +10,4 @@\n ctx\n-old\n+new\n+added"
FINDING = {
    "path": "docs/guide.md",
    "line": 12,
    "severity": "warning",
    "message": "The command name is wrong.",
    "suggestion": "Name `run` instead.",
}


def sticky_body(head_sha: str = OLD, risk: str = "low", **review: object) -> str:
    """The sticky comment the publish plan writes for a review of ``head_sha``."""
    fields = {"head_sha": head_sha, "verdict": "concerns", "findings": [FINDING], **review}
    plan = pr_plan.plan_publish(
        make_context(head_sha=head_sha),
        make_assessment(head_sha=head_sha, risk=risk),
        make_review(**fields),
    )
    return next(a["body"] for a in plan["actions"] if a["kind"] == "upsert_comment")


def compare(status: str = "ahead", files: list[dict] | None = None) -> dict:
    listed = files if files is not None else [delta_file("docs/guide.md", GUIDE_PATCH)]
    return {"status": status, "base_commit": {"sha": OLD}, "files": listed}


def delta_file(path: str, patch: str | None) -> dict:
    entry = {"filename": path, "status": "modified", "additions": 1, "deletions": 1}
    return entry if patch is None else {**entry, "patch": patch}


def github(sticky: str | None, author: str = BOT_AUTHOR, delta: dict | None = None):
    fake = publish_github(NEW, changed_paths=("docs/guide.md", "scripts/tool.py"))
    if sticky is not None:
        fake.add_comment(NUMBER, {"body": sticky, "user": {"login": author}})
    fake.compares[COMPARE] = delta if delta is not None else compare()
    return fake


def fetch(fake) -> dict:
    context = pr_github.fetch_context(REPO, NUMBER, client=fake, previous_review=True)
    assert check_context(context) == []
    return context


@pytest.mark.parametrize("risk", ["low", "medium"], ids=["plain", "human-first"])
def test_a_re_review_carries_the_previous_verdict_findings_and_the_pr_files_delta(risk):
    main_merge = delta_file("docs/other.md", "@@ -1 +1 @@\n-a\n+b")
    fake = github(
        sticky_body(risk=risk),
        delta=compare(files=[delta_file("docs/guide.md", GUIDE_PATCH), main_merge]),
    )

    assert fetch(fake)["previous_review"] == {
        "head_sha": OLD,
        "verdict": "concerns",
        "findings": [FINDING],
        "delta": f"diff --git a/docs/guide.md b/docs/guide.md\n{GUIDE_PATCH}\n",
        "delta_status": "complete",
    }


def test_the_inline_findings_block_of_pr_1540_is_read_too():
    body = (
        f"<!-- pr-review-bot -->\n## Automated PR review: risk **low**, verdict **concerns**\n\n"
        f"Reviewed commit `{OLD[:7]}`.\n\n**Findings**\n\nFindings without inline comments\n\n"
        "- `docs/guide.md:0` — **info**: No location.\n\n"
        "<details><summary>Inline findings (1)</summary>\n\n"
        "- `scripts/tool.py:3` — **warning**: Off by one.\n  - Fix: Start at 0.\n\n</details>"
    )

    findings = fetch(github(body))["previous_review"]["findings"]

    assert [tuple(finding.values()) for finding in findings] == [
        ("docs/guide.md", None, "info", "No location.", ""),
        ("scripts/tool.py", 3, "warning", "Off by one.", "Start at 0."),
    ]


@pytest.mark.parametrize(
    ("sticky", "author", "delta"),
    [
        (None, BOT_AUTHOR, None),
        (sticky_body(), "someone-else", None),
        (sticky_body(status="unavailable", verdict=None, findings=[]), BOT_AUTHOR, None),
        (sticky_body(head_sha=NEW), BOT_AUTHOR, None),
        (sticky_body(), BOT_AUTHOR, compare(status="diverged")),
        (sticky_body(), BOT_AUTHOR, compare(status="identical")),
    ],
    ids=["no-sticky", "human-copy", "unavailable", "same-head", "force-push", "identical"],
)
def test_without_a_usable_earlier_ok_review_the_review_is_a_first_review(sticky, author, delta):
    assert "previous_review" not in fetch(github(sticky, author, delta))


def test_an_unreachable_previous_head_is_a_first_review():
    fake = github(sticky_body())
    del fake.compares[COMPARE]

    assert "previous_review" not in fetch(fake)
    assert f"GET /repos/{REPO}/compare/{COMPARE}" in fake.requests


def test_a_pr_file_without_a_patch_in_the_delta_marks_it_truncated():
    fake = github(sticky_body(), delta=compare(files=[delta_file("scripts/tool.py", None)]))

    previous = fetch(fake)["previous_review"]

    assert (previous["delta"], previous["delta_status"]) == ("", "truncated")


def test_without_the_option_the_fetch_makes_no_compare_call():
    fake = github(sticky_body())

    context = pr_github.fetch_context(REPO, NUMBER, client=fake)

    assert "previous_review" not in context
    assert not any("/compare/" in request for request in fake.requests)


def test_the_cli_always_fetches_the_previous_review(monkeypatch):
    calls = []
    monkeypatch.setattr(pr_github, "fetch_context", lambda *a, **kw: calls.append(kw) or {})
    monkeypatch.setattr(pr_github, "_summary", lambda context, output: {})

    pr_github.main(["--pr", "42", "--repo", REPO])

    assert calls[0]["previous_review"] is True
