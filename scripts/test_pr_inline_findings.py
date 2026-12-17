"""Inline findings through the publish planner and GitHub writer."""

import json

import pr_apply
import pr_plan
import pr_publish
import pr_publish_step
import pytest
from pr_context_testkit import file_entry, make_context
from pr_github_client import FetchError
from pr_publish_testkit import (
    NUMBER,
    REPO,
    FakeGitHub,
    comment_action,
    make_assessment,
    make_review,
    publish_github,
    write_json,
)

DIFF = """\
diff --git a/docs/old.md b/docs/new guide.md
similarity index 75%
rename from docs/old.md
rename to docs/new guide.md
--- a/docs/old.md
+++ b/docs/new guide.md
@@ -5,3 +5,4 @@ heading
 context
-old
+new
+extra
 context
@@ -20 +21 @@ second hunk
-before
+after
\\ No newline at end of file
diff --git a/docs/deleted.md b/docs/deleted.md
deleted file mode 100644
--- a/docs/deleted.md
+++ /dev/null
@@ -1 +0,0 @@
-removed
"""
PATH = "docs/new guide.md"


def finding(message, line, path=PATH):
    return {
        "path": path,
        "line": line,
        "severity": "warning",
        "message": message,
        "suggestion": "Use the actual command.",
    }


def test_publish_plans_inline_review_on_head_lines_and_lists_only_unplaced_findings():
    context = make_context(
        diff=DIFF,
        files=[
            file_entry(PATH, status="renamed", renamed_from="docs/old.md"),
            file_entry("docs/deleted.md", status="removed"),
        ],
    )
    review = make_review(
        findings=[
            finding("Context finding.", 5),
            finding("Added finding.", 7),
            finding("Second hunk finding.", 21),
            finding("Between hunks.", 20),
            finding("No line.", None),
            finding("Removed line.", 1, "docs/deleted.md"),
            finding("Old path.", 5, "docs/old.md"),
        ]
    )

    plan = pr_plan.plan_publish(context, make_assessment(), review)
    operations = pr_apply.resolve_operations(plan)
    reviews = [operation for operation in operations if operation.path.endswith("/reviews")]

    assert len(reviews) == 1
    assert reviews[0].method == "POST"
    assert reviews[0].path == "/repos/fabiandistler/agents/pulls/42/reviews"
    payload = reviews[0].payload
    assert payload is not None
    assert payload["event"] == "COMMENT"
    assert payload["commit_id"] == "abc1234"
    assert payload["comments"] == [
        {
            "path": PATH,
            "line": 5,
            "side": "RIGHT",
            "body": "**warning**: Context finding.\n\nFix: Use the actual command.",
        },
        {
            "path": PATH,
            "line": 7,
            "side": "RIGHT",
            "body": "**warning**: Added finding.\n\nFix: Use the actual command.",
        },
        {
            "path": PATH,
            "line": 21,
            "side": "RIGHT",
            "body": "**warning**: Second hunk finding.\n\nFix: Use the actual command.",
        },
    ]
    sticky = comment_action(plan)["body"]
    assert "**Findings**" in sticky
    unplaced, inline = sticky.split("<details><summary>Inline findings (3)</summary>")
    assert "Findings without inline comments" in unplaced
    for message in ("Between hunks.", "No line.", "Removed line.", "Old path."):
        assert message in unplaced
    for message in ("Context finding.", "Added finding.", "Second hunk finding."):
        assert message not in unplaced
        assert message in inline
    assert review["summary"] in sticky
    assert len(review["findings"]) == 7


