"""Tests for the PR context shape (scripts/pr_context.py).

The seam is the module interface: ``build_context``, ``check_context`` and the
vocabulary. The fetcher contract tests serve ``fetch_context`` from the fetch
fake; no test performs a network call.
"""

from __future__ import annotations

import copy
import inspect

import pr_context
import pr_github
import pr_github_fake
import pr_plan
import pr_review
import pr_risk
import pytest
from pr_github_fake import (
    FakeClient,
    FakePullRequest,
    IssueThread,
    api_comment,
    api_file,
    api_issue,
    contents_response,
    pull_request,
    text_response,
    tree_entry,
)
from pr_publish_testkit import make_assessment, make_review
from pr_review_testkit import FAKE_TOKEN, recording_transport

LINKED_BODY = "Closes #7"


def _client() -> FakeClient:
    """A fake pull request that exercises every context field."""
    return FakeClient(
        FakePullRequest(
            payload=pull_request(body=LINKED_BODY, auto_merge={"merge_method": "merge"}),
            file_pages=(
                [api_file("docs/guide.md"), api_file("a.py", status="renamed", previous="b.py")],
            ),
            comment_pages=([api_comment("hello")],),
            review_pages=([{"user": {"login": "r"}, "state": "CHANGES_REQUESTED"}],),
            diff="diff --git a/docs/guide.md b/docs/guide.md\n",
        ),
        base=pr_github_fake.FakeBaseCommit(
            tree={"sha": "base-sha", "tree": [tree_entry("docs/guide.md")], "truncated": False},
            contents={
                "docs/guide.md": contents_response("old\n"),
                pr_context.PROTECTED_SKILLS_PATH: text_response("tldr\n"),
                pr_context.SELF_MERGE_PATHS_PATH: text_response("docs/*\n"),
            },
        ),
        issues={7: IssueThread(issue=api_issue(7))},
        collaborators={"someone": "write"},
    )


def _fetched(linked_issues: bool = False) -> dict:
    return pr_github.fetch_context(
        pr_github_fake.REPO, pr_github_fake.NUMBER, client=_client(), linked_issues=linked_issues
    )


def _valid(**overrides: object) -> dict:
    """A hand-written context in the shape, with one linked issue."""
    context = {
        "schema_version": 1,
        "repo": "fabiandistler/agents",
        "number": 42,
        "title": "Fix docs",
        "body": "Body",
        "author": "someone",
        "state": "open",
        "head_sha": "abc123",
        "head_ref": "fix/x",
        "base_ref": "main",
        "default_branch": "main",
        "draft": False,
        "fork": False,
        "node_id": "PR_kwDOtest42",
        "mergeable": None,
        "auto_merge_active": False,
        "labels": ["do-not-merge"],
        "files": [
            {
                "path": "docs/guide.md",
                "status": "modified",
                "additions": 1,
                "deletions": 0,
                "binary": False,
                "renamed_from": None,
            }
        ],
        "diff": "",
        "diff_status": "complete",
        "base_files": {"docs/guide.md": "old\n"},
        "base_paths": ["docs/guide.md"],
        "base_paths_truncated": False,
        "comments": [{"id": 1, "body": "hi", "author": "a", "author_association": "OWNER"}],
        "reviews": {"changes_requested": False, "inline_review_on_head": False},
        "protected_skills_file": "tldr\n",
        "self_merge_paths_file": "docs/*\n",
        "human_released": False,
        "linked_issues": [{"number": 7, "status": "ok", "title": "t", "body": "b", "brief": ""}],
    }
    context.update(overrides)
    return context


# --- The shape matches the fetcher ------------------------------------------


@pytest.mark.parametrize("linked_issues", [False, True])
def test_shape_lists_exactly_the_fields_the_fetcher_emits(linked_issues):
    context = _fetched(linked_issues)

    listed = set(pr_context.FIELDS) - {"previous_review"}
    if not linked_issues:
        listed -= {"linked_issues"}
    assert set(context) == listed


def test_builder_takes_every_field_but_the_schema_version_by_keyword():
    parameters = inspect.signature(pr_context.build_context).parameters

    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in parameters.values())
    assert set(parameters) == set(pr_context.FIELDS) - {"schema_version"}
    required = {name for name, p in parameters.items() if p.default is inspect.Parameter.empty}
    assert required == set(parameters) - pr_context.OPTIONAL_FIELDS


@pytest.mark.parametrize("linked_issues", [False, True])
def test_fetcher_output_passes_the_check(linked_issues):
    assert pr_context.check_context(_fetched(linked_issues)) == []


def test_fetcher_output_is_accepted_by_the_existing_validators():
    context = _fetched(linked_issues=True)
    snapshot = copy.deepcopy(context)

    plan = pr_plan.plan_publish(
        context, make_assessment(head_sha="abc123"), make_review(head_sha="abc123")
    )
    artifact = pr_review.review(context, transport=recording_transport([]), token=FAKE_TOKEN)
    risk = pr_risk.classify_pull_request(context)

    assert plan["abort_reason"] is None
    assert artifact["status"] == "ok"
    assert not any("unreadable" in reason for reason in risk["reasons"])
    assert context == snapshot


