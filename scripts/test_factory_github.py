"""``factory_github`` against its fake, and the fake's parity with ``GitHubClient``."""

from __future__ import annotations

import json
import threading
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import factory_github
import pr_github_client
import pytest
from factory_github_fake import FakeGitHub
from pr_github_client import PER_PAGE, FetchError, GitHubClient

REPO = "owner/repo"
WORKFLOW = "implementer.yml"


def fake_with_runs(count: int) -> FakeGitHub:
    fake = FakeGitHub(repo=REPO, refs={"main": "abc"})
    fake.runs[WORKFLOW] = [
        {"id": run_id, "status": "completed", "conclusion": "success"}
        for run_id in range(1, count + 1)
    ]
    return fake


def test_workflow_runs_reads_every_page_of_the_listing():
    fake = fake_with_runs(PER_PAGE + 3)
    runs = list(factory_github.workflow_runs(fake, REPO, WORKFLOW))
    assert [run["id"] for run in runs] == list(range(1, PER_PAGE + 4))
    assert fake.requests.count(f"GET /repos/{REPO}/actions/workflows/{WORKFLOW}/runs") == 2


def test_workflow_runs_reads_the_next_page_only_when_the_caller_asks():
    fake = fake_with_runs(PER_PAGE + 3)
    first = next(factory_github.workflow_runs(fake, REPO, WORKFLOW))
    assert first["id"] == 1
    assert len(fake.requests) == 1


def test_one_page_of_runs_is_one_request():
    fake = fake_with_runs(PER_PAGE + 3)
    page = next(factory_github.workflow_run_pages(fake, REPO, WORKFLOW))
    assert len(page) == PER_PAGE
    assert len(fake.requests) == 1


def test_workflow_run_count_is_the_listings_total_count():
    fake = fake_with_runs(4)
    fake.runs[WORKFLOW][0]["conclusion"] = "failure"
    assert factory_github.workflow_run_count(fake, REPO, WORKFLOW, {"status": "success"}) == 3


def test_run_jobs_lists_the_jobs_of_a_run():
    fake = FakeGitHub(repo=REPO)
    fake.jobs[7] = [{"id": 70, "name": "gate", "status": "completed"}]
    assert factory_github.run_jobs(fake, REPO, 7) == fake.jobs[7]


def test_run_failure_names_the_failed_job_and_its_annotations():
    fake = FakeGitHub(repo=REPO)
    failed = {"id": 71, "name": "implement", "conclusion": "failure", "steps": []}
    fake.jobs[7] = [{"id": 70, "name": "gate", "conclusion": "success"}, failed]
    fake.annotations[71] = [{"message": "RUN FAILED: claim"}]
    failure = factory_github.run_failure(fake, REPO, 7, 1)
    assert failure is not None
    assert (failure.job, failure.annotations) == ("implement", fake.annotations[71])


def test_run_failure_is_none_for_a_run_without_jobs_in_the_listing():
    class NoJobList(FakeGitHub):
        def get(self, path, params=None, accept=None):
            return pr_github_client.Response(status=200, body=b"{}")

    assert factory_github.run_failure(NoJobList(repo=REPO), REPO, 7, 1) is None


@pytest.mark.parametrize(
    ("artifact", "uploaded"),
    [
        ({"name": "run-summary", "expired": False}, True),
        ({"name": "run-summary", "expired": True}, False),
        ({"name": "other", "expired": False}, False),
    ],
)
def test_uploaded_artifact_needs_an_unexpired_artifact_of_that_name(artifact, uploaded):
    fake = FakeGitHub(repo=REPO)
    fake.artifacts[7] = [artifact]
    assert factory_github.uploaded_artifact(fake, REPO, 7, "run-summary") is uploaded


def test_default_branch_is_read_from_the_repository():
    assert factory_github.default_branch(FakeGitHub(repo=REPO, default_branch="trunk"), REPO) == (
        "trunk"
    )


def test_a_missing_default_branch_is_an_api_error():
    with pytest.raises(FetchError, match="malformed repository"):
        factory_github.default_branch(FakeGitHub(repo=REPO, default_branch=None), REPO)


