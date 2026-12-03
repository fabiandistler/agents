"""A PR over the size limit fails unless its body says why; generated files do not count."""

import json

import check_pr_size as size
import pytest
from pr_github_client import FetchError, Response

REPO = "owner/repo"


def changed(path, additions=0, deletions=0):
    return {"filename": path, "additions": additions, "deletions": deletions}


def test_changed_lines_are_additions_plus_deletions_over_all_files():
    files = [changed("a.py", 10, 5), changed("docs/b.md", 0, 7)]
    counted = size.count_changed_lines(files, "", total_files=2)
    assert (counted.lines, counted.generated_lines, counted.complete) == (22, 0, True)


@pytest.mark.parametrize(
    "path",
    [
        "uv.lock",
        "sub/dir/renv.lock",
        "maintenance/assets.lock",
        "package-lock.json",
        "web/npm-shrinkwrap.json",
        "pnpm-lock.yaml",
        "go.sum",
    ],
)
def test_lock_files_are_generated_at_any_depth(path):
    counted = size.count_changed_lines([changed(path, 400, 300), changed("a.py", 3)], "", 2)
    assert (counted.lines, counted.generated_lines) == (3, 700)


@pytest.mark.parametrize("path", ["unlock.py", "docs/lock.md", "locks/a.py", "package-lock.jsonl"])
def test_similar_names_are_not_lock_files(path):
    assert size.count_changed_lines([changed(path, 5)], "", 1).lines == 5


GITATTRIBUTES = """\
# comment
vendor/** linguist-vendored
skills.json linguist-generated
.claude/rules/agents-*.md linguist-generated=true
/root.json linguist-generated
docs/*.json linguist-generated
**/gen/*.py linguist-generated
*.snap -diff linguist-generated
hand.snap -linguist-generated
plain.txt text eol=lf
other.txt linguist-generated=false
"""


@pytest.mark.parametrize(
    "path",
    [
        "vendor/x/lock.json",
        "vendor/deep/er/file.py",
        "skills.json",
        "pkg/skills.json",
        ".claude/rules/agents-50-dev.md",
        "root.json",
        "docs/a.json",
        "gen/a.py",
        "x/y/gen/a.py",
        "a/b/c.snap",
    ],
)
def test_paths_marked_generated_or_vendored_in_gitattributes_are_excluded(path):
    counted = size.count_changed_lines([changed(path, 9)], GITATTRIBUTES, 1)
    assert (counted.lines, counted.generated_lines) == (0, 9)


@pytest.mark.parametrize(
    "path",
    [
        ".claude/rules/other.md",
        "sub/root.json",
        "docs/a/b.json",
        "vendored/x.py",
        "hand.snap",
        "plain.txt",
        "other.txt",
        "gen.py",
    ],
)
def test_other_paths_are_counted(path):
    counted = size.count_changed_lines([changed(path, 9)], GITATTRIBUTES, 1)
    assert (counted.lines, counted.generated_lines) == (9, 0)


def test_the_last_matching_line_decides_per_attribute():
    attributes = (
        "*.json linguist-generated\nkeep.json -linguist-generated\n*.py linguist-vendored\n"
    )
    counted = size.count_changed_lines(
        [changed("a.json", 1), changed("keep.json", 2), changed("a.py", 4)], attributes, 3
    )
    assert (counted.lines, counted.generated_lines) == (2, 5)


def test_a_file_list_shorter_than_the_pr_is_incomplete():
    counted = size.count_changed_lines([changed("a.py", 1)], "", total_files=3001)
    assert counted.complete is False


def test_exactly_the_limit_passes_and_one_more_fails():
    at_limit = size.Size(lines=500, generated_lines=0, complete=True)
    assert size.size_errors(at_limit, "No issue.") == []
    (error,) = size.size_errors(size.Size(501, 0, True), "No issue.")
    assert "501" in error and "500" in error


def test_the_failure_says_how_to_pass():
    (error,) = size.size_errors(size.Size(900, 40, True), "")
    assert "Size: <reason>" in error and "split" in error.lower()
    assert "40" in error


@pytest.mark.parametrize(
    "body",
    [
        "Size: one generated rename that tools wrote",
        "Intro\n\nSIZE:   cannot be split, one parser rewrite\n\n## Summary",
        "  size: indented reason",
    ],
)
def test_a_size_line_with_a_reason_lets_a_big_pr_pass(body):
    assert size.size_errors(size.Size(900, 0, True), body) == []


@pytest.mark.parametrize(
    "body",
    [
        "Size:",
        "Size:    ",
        "The Size: is big",
        "<!-- Size: hidden -->",
        "```md\nSize: in a code block\n```",
        "`Size: inline`",
        "    Size: indented code",
        "Resize: nothing",
    ],
)
def test_other_text_does_not_count_as_the_size_line(body):
    assert size.size_errors(size.Size(900, 0, True), body)


def test_an_incomplete_file_list_fails_until_the_size_line_is_given():
    incomplete = size.Size(lines=10, generated_lines=0, complete=False)
    (error,) = size.size_errors(incomplete, "")
    assert "3000" in error and "Size: <reason>" in error
    assert size.size_errors(incomplete, "Size: a vendored import") == []