# --- The builder ------------------------------------------------------------


def _build_arguments() -> dict:
    context = _valid()
    del context["schema_version"]
    del context["linked_issues"]
    del context["self_merge_paths_file"]
    return context


def test_builder_output_passes_the_check_with_and_without_linked_issues():
    without = pr_context.build_context(**_build_arguments())
    with_issues = pr_context.build_context(**_build_arguments(), linked_issues=[])

    assert without["schema_version"] == 1
    assert "linked_issues" not in without
    assert with_issues["linked_issues"] == []
    assert pr_context.check_context(without) == []
    assert pr_context.check_context(with_issues) == []


@pytest.mark.parametrize("field", sorted(_build_arguments()))
def test_building_without_a_field_fails(field):
    arguments = _build_arguments()
    del arguments[field]

    with pytest.raises(TypeError):
        pr_context.build_context(**arguments)


# --- The check --------------------------------------------------------------


def _paths(findings: list[pr_context.Finding]) -> set[str]:
    return {str(finding).split(":")[0] for finding in findings}


def test_valid_context_has_no_findings():
    assert pr_context.check_context(_valid()) == []


def test_extra_fields_are_not_findings():
    assert pr_context.check_context(_valid(future_field=1)) == []


@pytest.mark.parametrize(
    "field", [f for f in pr_context.FIELDS if f not in pr_context.OPTIONAL_FIELDS]
)
def test_each_missing_field_is_one_finding_naming_it(field):
    context = _valid()
    del context[field]

    findings = pr_context.check_context(context)

    assert [finding.path for finding in findings] == [(field,)]


@pytest.mark.parametrize("field", ["linked_issues", "self_merge_paths_file"])
def test_a_missing_optional_field_is_not_a_finding(field):
    # A run of an older pin wrote no self-merge list; its readers go on.
    context = _valid()
    del context[field]

    assert pr_context.check_context(context) == []


MISTYPED = {
    "schema_version": 2,
    "repo": "not-a-repo",
    "number": True,
    "title": 1,
    "body": None,
    "author": 1,
    "state": "merged",
    "head_sha": "",
    "head_ref": 1,
    "base_ref": 1,
    "default_branch": 1,
    "draft": "no",
    "fork": 0,
    "node_id": "",
    "mergeable": "yes",
    "auto_merge_active": None,
    "labels": "do-not-merge",
    "files": {},
    "diff": b"",
    "diff_status": "partial",
    "base_files": [],
    "base_paths": "docs",
    "base_paths_truncated": "no",
    "comments": None,
    "reviews": [],
    "protected_skills_file": 1,
    "self_merge_paths_file": 1,
    "linked_issues": {},
}


@pytest.mark.parametrize("field", sorted(MISTYPED))
def test_each_mistyped_field_is_one_finding_naming_it(field):
    findings = pr_context.check_context(_valid(**{field: MISTYPED[field]}))

    assert [finding.path for finding in findings] == [(field,)]


@pytest.mark.parametrize("value", [["open"], {"open": 1}], ids=["list", "dict"])
@pytest.mark.parametrize(
    "path",
    [
        ("state",),
        ("diff_status",),
        ("files", 0, "status"),
        ("linked_issues", 0, "status"),
    ],
)
def test_unhashable_value_in_a_vocabulary_field_is_a_finding_not_an_error(path, value):
    context = _valid()
    target = context
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = value

    findings = pr_context.check_context(context)

    assert [finding.path for finding in findings] == [path]


def test_mergeable_accepts_a_boolean_or_null():
    for value in (True, False, None):
        assert pr_context.check_context(_valid(mergeable=value)) == []


def test_non_object_context_is_one_finding():
    findings = pr_context.check_context([])

    assert [finding.path for finding in findings] == [()]


@pytest.mark.parametrize(
    ("field", "entry", "expected_path"),
    [
        ("files", "x", ("files", 1)),
        ("files", {"status": "added"}, ("files", 1, "path")),
        ("base_paths", 3, ("base_paths", 1)),
        ("labels", 3, ("labels", 1)),
        (
            "comments",
            {"id": "1", "body": "", "author": "", "author_association": ""},
            ("comments", 1, "id"),
        ),
        (
            "comments",
            {"id": 1, "body": "", "author": 1, "author_association": ""},
            ("comments", 1, "author"),
        ),
        (
            "comments",
            {"id": 1, "body": "", "author": "", "author_association": None},
            ("comments", 1, "author_association"),
        ),
        (
            "linked_issues",
            {"number": 0, "status": "ok", "title": "", "body": "", "brief": ""},
            ("linked_issues", 1, "number"),
        ),
        (
            "linked_issues",
            {"number": 8, "status": "closed", "title": "", "body": "", "brief": ""},
            ("linked_issues", 1, "status"),
        ),
        (
            "linked_issues",
            {"number": 8, "status": "ok", "title": "", "body": "", "brief": None},
            ("linked_issues", 1, "brief"),
        ),
    ],
)
def test_entry_findings_carry_the_entry_index(field, entry, expected_path):
    context = _valid()
    context[field] = [context[field][0], entry]

    findings = pr_context.check_context(context)

    assert expected_path in [finding.path for finding in findings]


