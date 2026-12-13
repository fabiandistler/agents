"""Closing intent must match native links without mistaking examples for intent."""

import json
from types import SimpleNamespace

import check_pr_issue_links as links
import pytest

REPO = "owner/repo"


def test_comma_joined_reference_names_unlinked_issue_and_suggests_full_syntax():
    errors = links.issue_link_errors("Closes #1, #2", REPO, {"owner/repo#1"}, default_base=True)
    assert any("#2" in error and "Unlinked" in error for error in errors)
    assert any("Closes #1, closes #2" in error for error in errors)


@pytest.mark.parametrize(
    "keyword",
    ["close", "closes", "closed", "fix", "fixes", "fixed", "resolve", "resolves", "resolved"],
)
def test_supported_keywords_case_and_colon(keyword):
    assert (
        links.issue_link_errors(
            f"This {keyword.upper()}: #1, closes Other/Repo#2.",
            REPO,
            {"owner/repo#1", "other/repo#2"},
            default_base=True,
        )
        == []
    )


def test_url_reference_and_repeated_closing_keywords():
    assert (
        links.issue_link_errors(
            "Closes https://github.com/owner/repo/issues/1 and fixes #2",
            REPO,
            {"owner/repo#1", "owner/repo#2"},
            default_base=True,
        )
        == []
    )


def test_list_continuations_with_and_need_own_keywords_even_if_manually_linked():
    errors = links.issue_link_errors(
        "Closes #1, #2 and #3",
        REPO,
        {"owner/repo#1", "owner/repo#2", "owner/repo#3"},
        default_base=True,
    )
    assert len(errors) == 2
    assert "#2" in errors[0] and "#3" in errors[1]


def test_no_issue_requires_explicit_statement_and_cannot_hide_existing_links():
    assert (
        links.issue_link_errors("No issue: documentation only.", REPO, set(), default_base=True)
        == []
    )
    assert links.issue_link_errors(
        "No issue: docs only.", REPO, {"owner/repo#1"}, default_base=True
    )
    assert links.issue_link_errors("Some changes.", REPO, set(), default_base=True)


def test_no_issue_body_with_quoted_closing_keyword_fails_naming_the_issue():
    """Reproduces PR #795, which closed #783 although it said 'No issue'."""
    body = "No issue: wiki only. Refs #786.\n\n- Rework #782, Fix #783, Retro #784"
    errors = links.issue_link_errors(body, REPO, {"owner/repo#783"}, default_base=True)
    assert len(errors) == 1
    assert "#783" in errors[0] and "Refs #n" in errors[0] and "(#n)" in errors[0]
    assert "#782" not in errors[0] and "#786" not in errors[0]


def test_no_issue_with_any_closing_fails_on_nondefault_base_too():
    errors = links.issue_link_errors(
        "No issue: docs only.\n\nCloses #1, closes #2", REPO, set(), default_base=False
    )
    expected = (
        "A 'no issue' body must not declare a closing; GitHub would close #1, #2. "
        "Write 'Refs #n' or '(#n)' instead"
    )
    assert errors == [expected]


def test_no_issue_in_prose_next_to_closing_keyword_passes():
    """Reproduces repo-maintenance#366: a sentence with 'no issue' is no statement."""
    body = "Closes #362\n\n## Findings\n\n- The gap is real, and no issue is filed.\n"
    assert links.issue_link_errors(body, REPO, {"owner/repo#362"}, default_base=True) == []


def test_no_issue_line_next_to_closing_keyword_still_fails():
    body = "No issue: tooling only.\n\nCloses #1"
    errors = links.issue_link_errors(body, REPO, {"owner/repo#1"}, default_base=True)
    expected = (
        "A 'no issue' body must not declare a closing; GitHub would close #1. "
        "Write 'Refs #n' or '(#n)' instead"
    )
    assert errors == [expected]


@pytest.mark.parametrize(
    "body", ["No issue: docs only.", "  no-issue : chore", "Intro.\nNO ISSUE: x"]
)
def test_no_issue_line_alone_passes(body):
    assert links.issue_link_errors(body, REPO, set(), default_base=True) == []


@pytest.mark.parametrize(
    "body", ["Some changes.", "There is no issue for this.", "No issue.", "No issues found: none"]
)
def test_body_without_closing_part_of_or_no_issue_line_fails(body):
    assert links.issue_link_errors(body, REPO, set(), default_base=True) == [
        "Add a closing issue declaration, 'Part of #n' or a line 'No issue: <reason>'"
    ]


def test_no_issue_with_refs_and_parenthesised_reference_passes():
    body = "No issue: wiki only. Refs #786.\n\n- Rework (#782), Fix task (#783), Retro (#784)"
    assert links.issue_link_errors(body, REPO, set(), default_base=True) == []