class FakeClient:
    def __init__(self, *, body="", head="abc", files=(), changed_files=None, attributes=""):
        self.pull = {
            "body": body,
            "head": {"sha": head},
            "base": {"sha": "base-sha"},
            "changed_files": len(files) if changed_files is None else changed_files,
        }
        self.files = list(files)
        self.attributes = attributes
        self.calls = []
        self.attributes_error = None
        self.failure = None

    def get(self, path, params=None, accept=None):
        if self.failure:
            raise self.failure
        self.calls.append((path, params, accept))
        if path == f"/repos/{REPO}/pulls/7":
            return Response(200, json.dumps(self.pull).encode())
        if path == f"/repos/{REPO}/pulls/7/files":
            page = (params or {}).get("page", 1)
            per_page = (params or {})["per_page"]
            chunk = self.files[(page - 1) * per_page : page * per_page]
            return Response(200, json.dumps(chunk).encode())
        if path == f"/repos/{REPO}/contents/.gitattributes":
            if self.attributes_error:
                raise self.attributes_error
            if self.attributes is None:
                raise FetchError("not found", status=404)
            return Response(200, self.attributes.encode())
        raise AssertionError(path)


def test_the_pull_request_is_read_with_all_file_pages():
    client = FakeClient(
        body="Closes #1",
        files=[changed(f"f{n}.py", 1) for n in range(250)] + [changed("uv.lock", 99)],
    )
    pull = size.read_pull_request(client, REPO, 7)
    assert pull.body == "Closes #1" and pull.head_sha == "abc"
    assert (pull.size.lines, pull.size.generated_lines) == (250, 99)
    (attributes_call,) = [c for c in client.calls if c[0].endswith("/.gitattributes")]
    assert attributes_call[1] == {"ref": "base-sha"}
    assert attributes_call[2] == "application/vnd.github.raw+json"


def test_a_repository_without_gitattributes_still_counts():
    client = FakeClient(files=[changed("a.py", 4)], attributes=None)
    assert size.read_pull_request(client, REPO, 7).size.lines == 4


def test_a_non_404_error_reading_gitattributes_is_not_swallowed():
    client = FakeClient(files=[changed("a.py", 4)])
    client.attributes_error = FetchError("server error", status=500)
    with pytest.raises(FetchError):
        size.read_pull_request(client, REPO, 7)


def test_a_pull_request_without_a_body_has_an_empty_one():
    client = FakeClient()
    client.pull["body"] = None
    assert size.read_pull_request(client, REPO, 7).body == ""


@pytest.mark.parametrize("pull", [{}, {"body": "", "head": "abc", "changed_files": 1}])
def test_an_invalid_pull_request_payload_is_an_error(pull):
    client = FakeClient()
    client.pull = pull
    with pytest.raises(FetchError):
        size.read_pull_request(client, REPO, 7)


def run_main(monkeypatch, client, *extra):
    monkeypatch.setattr(size, "GitHubClient", lambda token: client)
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    return size.main(["--repo", REPO, "--pr", "7", *extra])


def test_cli_passes_a_small_pr(monkeypatch, capsys):
    assert run_main(monkeypatch, FakeClient(files=[changed("a.py", 500)])) == 0
    assert json.loads(capsys.readouterr().out) == {
        "status": "pass",
        "changed_lines": 500,
        "generated_lines": 0,
        "limit": 500,
    }


def test_cli_fails_a_big_pr_and_the_size_line_passes_it(monkeypatch, capsys, assert_exit_cause):
    files = [changed("a.py", 400, 101), changed("uv.lock", 3000)]
    _, stderr = assert_exit_cause(run_main(monkeypatch, FakeClient(files=files)), 1)
    assert "501" in stderr and "Size: <reason>" in stderr
    capsys.readouterr()
    body = "Size: a rename the tool wrote"
    assert run_main(monkeypatch, FakeClient(body=body, files=files)) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "pass"


def test_the_size_reason_never_reaches_the_output(monkeypatch, capsys):
    run_main(monkeypatch, FakeClient(body="Size: secret-reason", files=[changed("a", 900)]))
    captured = capsys.readouterr()
    assert "secret-reason" not in captured.out + captured.err


def test_cli_rejects_a_changed_head(monkeypatch, assert_exit_cause):
    client = FakeClient(head="new")
    _, stderr = assert_exit_cause(run_main(monkeypatch, client, "--expected-head", "old"), 3)
    assert "head changed" in stderr


def test_cli_reports_an_api_failure(monkeypatch, assert_exit_cause):
    client = FakeClient()
    client.failure = FetchError("boom", status=500)
    assert_exit_cause(run_main(monkeypatch, client), 3)


def test_cli_needs_a_token(monkeypatch, assert_exit_cause):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert_exit_cause(size.main(["--repo", REPO, "--pr", "7"]), 3)


def test_help_is_bounded_and_usage_errors_exit_2(capsys):
    with pytest.raises(SystemExit) as helped:
        size.main(["--help"])
    assert helped.value.code == 0
    assert len(capsys.readouterr().out.splitlines()) <= 25
    with pytest.raises(SystemExit) as invalid:
        size.main(["--repo", "invalid", "--pr", "0"])
    assert invalid.value.code == 2
    assert capsys.readouterr().err.strip()