def test_dispatch_workflow_starts_the_workflow_on_the_ref():
    fake = FakeGitHub(repo=REPO, refs={"main": "abc"})
    factory_github.dispatch_workflow(fake, REPO, "rework.yml", "main", {"pr": "5"})
    assert fake.dispatches == [{"workflow": "rework.yml", "ref": "main", "inputs": {"pr": "5"}}]


def test_dispatch_on_a_missing_ref_raises_the_status():
    fake = FakeGitHub(repo=REPO)
    with pytest.raises(FetchError) as raised:
        factory_github.dispatch_workflow(fake, REPO, "rework.yml", "None", {})
    assert raised.value.status == 422


def test_create_label_creates_a_missing_label_and_tolerates_an_existing_one():
    fake = FakeGitHub(repo=REPO)
    factory_github.create_label(fake, REPO, "retro:done", "ededed", "Retro took this PR")
    factory_github.create_label(fake, REPO, "retro:done", "000000", "changed")
    assert fake.labels == {
        "retro:done": {"name": "retro:done", "color": "ededed", "description": "Retro took this PR"}
    }


def test_the_fake_serves_every_path_factory_github_calls():
    fake = fake_with_runs(2)
    fake.jobs[1] = [{"id": 10, "name": "implement", "conclusion": "failure"}]
    fake.annotations[10] = []
    fake.artifacts[1] = []
    list(factory_github.workflow_runs(fake, REPO, WORKFLOW))
    factory_github.workflow_run_count(fake, REPO, WORKFLOW)
    factory_github.run_jobs(fake, REPO, 1)
    factory_github.run_failure(fake, REPO, 1, 1)
    factory_github.uploaded_artifact(fake, REPO, 1, "run-summary")
    factory_github.default_branch(fake, REPO)
    factory_github.dispatch_workflow(fake, REPO, WORKFLOW, "main", {})
    factory_github.create_label(fake, REPO, "x", "ededed", "x")
    fake.add_issue(3)
    factory_github.send_operation(
        fake,
        pr_github_client.Operation(
            "set_labels", "POST", f"/repos/{REPO}/issues/3/labels", {"labels": ["x"]}
        ),
    )
    factory_github.send_operation(
        fake, pr_github_client.Operation("set_labels", "DELETE", f"/repos/{REPO}/issues/3/labels/x")
    )
    assert fake.issues[3]["labels"] == []


def test_a_posted_comment_gets_an_id_no_held_comment_has():
    fake = FakeGitHub(repo=REPO)
    fake.add_issue(3)
    fake.comments[3] = [{"id": 1, "body": "seeded", "user": {"login": "someone"}}]
    posted = json.loads(fake.post(f"/repos/{REPO}/issues/3/comments", {"body": "new"}).body)
    assert posted["id"] != 1


def test_a_repeated_assignment_holds_each_login_once():
    fake = FakeGitHub(repo=REPO)
    fake.add_issue(3)
    fake.pulls[3] = {"number": 3, "state": "open"}
    for _ in range(2):
        fake.post(f"/repos/{REPO}/pulls/3/requested_reviewers", {"reviewers": ["maintainer"]})
        fake.post(f"/repos/{REPO}/issues/3/assignees", {"assignees": ["maintainer"]})
    assert fake.pulls[3]["requested_reviewers"] == [{"login": "maintainer"}]
    assert fake.issues[3]["assignees"] == [{"login": "maintainer"}]


def test_an_accepted_auto_merge_mutation_arms_and_disarms_the_pull_request():
    fake = FakeGitHub(repo=REPO, login="bot")
    fake.pulls[5] = {"number": 5, "node_id": "PR_5", "auto_merge": None}
    enable = "mutation($pullRequestId: ID!) { enablePullRequestAutoMerge(input: {}) { x } }"
    variables = {"pullRequestId": "PR_5", "mergeMethod": "MERGE"}
    fake.post("/graphql", {"query": enable, "variables": variables})
    armed = fake.get(f"/repos/{REPO}/pulls/5").json()["auto_merge"]
    assert armed == {"merge_method": "merge", "enabled_by": {"login": "bot"}}
    disable = enable.replace("enable", "disable")
    fake.post("/graphql", {"query": disable, "variables": {"pullRequestId": "PR_5"}})
    assert fake.get(f"/repos/{REPO}/pulls/5").json()["auto_merge"] is None