def test_code_and_html_comment_examples_do_not_create_closing_intent():
    body = (
        "<!-- Closes #10 -->\n```md\nCloses #11\n````\n`closes #12`\n"
        "    closes #13\nNo issue: docs."
    )
    assert links.issue_link_errors(body, REPO, set(), default_base=True) == []


def test_nondefault_base_skips_native_comparison_but_keeps_syntax_check():
    assert links.issue_link_errors("Closes #1", REPO, set(), default_base=False) == []
    assert links.issue_link_errors("Closes #1, #2", REPO, set(), default_base=False)


def test_part_of_a_resolved_issue_counts_as_a_link_without_closing_it():
    assert (
        links.issue_link_errors(
            "Part of #236.\n\nFirst slice.",
            REPO,
            set(),
            default_base=True,
            resolved={"owner/repo#236"},
        )
        == []
    )


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("PART OF: #5", "owner/repo#5"),
        ("part of https://github.com/Other/Repo/issues/5", "other/repo#5"),
        ("Part of Other/Repo#5", "other/repo#5"),
    ],
)
def test_part_of_accepts_the_reference_forms_of_closing_keywords(body, expected):
    references = links.part_of_references(body, REPO)
    assert references == {expected}
    assert links.issue_link_errors(body, REPO, set(), default_base=True, resolved=references) == []


def test_part_of_an_unresolved_reference_fails_and_names_it():
    errors = links.issue_link_errors("Part of #404", REPO, set(), default_base=True, resolved=set())
    assert errors == ["Part of #404 does not resolve to an issue"]


def test_part_of_does_not_make_a_native_closing_link_acceptable():
    errors = links.issue_link_errors(
        "Part of #1", REPO, {"owner/repo#1"}, default_base=True, resolved={"owner/repo#1"}
    )
    assert errors == ["Closing links absent from the body: #1"]


def test_part_of_comes_from_prose_only():
    body = (
        "<!-- Part of #1 -->\n```md\nPart of #2\n```\n`part of #3`\n    part of #4\nNo issue: docs."
    )
    assert links.part_of_references(body, REPO) == set()


def test_part_of_text_without_a_reference_is_not_a_link():
    assert links.part_of_references("This is part of the build.", REPO) == set()
    assert links.issue_link_errors("This is part of the build.", REPO, set(), default_base=True)


def test_the_missing_link_message_names_part_of():
    (error,) = links.issue_link_errors("Some changes.", REPO, set(), default_base=True)
    assert "Part of #n" in error


def issue_page(number=None, *, repository=True):
    issue = None if number is None else {"number": number}
    return {"data": {"repository": {"issue": issue} if repository else None}}


def test_resolve_issues_keeps_only_references_that_are_issues(monkeypatch):
    queries = []
    answers = {1: issue_page(1), 2: issue_page(None)}
    monkeypatch.setattr(
        links,
        "_issue_query",
        lambda variables: (queries.append(variables), answers[variables["number"]])[1],
    )
    assert links.resolve_issues({"owner/repo#1", "owner/repo#2"}) == {"owner/repo#1"}
    assert {(q["owner"], q["name"], q["number"]) for q in queries} == {
        ("owner", "repo", 1),
        ("owner", "repo", 2),
    }


def test_resolve_issues_treats_a_missing_repository_as_unresolved(monkeypatch):
    monkeypatch.setattr(links, "_issue_query", lambda _: issue_page(repository=False))
    assert links.resolve_issues({"gone/repo#1"}) == set()


@pytest.mark.parametrize(
    "payload", [{"data": None}, {"data": {"repository": {}}}, issue_page(True)]
)
def test_resolve_issues_fails_closed_on_an_invalid_shape(monkeypatch, payload):
    monkeypatch.setattr(links, "_issue_query", lambda _: payload)
    with pytest.raises(links.GitHubError):
        links.resolve_issues({"owner/repo#1"})


def test_not_found_is_the_only_api_error_that_means_unresolved(monkeypatch):
    monkeypatch.setattr(links.shutil, "which", lambda _: "/usr/bin/gh")
    not_found = '{"data":{"repository":{"issue":null}},"errors":[{"type":"NOT_FOUND"}]}'
    denied = '{"data":null,"errors":[{"type":"FORBIDDEN"}]}'
    run = lambda stdout: lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout=stdout)
    monkeypatch.setattr(links.subprocess, "run", run(not_found))
    assert links._issue_query({})["data"]["repository"]["issue"] is None
    monkeypatch.setattr(links.subprocess, "run", run(denied))
    with pytest.raises(links.GitHubError):
        links._issue_query({})


def test_cli_resolves_part_of_references_and_passes(monkeypatch, capsys):
    snapshot = {
        "body": "Part of #7. First slice.",
        "baseRefName": "main",
        "defaultBranch": "main",
        "headRefOid": "abc",
    }
    monkeypatch.setattr(links, "read_pull_request", lambda *args: (snapshot, set()))
    monkeypatch.setattr(links, "resolve_issues", lambda references: set(references))
    assert links.main(["--repo", REPO, "--pr", "1"]) == 0
    monkeypatch.setattr(links, "resolve_issues", lambda references: set())
    assert links.main(["--repo", REPO, "--pr", "1"]) == 1
    assert "Part of #7 does not resolve to an issue" in capsys.readouterr().err


