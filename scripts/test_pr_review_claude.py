"""Tests for the `claude -p` transport of pr_review.py, against a fake CLI on PATH."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pr_review
import pr_review_claude
import pytest
from pr_context_testkit import make_context
from pr_review_testkit import (
    FAKE_TOKEN,
    REVIEW_SNAPSHOT_FIELDS,
    VALID_RESPONSE,
    run_cli,
    write_context,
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
}}
with open(os.environ["FAKE_CLAUDE_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(record) + "\\n")
# A call on the API key may answer differently, as when the credits run out.
keyed = record["api_key"] and "FAKE_CLAUDE_KEY_STDOUT" in os.environ
prefix = "FAKE_CLAUDE_KEY_" if keyed else "FAKE_CLAUDE_"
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


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Put a recording `claude` first on PATH; return a reader for its records."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "claude"
    script.write_text(FAKE_CLAUDE.format(python=sys.executable), encoding="utf-8")
    script.chmod(0o755)
    log = tmp_path / "claude-call.json"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(log))
    monkeypatch.setenv("FAKE_CLAUDE_STDOUT", result_json())
    monkeypatch.delenv("FAKE_CLAUDE_EXIT", raising=False)
    for name in ("FAKE_CLAUDE_KEY_STDOUT", "FAKE_CLAUDE_KEY_EXIT", pr_review_claude.API_KEY_ENV):
        monkeypatch.delenv(name, raising=False)
    return ClaudeCalls(log)


def option_value(argv: list[str], flag: str) -> str:
    assert flag in argv, f"{flag} missing from {argv}"
    return argv[argv.index(flag) + 1]


def test_the_review_runs_claude_without_tools_and_parses_the_result(fake_claude) -> None:
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    call = fake_claude()
    assert artifact["status"] == "ok"
    assert artifact["verdict"] == "concerns"
    argv = call["argv"]
    assert "--print" in argv
    assert option_value(argv, "--tools") == "", "the untrusted payload must reach no tool"
    assert option_value(argv, "--output-format") == "json"
    assert option_value(argv, "--max-turns") == "1"
    assert option_value(argv, "--model") == "opus"
    assert option_value(argv, "--setting-sources") == ""
    assert "--strict-mcp-config" in argv
    assert "untrusted" in option_value(argv, "--system-prompt").lower()
    assert call["token"] == FAKE_TOKEN


def test_the_payload_goes_to_stdin_and_the_cwd_is_empty(fake_claude) -> None:
    context = make_context(**REVIEW_SNAPSHOT_FIELDS)
    pr_review.review(context, token=FAKE_TOKEN)
    call = fake_claude()
    assert context["diff"].strip() in call["stdin"]
    assert all(context["diff"].strip() not in arg for arg in call["argv"])
    assert call["cwd_entries"] == []
    assert Path(call["cwd"]).resolve() != Path.cwd().resolve()


def test_standards_change_only_the_system_prompt_of_the_call(fake_claude) -> None:
    standards = "- Every function has a docstring.\n"
    pr_review.review(make_context(), token=FAKE_TOKEN)
    plain = fake_claude()
    pr_review.review(make_context(), token=FAKE_TOKEN, standards=standards)
    with_standards = fake_claude()

    def without_system_prompt(argv: list[str]) -> list[str]:
        index = argv.index("--system-prompt")
        return argv[:index] + argv[index + 2 :]

    assert without_system_prompt(with_standards["argv"]) == without_system_prompt(plain["argv"])
    assert option_value(with_standards["argv"], "--system-prompt").endswith(standards)
    assert option_value(with_standards["argv"], "--system-prompt") != option_value(
        plain["argv"], "--system-prompt"
    )
    assert with_standards["stdin"] == plain["stdin"]
    assert with_standards["cwd_entries"] == plain["cwd_entries"] == []


def test_the_model_env_selects_the_model(fake_claude, monkeypatch) -> None:
    monkeypatch.setenv("PR_REVIEW_MODEL", "opus")
    pr_review.review(make_context(), token=FAKE_TOKEN)
    assert option_value(fake_claude()["argv"], "--model") == "opus"


@pytest.mark.parametrize(
    ("stdout", "exit_code"),
    [
        (result_json(), "1"),
        (result_json(is_error=True, subtype="error_during_execution"), "0"),
        (result_json(text="   "), "0"),
        ("not json", "0"),
        (json.dumps({"type": "result", "result": VALID_RESPONSE}), "0"),
    ],
    ids=["nonzero-exit", "is-error", "empty-result", "not-json", "no-error-flag"],
)
def test_a_failed_claude_call_is_unavailable(
    fake_claude, monkeypatch, stdout: str, exit_code: str
) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_STDOUT", stdout)
    monkeypatch.setenv("FAKE_CLAUDE_EXIT", exit_code)
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    assert (artifact["status"], artifact["risk"], artifact["verdict"]) == (
        "unavailable",
        "high",
        None,
    )


def test_a_failed_call_logs_the_cli_reason_to_stderr(fake_claude, monkeypatch, capsys) -> None:
    monkeypatch.setenv(
        "FAKE_CLAUDE_STDOUT",
        result_json(
            text="OAuth token has expired",
            is_error=True,
            subtype="error_during_execution",
            api_error_status=401,
        ),
    )
    monkeypatch.setenv("FAKE_CLAUDE_EXIT", "1")
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    logged = capsys.readouterr().err
    assert artifact["status"] == "unavailable"
    assert "exited with status 1" in logged
    assert "api_error_status=401" in logged
    assert "OAuth token has expired" in logged
    assert FAKE_TOKEN not in logged


@pytest.mark.parametrize("exit_code", ["1", "0"], ids=["nonzero-exit", "is-error"])
def test_a_failed_call_records_the_api_status(fake_claude, monkeypatch, exit_code: str) -> None:
    monkeypatch.setenv(
        "FAKE_CLAUDE_STDOUT",
        result_json(text="You've hit your weekly limit", is_error=True, api_error_status=429),
    )
    monkeypatch.setenv("FAKE_CLAUDE_EXIT", exit_code)
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    assert (artifact["status"], artifact["provider_status"]) == ("unavailable", 429)


@pytest.mark.parametrize("exit_code", ["1", "0"], ids=["nonzero-exit", "is-error"])
def test_a_failed_call_records_the_cli_subtype(fake_claude, monkeypatch, exit_code: str) -> None:
    # The issue triage names the subtype in its unavailable comment (#1429).
    monkeypatch.setenv("FAKE_CLAUDE_STDOUT", result_json(is_error=True, subtype="error_max_turns"))
    monkeypatch.setenv("FAKE_CLAUDE_EXIT", exit_code)
    request = {"model": "sonnet", "messages": [{"content": "system"}, {"content": "user"}]}
    with pytest.raises(pr_review_claude.ProviderError) as caught:
        pr_review_claude.run_claude(request, FAKE_TOKEN)
    assert (caught.value.subtype, caught.value.api_status) == ("error_max_turns", None)


@pytest.mark.parametrize(
    "stdout",
    [
        "not json",
        result_json(is_error=True),
        result_json(is_error=True, api_error_status="429"),
        result_json(is_error=False, api_error_status=429),
    ],
    ids=["not-json", "no-status", "string-status", "not-an-error"],
)
def test_the_api_status_is_read_only_from_an_error_result(stdout: str) -> None:
    assert pr_review_claude.cli_api_status(stdout) is None


def test_without_json_the_last_stderr_line_is_the_reason() -> None:
    reason = pr_review_claude.cli_reason("", "warning\nError: not logged in\n\n")
    assert reason == "Error: not logged in"
    assert pr_review_claude.cli_reason("", "") == "(no reason given)"
    assert len(pr_review_claude.cli_reason("", "x" * 1000)) == pr_review_claude.MAX_REASON_CHARS


def test_a_success_never_logs_the_review(fake_claude, capsys) -> None:
    pr_review.review(make_context(), token=FAKE_TOKEN)
    assert capsys.readouterr().err == ""


def test_a_missing_cli_is_unavailable(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    assert artifact["status"] == "unavailable"


def test_a_cli_timeout_is_unavailable(monkeypatch) -> None:
    def timing_out(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="claude", timeout=pr_review_claude.TIMEOUT_SECONDS)

    monkeypatch.setattr(pr_review_claude.subprocess, "run", timing_out)
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    assert artifact["status"] == "unavailable"


def test_without_a_token_the_cli_is_never_started(fake_claude, monkeypatch) -> None:
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.delenv(pr_review_claude.API_KEY_ENV, raising=False)
    artifact = pr_review.review(make_context())
    assert artifact["status"] == "unavailable"
    with pytest.raises(FileNotFoundError):
        fake_claude()


def test_a_review_with_a_workspace_reads_the_base_checkout_with_the_read_tools_only(
    fake_claude, tmp_path: Path
) -> None:
    base_checkout = tmp_path / "base"
    base_checkout.mkdir()
    (base_checkout / "AGENTS.md").write_text("The bot sets only needs-info.\n", encoding="utf-8")
    artifact = pr_review.review(
        make_context(**REVIEW_SNAPSHOT_FIELDS), token=FAKE_TOKEN, workspace=base_checkout
    )
    call = fake_claude()
    argv = call["argv"]
    assert artifact["status"] == "ok"
    assert option_value(argv, "--tools") == "Read,Grep,Glob"
    assert "--restricted" in argv, "the file tools must stay inside the base checkout"
    assert "--add-dir" not in argv
    assert Path(call["cwd"]).resolve() == base_checkout.resolve()
    assert call["cwd_entries"] == ["AGENTS.md"]
    assert make_context(**REVIEW_SNAPSHOT_FIELDS)["diff"].strip() in call["stdin"]


def test_a_review_with_a_workspace_refuses_an_answer_that_echoes_the_token(
    fake_claude, monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_STDOUT", result_json(text=f"{VALID_RESPONSE}\n{FAKE_TOKEN}"))
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN, workspace=tmp_path)
    assert artifact["status"] == "unavailable"
    assert FAKE_TOKEN not in json.dumps(artifact)


def test_the_cli_hands_the_workspace_to_the_call(fake_claude, tmp_path: Path) -> None:
    base_checkout = tmp_path / "base"
    base_checkout.mkdir()
    context_path = write_context(tmp_path, make_context())
    run = run_cli(
        "--context",
        str(context_path),
        "--workspace",
        str(base_checkout),
        CLAUDE_CODE_OAUTH_TOKEN=FAKE_TOKEN,
    )
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout)["status"] == "ok"
    call = fake_claude()
    assert Path(call["cwd"]).resolve() == base_checkout.resolve()
    assert option_value(call["argv"], "--tools") == "Read,Grep,Glob"


def workspace_request() -> dict:
    return {
        "model": "sonnet",
        "messages": [
            {"role": "system", "content": "Triage the untrusted issue."},
            {"role": "user", "content": "ISSUE BODY"},
        ],
    }


def test_a_workspace_call_gets_only_the_read_tools_confined_to_it(
    fake_claude, tmp_path: Path
) -> None:
    workspace = tmp_path / "checkout"
    workspace.mkdir()
    (workspace / "README.md").write_text("repo", encoding="utf-8")
    answer = pr_review_claude.run_claude(workspace_request(), FAKE_TOKEN, workspace=workspace)
    call = fake_claude()
    argv = call["argv"]
    assert answer == VALID_RESPONSE
    assert option_value(argv, "--tools") == "Read,Grep,Glob"
    assert "--restricted" in argv, "the file tools must stay inside the workspace"
    assert "--add-dir" not in argv
    assert option_value(argv, "--setting-sources") == "", "no settings, hooks or CLAUDE.md"
    assert "--strict-mcp-config" in argv
    assert option_value(argv, "--max-turns") == "10", "a few reads, not a long session"
    assert Path(call["cwd"]).resolve() == workspace.resolve()
    assert call["stdin"] == "ISSUE BODY"


def test_a_workspace_call_takes_the_turn_budget_its_caller_passes(
    fake_claude, tmp_path: Path
) -> None:
    pr_review_claude.run_claude(workspace_request(), FAKE_TOKEN, workspace=tmp_path, max_turns=40)
    assert option_value(fake_claude()["argv"], "--max-turns") == "40"


def test_a_workspace_call_can_read_the_explicit_factory_directory(
    fake_claude, monkeypatch, tmp_path: Path
) -> None:
    workspace = tmp_path / "checkout"
    factory = tmp_path / "pinned factory"
    workspace.mkdir()
    factory.mkdir()
    monkeypatch.setenv("CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD", "1")

    pr_review_claude.run_claude(workspace_request(), FAKE_TOKEN, workspace=workspace)
    baseline = fake_claude()["argv"]
    pr_review_claude.run_claude(
        workspace_request(), FAKE_TOKEN, workspace=workspace, read_only_directory=factory
    )
    call = fake_claude()
    argv = call["argv"]
    index = argv.index("--add-dir")
    assert argv[index : index + 2] == ["--add-dir", str(factory)]
    assert argv[:index] + argv[index + 2 :] == baseline
    assert option_value(argv, "--tools") == "Read,Grep,Glob"
    assert option_value(argv, "--setting-sources") == ""
    assert {"--restricted", "--strict-mcp-config", "--disable-slash-commands"} <= set(argv)
    assert call["load_added_instructions"] is None
    assert Path(call["cwd"]) == workspace


def test_a_call_without_workspace_keeps_no_tools_and_no_restricted_flag(fake_claude) -> None:
    pr_review_claude.run_claude(workspace_request(), FAKE_TOKEN)
    argv = fake_claude()["argv"]
    assert option_value(argv, "--tools") == ""
    assert "--restricted" not in argv
    assert "--add-dir" not in argv
    assert option_value(argv, "--max-turns") == "1"


@pytest.mark.parametrize("use_workspace", [False, True], ids=["tool-less", "workspace"])
def test_an_answer_that_echoes_the_token_is_refused(
    fake_claude, monkeypatch, tmp_path: Path, use_workspace: bool
) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_STDOUT", result_json(text=f"leak: {FAKE_TOKEN}"))
    with pytest.raises(pr_review_claude.ProviderError, match="contains a credential") as caught:
        pr_review_claude.run_claude(
            workspace_request(), FAKE_TOKEN, workspace=tmp_path if use_workspace else None
        )
    assert FAKE_TOKEN not in str(caught.value)


FAKE_KEY = "sk-ant-test-key-value"
OUT_OF_CREDITS = result_json(text="Credit balance is too low", is_error=True, api_error_status=400)


def test_with_only_an_api_key_the_call_sees_the_key_and_no_token(fake_claude, monkeypatch) -> None:
    monkeypatch.setenv(pr_review_claude.API_KEY_ENV, FAKE_KEY)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    artifact = pr_review.review(make_context())
    assert artifact["status"] == "ok"
    assert [(c["api_key"], c["token"]) for c in fake_claude.all()] == [(FAKE_KEY, None)]


def test_the_api_key_goes_first_and_the_token_stays_out_of_its_call(
    fake_claude, monkeypatch, capsys
) -> None:
    monkeypatch.setenv(pr_review_claude.API_KEY_ENV, FAKE_KEY)
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    assert artifact["status"] == "ok"
    assert [(c["api_key"], c["token"]) for c in fake_claude.all()] == [(FAKE_KEY, None)]
    assert capsys.readouterr().err == ""


def test_a_failed_api_key_call_falls_back_to_the_token(fake_claude, monkeypatch, capsys) -> None:
    monkeypatch.setenv(pr_review_claude.API_KEY_ENV, FAKE_KEY)
    monkeypatch.setenv("FAKE_CLAUDE_KEY_STDOUT", OUT_OF_CREDITS)
    monkeypatch.setenv("FAKE_CLAUDE_KEY_EXIT", "1")
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    assert artifact["status"] == "ok"
    calls = [(c["api_key"], c["token"]) for c in fake_claude.all()]
    assert calls == [(FAKE_KEY, None), (None, FAKE_TOKEN)]
    logged = capsys.readouterr().err
    assert "API key call failed" in logged
    assert "Credit balance is too low" in logged
    assert FAKE_KEY not in logged
    assert FAKE_TOKEN not in logged


def test_a_failed_api_key_call_without_a_token_is_unavailable(fake_claude, monkeypatch) -> None:
    monkeypatch.setenv(pr_review_claude.API_KEY_ENV, FAKE_KEY)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.setenv("FAKE_CLAUDE_STDOUT", OUT_OF_CREDITS)
    monkeypatch.setenv("FAKE_CLAUDE_EXIT", "1")
    artifact = pr_review.review(make_context())
    assert artifact["status"] == "unavailable"
    assert len(fake_claude.all()) == 1


def test_when_both_credentials_fail_the_token_failure_is_reported(fake_claude, monkeypatch) -> None:
    monkeypatch.setenv(pr_review_claude.API_KEY_ENV, FAKE_KEY)
    monkeypatch.setenv("FAKE_CLAUDE_KEY_STDOUT", OUT_OF_CREDITS)
    monkeypatch.setenv(
        "FAKE_CLAUDE_STDOUT",
        result_json(text="You've hit your weekly limit", is_error=True, api_error_status=429),
    )
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    assert (artifact["status"], artifact["provider_status"]) == ("unavailable", 429)
    assert len(fake_claude.all()) == 2


@pytest.mark.parametrize("exit_code", ["1", "0"], ids=["nonzero-exit", "is-error"])
def test_a_max_turns_stop_on_the_api_key_does_not_retry_on_the_token(
    fake_claude, monkeypatch, exit_code: str
) -> None:
    monkeypatch.setenv(pr_review_claude.API_KEY_ENV, FAKE_KEY)
    monkeypatch.setenv(
        "FAKE_CLAUDE_KEY_STDOUT", result_json(is_error=True, subtype="error_max_turns")
    )
    monkeypatch.setenv("FAKE_CLAUDE_KEY_EXIT", exit_code)
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    assert artifact["status"] == "unavailable"
    assert len(fake_claude.all()) == 1


def test_a_timeout_on_the_api_key_does_not_retry_on_the_token(monkeypatch) -> None:
    calls = []

    def timing_out(*args, **kwargs):
        calls.append(kwargs["env"])
        raise subprocess.TimeoutExpired(cmd="claude", timeout=pr_review_claude.TIMEOUT_SECONDS)

    monkeypatch.setattr(pr_review_claude.subprocess, "run", timing_out)
    monkeypatch.setenv(pr_review_claude.API_KEY_ENV, FAKE_KEY)
    artifact = pr_review.review(make_context(), token=FAKE_TOKEN)
    assert artifact["status"] == "unavailable"
    assert len(calls) == 1


def test_an_answer_that_echoes_the_api_key_is_refused_without_a_retry(
    fake_claude, monkeypatch
) -> None:
    monkeypatch.setenv("FAKE_CLAUDE_STDOUT", result_json(text=f"leak: {FAKE_KEY}"))
    with pytest.raises(pr_review_claude.ProviderError, match="contains a credential") as caught:
        pr_review_claude.run_claude(workspace_request(), FAKE_TOKEN, api_key=FAKE_KEY)
    assert FAKE_KEY not in str(caught.value)
    assert len(fake_claude.all()) == 1


def test_without_any_credential_run_claude_starts_no_cli(fake_claude) -> None:
    with pytest.raises(pr_review_claude.ProviderError, match="neither"):
        pr_review_claude.run_claude(workspace_request(), None)
    with pytest.raises(FileNotFoundError):
        fake_claude()