@pytest.mark.parametrize("variables", [{}, {"mergeMethod": None}], ids=["missing", "not text"])
def test_an_enable_mutation_without_a_merge_method_is_a_type_error(variables):
    fake = FakeGitHub(repo=REPO)
    fake.pulls[5] = {"number": 5, "node_id": "PR_5", "auto_merge": None}
    enable = "mutation($pullRequestId: ID!) { enablePullRequestAutoMerge(input: {}) { x } }"
    with pytest.raises(TypeError, match="mergeMethod"):
        fake.post(
            "/graphql", {"query": enable, "variables": {"pullRequestId": "PR_5", **variables}}
        )


def test_a_pull_requests_labels_are_its_issues_labels():
    fake = FakeGitHub(repo=REPO)
    fake.pulls[5] = {"number": 5, "labels": [{"name": "stale"}]}
    fake.add_issue(5, ("risk:low",))
    fake.post(f"/repos/{REPO}/issues/5/labels", {"labels": ["review:pass"]})
    fake.delete(f"/repos/{REPO}/issues/5/labels/risk%3Alow")
    assert fake.get(f"/repos/{REPO}/pulls/5").json()["labels"] == [{"name": "review:pass"}]


def test_a_single_ref_names_the_tip_of_its_branch():
    # Unserved, it would be a 404, which a reader takes for a branch that does not exist.
    fake = FakeGitHub(repo=REPO, refs={"main": "abc"})
    ref = fake.get(f"/repos/{REPO}/git/ref/heads/main").json()
    assert ref == {"ref": "refs/heads/main", "object": {"sha": "abc"}}


def test_an_activity_without_a_ref_fails_no_other_read():
    fake = FakeGitHub(repo=REPO, activity=[{"after": "abc"}])
    assert fake.get(f"/repos/{REPO}/labels").json() == []


def test_a_query_other_than_an_auto_merge_mutation_is_a_404_even_with_a_set_body():
    fake = FakeGitHub(repo=REPO, graphql_body=b"<html>")
    with pytest.raises(FetchError) as raised:
        fake.post("/graphql", {"query": "query { viewer { login } }"})
    assert raised.value.status == 404


# --- Parity: GitHubClient against a local server, and the fake ---------------

ERRORS = {
    ("GET", f"/repos/{REPO}/issues/404"): (404, "Not Found"),
    ("POST", f"/repos/{REPO}/labels"): (422, "Validation Failed"),
}


class _ErrorHandler(BaseHTTPRequestHandler):
    def _answer(self) -> None:
        status, message = ERRORS[(self.command, self.path)]
        body = json.dumps({"message": message}).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = _answer
    do_POST = _answer

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def local_client() -> Iterator[GitHubClient]:
    server = HTTPServer(("127.0.0.1", 0), _ErrorHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def opener(request: urllib.request.Request, timeout: float):
        local = urllib.request.Request(  # noqa: S310 - a loopback test server
            request.full_url.replace(pr_github_client.BASE_URL, base, 1),
            data=request.data,
            headers=dict(request.header_items()),
            method=request.get_method(),
        )
        return urllib.request.urlopen(local, timeout=timeout)  # noqa: S310

    yield GitHubClient("token", opener=opener)
    server.shutdown()
    server.server_close()
    thread.join()


def _raised(call) -> FetchError:
    with pytest.raises(FetchError) as raised:
        call()
    return raised.value


def test_the_fake_and_github_client_raise_the_same_404(local_client):
    fake = FakeGitHub(repo=REPO)
    path = f"/repos/{REPO}/issues/404"
    real, faked = _raised(lambda: local_client.get(path)), _raised(lambda: fake.get(path))
    assert (
        (real.status, str(real))
        == (faked.status, str(faked))
        == (
            404,
            f"GitHub API returned 404 for GET {path}: Not Found",
        )
    )


def test_the_fake_and_github_client_raise_the_same_422(local_client):
    fake = FakeGitHub(repo=REPO, labels={"x": {"name": "x"}})
    path = f"/repos/{REPO}/labels"
    payload: dict[str, object] = {"name": "x", "color": "ededed", "description": "x"}
    real = _raised(lambda: local_client.post(path, payload))
    faked = _raised(lambda: fake.post(path, payload))
    assert (
        (real.status, str(real))
        == (faked.status, str(faked))
        == (
            422,
            f"GitHub API returned 422 for POST {path}: Validation Failed",
        )
    )
