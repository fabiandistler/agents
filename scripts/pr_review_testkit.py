"""Shared builders for the review tests (test_pr_review*.py).

The context mirrors what ``pr_github.py`` emits; ``run_cli`` runs
``pr_review.py`` with the provider environment cleared, so no test calls a model;
``install_fake_claude`` puts a recording `claude` on PATH for the transport tests.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pr_review_claude
import pytest
from pr_context_testkit import file_entry

SCRIPT = Path(__file__).resolve().parent / "pr_review.py"
PROMPT = Path(__file__).resolve().parent / "pr_review_prompt.md"

VALID_RESPONSE = """\
RISK: medium
VERDICT: concerns
SUMMARY: The documentation change is useful but one heading no
longer matches the file it describes.

FINDINGS:
- docs/review.md:12 [warning] The heading is stale | fix: Rename the heading
* scripts/example.py [info] Minor wording | fix: Reflow the sentence
- docs/review.md:20 [blocker] The link target is missing
END
"""


# The context fields behind the pinned request snapshot (fixtures/pr_review_request)
# and the base-content tests: one changed ``docs/review.md`` with a diff and
# fetched base content. Pass them to ``make_context``; the values are shared, so a
# test that edits one builds its own copy first.
REVIEW_SNAPSHOT_FIELDS: dict = {
    "title": "Document the review bot",
    "body": "A short body.",
    "author": "fabiandistler",
    "head_sha": "abc123",
    "head_ref": "feat/x",
    "files": [file_entry("docs/review.md", additions=3, deletions=1)],
    "diff": "diff --git a/docs/review.md b/docs/review.md\n+New line\n",
    "base_files": {"docs/review.md": "Old line\n"},
    "base_paths": ["README.md", "docs/review.md", "scripts/tool.py"],
}


# Fields of a context whose diff, within its own caps, does not fit the total
# budget: the capped body, the full tree list and 300 long file paths leave the
# diff less room than its 200,000 bytes, after all base content is dropped.
_OVERFULL_FILES = [file_entry(f"src/{'p' * 90}-{number:03d}.py") for number in range(300)]
OVERFULL_CONTEXT_FIELDS: dict = {
    **REVIEW_SNAPSHOT_FIELDS,
    "files": _OVERFULL_FILES,
    "diff": "\n".join("~" * 99 for _ in range(2000)) + "\n",
    "base_files": {item["path"]: "y " * 2500 for item in _OVERFULL_FILES[:20]},
    "base_paths": [f"lib/{'q' * 60}-{number:04d}.py" for number in range(5000)],
    "body": "B " * 25_000,
}


# A stand-in for the subscription token; tests check that it is never echoed.
FAKE_TOKEN = "sk-test-secret-value"  # noqa: S105


def recording_transport(calls: list[dict], response: str = VALID_RESPONSE):
    def transport(request: dict) -> str:
        calls.append(request)
        return response

    return transport


def user_payload(request: dict) -> str:
    return request["messages"][1]["content"]


def run_cli(*args: str, **env: str) -> subprocess.CompletedProcess:
    clean_env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "PR_REVIEW_MODEL"}
    }
    clean_env.update(env)
    return subprocess.run(  # noqa: S603 -- test invokes its own script with argv, no shell.
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        env=clean_env,
        check=False,
    )


def write_context(tmp_path: Path, context: dict) -> Path:
    path = tmp_path / "context.json"
    path.write_text(json.dumps(context), encoding="utf-8")
    return path


def dry_run_request(tmp_path: Path, context: dict, **env: str) -> dict:
    output = tmp_path / "request.json"
    run = run_cli(
        "--context",
        str(write_context(tmp_path, context)),
        "--dry-run",
        "--output",
        str(output),
        **env,
    )
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout)["output"] == str(output)
    return json.loads(output.read_text(encoding="utf-8"))


# The federation settings and the OIDC request the fake CLI records: the
# CLI reads the first six, the runner hands every step the last two.
FEDERATION_RECORD = (
    "ANTHROPIC_FEDERATION_RULE_ID",
    "ANTHROPIC_ORGANIZATION_ID",
    "ANTHROPIC_SERVICE_ACCOUNT_ID",
    "ANTHROPIC_WORKSPACE_ID",
    "ANTHROPIC_IDENTITY_TOKEN",
    "ANTHROPIC_IDENTITY_TOKEN_FILE",
    "ACTIONS_ID_TOKEN_REQUEST_URL",
    "ACTIONS_ID_TOKEN_REQUEST_TOKEN",
)

FAKE_CLAUDE = """\
#!{python}
import json, os, sys
record = {{
    "argv": sys.argv[1:],
    "cwd": os.getcwd(),
    "cwd_entries": os.listdir("."),
    "stdin": sys.stdin.read(),
    "token": os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"),
    "api_key": os.environ.get("ANTHROPIC_API_KEY"),
    "load_added_instructions": os.environ.get("CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD"),
    "federation": {{
        name: os.environ[name]
        for name in {federation_names!r}
        if name in os.environ
    }},
}}
with open(os.environ["FAKE_CLAUDE_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(record) + "\\n")
# A call on the API key may answer differently, as when the credits run out.
keyed = record["api_key"] and "FAKE_CLAUDE_KEY_STDOUT" in os.environ
# Likewise a call through workload identity federation.
federated = record["federation"] and "FAKE_CLAUDE_FEDERATION_STDOUT" in os.environ
prefix = "FAKE_CLAUDE_KEY_" if keyed else "FAKE_CLAUDE_FEDERATION_" if federated else "FAKE_CLAUDE_"
sys.stdout.write(os.environ[prefix + "STDOUT"])
sys.exit(int(os.environ.get(prefix + "EXIT", "0")))
"""


def result_json(text: str = VALID_RESPONSE, **overrides: object) -> str:
    result = {"type": "result", "subtype": "success", "is_error": False, "result": text}
    result.update(overrides)
    return json.dumps(result)


class ClaudeCalls:
    """Reads the fake CLI's records: calling it returns the last one."""

    def __init__(self, log: Path) -> None:
        self.log = log

    def all(self) -> list[dict]:
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def __call__(self) -> dict:
        return self.all()[-1]


def install_fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ClaudeCalls:
    """Put a recording `claude` first on PATH; return a reader for its records."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "claude"
    script.write_text(
        FAKE_CLAUDE.format(python=sys.executable, federation_names=FEDERATION_RECORD),
        encoding="utf-8",
    )
    script.chmod(0o755)
    log = tmp_path / "claude-call.json"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(log))
    monkeypatch.setenv("FAKE_CLAUDE_STDOUT", result_json())
    monkeypatch.delenv("FAKE_CLAUDE_EXIT", raising=False)
    for name in (
        "FAKE_CLAUDE_KEY_STDOUT",
        "FAKE_CLAUDE_KEY_EXIT",
        "FAKE_CLAUDE_FEDERATION_STDOUT",
        "FAKE_CLAUDE_FEDERATION_EXIT",
        pr_review_claude.API_KEY_ENV,
        *FEDERATION_RECORD,
    ):
        monkeypatch.delenv(name, raising=False)
    return ClaudeCalls(log)
