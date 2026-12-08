"""Fake gh and az CLIs and a git repository for the gather_inputs.py test suites.

The fakes answer from routes a test registers and log every argv, so a suite
can assert both the manifest and the forge calls made.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).with_name("gather_inputs.py")

# A fake forge CLI: answers the first route whose key equals its full argv,
# CLI name included, logs every argv to $FAKE_LOG, and exits 1 when no route
# matches. Exact matching makes a missing, extra or changed flag fail the test
# the way the real CLI would reject it.
FAKE_CLI = """\
import json, os, sys
argv = [os.path.basename(sys.argv[0]), *sys.argv[1:]]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps(argv) + "\\n")
for key, stdout, code in json.load(open(os.environ["FAKE_ROUTES"])):
    if key == argv:
        sys.stdout.write(stdout)
        sys.exit(code)
sys.stderr.write("fake: no route\\n")
sys.exit(1)
"""

GH_REMOTE = "https://github.com/acme/widget.git"
AZ_REMOTE = "https://dev.azure.com/acme/widget/_git/widget"


def git(repo, *args):
    subprocess.run(  # noqa: S603 -- test git setup with argv, no shell.
        ["git", "-C", str(repo), *args],  # noqa: S607 -- git from PATH.
        check=True,
        capture_output=True,
    )


def make_repo(tmp_path):
    """A git repository with one commit on branch `feature`."""
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "feature")
    git(path, "config", "user.email", "t@example.com")
    git(path, "config", "user.name", "t")
    (path / "a.txt").write_text("a\n")
    git(path, "add", "a.txt")
    git(path, "commit", "-q", "-m", "init")
    return path


class Forge:
    """Fake CLIs on PATH plus the routes they answer."""

    def __init__(self, tmp_path, clis=("gh", "az")):
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        self.log = tmp_path / "cli.log"
        self.routes_file = tmp_path / "routes.json"
        self.routes = []
        for name in clis:
            cli = self.bin / name
            cli.write_text(f"#!{sys.executable}\n{FAKE_CLI}")
            cli.chmod(0o755)

    def route(self, argv, payload, code=0):
        """Answer the call whose argv, CLI name included, equals `argv`."""
        stdout = payload if isinstance(payload, str) else json.dumps(payload)
        self.routes.append([list(argv), stdout, code])

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def run(self, repo, out, *args, extra_env=None):
        self.routes_file.write_text(json.dumps(self.routes))
        # Only the fake CLIs and git: a gh or az installed on the machine
        # (GitHub runners have both) must not answer for a missing fake.
        git_bin = shutil.which("git")
        assert git_bin, "git is needed to run these tests"
        link = self.bin / "git"
        if not link.exists():
            link.symlink_to(git_bin)
        env = {
            "PATH": str(self.bin),
            "HOME": os.environ["HOME"],
            "FAKE_LOG": str(self.log),
            "FAKE_ROUTES": str(self.routes_file),
            **(extra_env or {}),
        }
        return subprocess.run(  # noqa: S603 -- test invokes its own script with argv, no shell.
            [sys.executable, str(SCRIPT), "--repo", str(repo), "--out", str(out), *args],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )


def manifest(out):
    return json.loads((out / "inputs.json").read_text())


def assert_fallback(result, out, reason):
    assert result.returncode == 3, result.stderr
    found = manifest(out)
    assert found["files"] == {}
    assert [u["input"] for u in found["unchecked"]] == ["pr", "issue", "ci", "discussion"]
    assert all(reason in u["reason"] for u in found["unchecked"])
    assert not (out / "ci.json").exists()


# Full argv, CLI name included: the fake answers only an exact match.
GH_PULLS_FOR_BRANCH = ["gh", "api", "repos/acme/widget/pulls?head=acme:feature&state=open"]
GH_PULL_7 = ["gh", "api", "repos/acme/widget/pulls/7"]
GH_ISSUE_12 = ["gh", "api", "repos/acme/widget/issues/12"]
AZ_PR_LIST = ["az", "repos", "pr", "list", "--source-branch", "feature", "--status", "active"]
AZ_PR_SHOW = ["az", "repos", "pr", "show", "--id", "5"]
GH_DISCUSSION = {
    "review_comments": ["gh", "api", "repos/acme/widget/pulls/7/comments?per_page=100&page=1"],
    "reviews": ["gh", "api", "repos/acme/widget/pulls/7/reviews?per_page=100&page=1"],
    "issue_comments": ["gh", "api", "repos/acme/widget/issues/7/comments?per_page=100&page=1"],
}
AZ_THREADS = [
    "az", "devops", "invoke", "--area", "git", "--resource", "pullRequestThreads",
    "--route-parameters", "project=widget", "repositoryId=r-1", "pullRequestId=5",
    "--api-version", "7.1", "--http-method", "GET",
]  # fmt: skip


def github_routes(
    forge, check_runs, body="Adds the widget.\n\nCloses #12", mergeable=True, discussion=None
):
    pull = {
        "number": 7,
        "title": "Add widget",
        "body": body,
        "base": {"ref": "main"},
        "head": {"sha": "abc123"},
    }
    # The list endpoint returns no mergeability; only the single-PR endpoint does.
    forge.route(GH_PULLS_FOR_BRANCH, [pull])
    forge.route(GH_PULL_7, {**pull, "mergeable": mergeable})
    forge.route(GH_ISSUE_12, {"number": 12, "title": "Widget", "body": "Build the widget."})
    forge.route(
        ["gh", "api", "repos/acme/widget/commits/abc123/check-runs?per_page=100"],
        {"total_count": len(check_runs), "check_runs": check_runs},
    )
    forge.route(
        ["gh", "api", "repos/acme/widget/commits/abc123/status"],
        {"state": "pending", "statuses": []},
    )
    for kind, argv in GH_DISCUSSION.items():
        forge.route(argv, (discussion or {}).get(kind, []))


def azure_routes(forge, policies, work_items=({"id": 31},), merge_status="succeeded", threads=()):
    pull = {
        "pullRequestId": 5,
        "title": "Add widget",
        "description": "Adds the widget.",
        "targetRefName": "refs/heads/main",
        "lastMergeSourceCommit": {"commitId": "def456"},
        "mergeStatus": merge_status,
        "repository": {"id": "r-1", "project": {"name": "widget"}},
    }
    forge.route(az_argv(AZ_PR_LIST), [pull])
    forge.route(az_argv(AZ_PR_SHOW), pull)
    forge.route(az_argv(["az", "repos", "pr", "work-item", "list", "--id", "5"]), list(work_items))
    show = ["az", "boards", "work-item", "show", "--id", "31"]
    fields = ["--fields", "System.Title,System.Description", "--expand", "none"]
    forge.route(
        az_argv(show + fields),
        {"id": 31, "fields": {"System.Title": "Widget", "System.Description": "Build it."}},
    )
    forge.route(az_argv(["az", "repos", "pr", "policy", "list", "--id", "5"]), policies)
    forge.route(az_argv(AZ_THREADS), {"count": len(threads), "value": list(threads)})


def az_argv(command):
    """`command` with the flags gather_inputs.py appends to every az call."""
    return [*command, "--detect", "true", "--output", "json"]


def policy(type_name, status, display=None):
    settings = {"displayName": display} if display else {}
    return {
        "status": status,
        "configuration": {"type": {"displayName": type_name}, "settings": settings},
    }