@pytest.mark.parametrize("status", [403, 422, 503, None])
def test_publish_keeps_findings_in_sticky_when_inline_write_fails(status):
    context = make_context(diff=DIFF, files=[file_entry(PATH)])
    review = make_review(findings=[finding("Rejected finding.", 5), finding("No line.", None)])
    plan = pr_plan.plan_publish(context, make_assessment(), review, auto_merge=True)
    fake = FakeGitHub([])
    fake.fail_paths.add("/repos/fabiandistler/agents/pulls/42/reviews")
    fake.fail_status = status

    results = pr_apply.apply_plan(plan, fake)

    assert any(item["kind"] == "post_inline_review" and not item["ok"] for item in results)
    statuses = [call for call in fake.calls if call["path"].endswith("/statuses/abc1234")]
    assert [call["payload"]["state"] for call in statuses] == ["success"]
    assert sum(call["path"] == "/graphql" for call in fake.calls) == 1
    assert sum(call["path"].endswith("/reviews") for call in fake.calls) == 1
    assert len(fake.comments) == 1
    assert "Rejected finding." in fake.comments[0]["body"]
    assert "No line." in fake.comments[0]["body"]
    assert "The inline review could not be published" in fake.comments[0]["body"]


def test_publish_withholds_the_status_when_inline_review_and_its_fallback_fail():
    context = make_context(diff=DIFF, files=[file_entry(PATH)])
    plan = pr_plan.plan_publish(
        context, make_assessment(), make_review(findings=[finding("F.", 5)])
    )
    fake = FakeGitHub([])
    fake.fail_paths |= {f"/repos/{REPO}/pulls/42/reviews", f"/repos/{REPO}/issues/42/comments"}

    results = pr_apply.apply_plan(plan, fake)

    assert {item["kind"] for item in results if not item["ok"]} >= {
        "post_inline_review",
        "set_status",
    }
    assert not any(call["path"].endswith("/statuses/abc1234") for call in fake.calls)


def test_a_refused_enable_keeps_the_fallback_sticky_after_a_failed_inline_review(monkeypatch):
    monkeypatch.setenv("PR_AUTO_MERGE", "true")
    fake = publish_github("abc1234", changed_paths=(PATH,))
    fake.pull_files[NUMBER][0]["patch"] = "--- a/x\n+++ b/docs/new guide.md\n@@ -3,0 +4 @@\n+new"
    fake.failures[f"POST /repos/{REPO}/pulls/{NUMBER}/reviews"] = FetchError("x", status=422)
    refusal = {"message": "Pull request Pull request is in clean status"}
    fake.graphql_body = json.dumps({"errors": [refusal]}).encode()
    review = make_review(findings=[finding("F.", 4)])

    payload = pr_publish.publish_live(
        REPO, NUMBER, make_assessment(), review, write=True, client=fake
    )

    assert payload["follow_up"]["plan"]["decision"]["auto_merge"] == "refused"
    [sticky] = fake.comments[NUMBER]
    assert "The inline review could not be published" in sticky["body"]
    assert "F." in sticky["body"].split("<details><summary>Inline findings")[0]


def test_manual_dry_run_prints_inline_comments_without_writes(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path, "assessment.json", make_assessment())
    write_json(tmp_path, "review.json", make_review(findings=[finding("Inline.", 4)]))
    fake = publish_github("abc1234", changed_paths=(PATH,))
    fake.pull_files[NUMBER][0]["patch"] = (
        "--- a/docs/new guide.md\n+++ b/docs/new guide.md\n@@ -3,0 +4 @@\n+new"
    )
    env = {
        "GITHUB_REPOSITORY": REPO,
        "PR": str(NUMBER),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
        "RUN_URL": f"https://github.com/{REPO}/actions/runs/1",
        "WRITE": "false",
    }

    code = pr_publish_step.main([], env=env, publish=lambda args: pr_publish.main(args, fake))

    assert code == 0
    plan = json.loads(capsys.readouterr().out)
    inline = next(action for action in plan["actions"] if action["kind"] == "post_inline_review")
    assert inline["comments"] == [
        {"path": PATH, "line": 4, "body": "**warning**: Inline.\n\nFix: Use the actual command."}
    ]
    assert fake.writes() == []