def page(numbers=(), *, more=False, cursor=None, body="Closes #1", head="abc"):
    return {
        "data": {
            "repository": {
                "defaultBranchRef": {"name": "main"},
                "pullRequest": {
                    "body": body,
                    "baseRefName": "main",
                    "headRefOid": head,
                    "closingIssuesReferences": {
                        "nodes": [
                            {"number": n, "repository": {"nameWithOwner": REPO}} for n in numbers
                        ],
                        "pageInfo": {"hasNextPage": more, "endCursor": cursor},
                    },
                },
            }
        }
    }


def test_fetch_paginates_without_losing_links(monkeypatch):
    queries = []
    responses = iter([page([1], more=True, cursor="next"), page([2])])
    monkeypatch.setattr(
        links, "_query", lambda variables: (queries.append(variables), next(responses))[1]
    )
    _, linked = links.read_pull_request(REPO, 1)
    assert linked == {"owner/repo#1", "owner/repo#2"}
    assert [query["cursor"] for query in queries] == [None, "next"]


@pytest.mark.parametrize(
    "second", [page([2], head="changed"), page([2], body="No issue: docs only.")]
)
def test_changing_snapshot_is_an_error(monkeypatch, second):
    responses = iter([page([1], more=True, cursor="next"), second])
    monkeypatch.setattr(links, "_query", lambda _: next(responses))
    with pytest.raises(links.GitHubError, match="changed"):
        links.read_pull_request(REPO, 1)


@pytest.mark.parametrize(
    "payload", [{"data": {"repository": None}}, page([True]), page([], more=True)]
)
def test_invalid_api_shape_and_pagination_fail_closed(monkeypatch, payload):
    monkeypatch.setattr(links, "_query", lambda _: payload)
    with pytest.raises(links.GitHubError):
        links.read_pull_request(REPO, 1)


@pytest.mark.parametrize(
    "response",
    [
        SimpleNamespace(returncode=1, stdout=""),
        SimpleNamespace(returncode=0, stdout="not json"),
        SimpleNamespace(returncode=0, stdout='{"errors": [{"message":"denied"}]}'),
    ],
)
def test_api_failures_are_not_treated_as_empty_link_sets(monkeypatch, response):
    monkeypatch.setattr(links.shutil, "which", lambda _: "/usr/bin/gh")
    monkeypatch.setattr(links.subprocess, "run", lambda *args, **kwargs: response)
    with pytest.raises(links.GitHubError):
        links._query({})


def test_cli_reports_policy_failures_and_full_artifact(monkeypatch, tmp_path, capsys):
    snapshot = {
        "body": "Closes #1, #2",
        "baseRefName": "main",
        "defaultBranch": "main",
        "headRefOid": "abc",
    }
    monkeypatch.setattr(links, "read_pull_request", lambda *args: (snapshot, {"owner/repo#1"}))
    output = tmp_path / "links.json"
    assert links.main(["--repo", REPO, "--pr", "1", "--output", str(output)]) == 1
    assert json.loads(output.read_text())["status"] == "fail"
    captured = capsys.readouterr()
    assert json.loads(captured.out)["status"] == "fail"
    assert "#2" in captured.err
    assert links.main(["--repo", REPO, "--pr", "1", "--expected-head", "old"]) == 3


def test_help_is_bounded_and_usage_errors_are_distinct(capsys):
    with pytest.raises(SystemExit) as helped:
        links.main(["--help"])
    assert helped.value.code == 0
    assert len(capsys.readouterr().out.splitlines()) <= 25
    with pytest.raises(SystemExit) as invalid:
        links.main(["--repo", "invalid", "--pr", "0"])
    assert invalid.value.code == 2


def test_invalid_native_repository_is_an_api_error(monkeypatch):
    response = page([1])
    response["data"]["repository"]["pullRequest"]["closingIssuesReferences"]["nodes"][0][
        "repository"
    ]["nameWithOwner"] = "invalid"
    monkeypatch.setattr(links, "_query", lambda _: response)
    with pytest.raises(links.GitHubError):
        links.read_pull_request(REPO, 1)


def test_report_write_failure_has_its_own_exit_code(monkeypatch, tmp_path, capsys):
    snapshot = {
        "body": "No issue: docs only.",
        "baseRefName": "main",
        "defaultBranch": "main",
        "headRefOid": "abc",
    }
    monkeypatch.setattr(links, "read_pull_request", lambda *args: (snapshot, set()))
    assert links.main(["--repo", REPO, "--pr", "1", "--output", str(tmp_path)]) == 4
    assert "Cannot write" in capsys.readouterr().err