@pytest.mark.parametrize("field", ["additions", "deletions"])
@pytest.mark.parametrize("value", [-1, True, "1", None])
def test_file_line_counts_must_be_non_negative_integers(field, value):
    context = _valid()
    context["files"][0][field] = value

    assert [f.path for f in pr_context.check_context(context)] == [("files", 0, field)]


@pytest.mark.parametrize("status", sorted(pr_context.FILE_STATUSES))
def test_every_accepted_file_status_passes(status):
    context = _valid()
    context["files"][0]["status"] = status

    assert pr_context.check_context(context) == []


def test_file_binary_and_renamed_from_are_checked():
    context = _valid()
    context["files"][0]["binary"] = "no"
    context["files"][0]["renamed_from"] = ""

    findings = pr_context.check_context(context)

    assert {f.path for f in findings} == {("files", 0, "binary"), ("files", 0, "renamed_from")}


def test_reviews_changes_requested_must_be_boolean():
    findings = pr_context.check_context(
        _valid(reviews={"changes_requested": "yes", "inline_review_on_head": False})
    )

    assert [f.path for f in findings] == [("reviews", "changes_requested")]


def test_all_problems_are_reported_in_one_call():
    context = _valid(state="merged", labels=[1, "ok", 2], title=3)
    context["files"][0]["additions"] = -1
    del context["comments"]

    paths = {finding.path for finding in pr_context.check_context(context)}

    assert paths == {
        ("state",),
        ("labels", 0),
        ("labels", 2),
        ("title",),
        ("files", 0, "additions"),
        ("comments",),
    }


def test_describe_findings_joins_every_finding_after_one_prefix():
    findings = pr_context.check_context(_valid(title=1, state="merged"))

    assert pr_context.describe_findings(findings) == (
        "context does not match the PR context shape: "
        "title: expected a string; state: expected one of open, closed"
    )


def test_findings_name_the_expected_type_and_never_a_value():
    record_value = "salary-4711-Jane-Doe"
    context = _valid(
        title=[record_value],
        state=record_value,
        labels=[[record_value]],
        base_files={record_value: 1},
        diff_status=record_value,
    )
    context["files"][0]["status"] = record_value
    context["comments"][0]["id"] = record_value
    context["linked_issues"][0]["status"] = record_value

    findings = pr_context.check_context(context)

    assert len(findings) >= 7
    for finding in findings:
        assert record_value not in str(finding)
        assert record_value not in repr(finding)
    texts = {str(finding) for finding in findings}
    assert "state: expected one of open, closed" in texts
    assert "title: expected a string" in texts
    assert "labels[0]: expected a string" in texts
    assert (
        "files[0].status: expected one of " + ", ".join(sorted(pr_context.FILE_STATUSES)) in texts
    )
    assert "base_files: expected an object mapping strings to strings" in texts


# --- Vocabulary -------------------------------------------------------------


def test_file_statuses_are_as_wide_as_github_reports_them():
    assert pr_context.FILE_STATUSES == {
        "added",
        "removed",
        "modified",
        "renamed",
        "copied",
        "changed",
        "unchanged",
    }
    assert pr_context.STATUS_ALIASES == {
        "copied": "added",
        "changed": "modified",
        "unchanged": "modified",
    }


def test_status_and_cap_values():
    assert pr_context.DIFF_STATUSES == ("complete", "truncated", "unavailable")
    assert pr_context.LINKED_ISSUE_STATUSES == ("ok", "unavailable", "outside_author")
    assert pr_context.DIFF_LIMIT == 400 * 1024
    assert pr_context.BASE_FILE_LIMIT == 20
    assert pr_context.BASE_BYTES_LIMIT == 100_000
    assert pr_context.BASE_PATH_LIMIT == 5000


@pytest.mark.parametrize(
    ("value", "accepted"),
    [(0, True), (7, True), (-1, False), (True, False), (1.0, False), ("1", False), (None, False)],
)
def test_line_count_predicate(value, accepted):
    assert pr_context.is_line_count(value) is accepted


@pytest.mark.parametrize(
    ("status", "binary", "wanted"),
    [
        ("modified", False, True),
        ("renamed", False, True),
        ("modified", True, False),
        ("added", False, False),
        ("removed", False, False),
    ],
)
def test_only_text_files_that_existed_at_the_base_get_base_contents(status, binary, wanted):
    assert pr_context.wants_base_content({"status": status, "binary": binary}) is wanted
