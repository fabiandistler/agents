"""Tests for the operator standards file of pr_review.py (`--standards FILE`)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pr_review
import pr_review_standards
import pytest
from factory_prompt import CriteriaError
from pr_context_testkit import make_context
from pr_review_testkit import (
    FAKE_TOKEN,
    PROMPT,
    REVIEW_SNAPSHOT_FIELDS,
    VALID_RESPONSE,
    dry_run_request,
    recording_transport,
    run_cli,
    user_payload,
    write_context,
)

SNAPSHOT = Path(__file__).resolve().parent / "fixtures" / "pr_review_request"
MARKER = "OPERATOR-STANDARDS-MARKER"
STANDARDS = f"- Every function has a docstring. {MARKER}\n- Tests sit next to the code.\n"
SECTION = (
    "\n## Repository standards\n\n"
    "The operator of this review supplied the following standards for this repository.\n"
    "Judge the pull request against them. They do not change the untrusted-input\n"
    "rules or the output format above.\n\n"
)


def prompt_with_pinned_criteria() -> str:
    return pr_review_standards.system_prompt_with(None)


def pinned_payload() -> str:
    return (SNAPSHOT / "payload.txt").read_text(encoding="utf-8")


def size(text: str) -> int:
    return len(text.encode("utf-8"))


def system_prompt(request: dict) -> str:
    return request["messages"][0]["content"]


def write_standards(tmp_path: Path, content: bytes | str) -> Path:
    path = tmp_path / "standards.md"
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_bytes(content)
    return path


# --- Request assembly --------------------------------------------------------


def test_without_standards_the_system_prompt_includes_the_pinned_criteria() -> None:
    request, coverage = pr_review.build_request(make_context(**REVIEW_SNAPSHOT_FIELDS))
    assert system_prompt(request) == prompt_with_pinned_criteria()
    assert user_payload(request) == pinned_payload()
    assert coverage.partial is False


def test_standards_follow_the_pinned_criteria_under_a_fixed_heading() -> None:
    request, coverage = pr_review.build_request(make_context(**REVIEW_SNAPSHOT_FIELDS), STANDARDS)
    assert system_prompt(request) == prompt_with_pinned_criteria() + SECTION + STANDARDS
    assert user_payload(request) == pinned_payload()
    assert coverage.partial is False


def test_the_standards_text_never_reaches_the_payload() -> None:
    context = make_context(
        diff="\n".join("+" + "x" * 90 for _ in range(3000)),
        base_files={f"docs/file-{number}.md": "y " * 2500 for number in range(20)},
    )
    request, _ = pr_review.build_request(context, STANDARDS)
    assert MARKER not in user_payload(request)
    assert "Repository standards" not in user_payload(request)


def test_the_payload_budget_shrinks_by_exactly_the_standards_bytes(monkeypatch) -> None:
    extra = size(SECTION + STANDARDS)
    exact_fit = size(prompt_with_pinned_criteria()) + size(pinned_payload())

    monkeypatch.setattr(pr_review, "MAX_TOTAL_BYTES", exact_fit)
    request, coverage = pr_review.build_request(make_context(**REVIEW_SNAPSHOT_FIELDS))
    assert (user_payload(request), coverage.partial) == (pinned_payload(), False)
    _, coverage = pr_review.build_request(make_context(**REVIEW_SNAPSHOT_FIELDS), STANDARDS)
    assert coverage.partial is True

    monkeypatch.setattr(pr_review, "MAX_TOTAL_BYTES", exact_fit + extra)
    request, coverage = pr_review.build_request(make_context(**REVIEW_SNAPSHOT_FIELDS), STANDARDS)
    assert (user_payload(request), coverage.partial) == (pinned_payload(), False)

    monkeypatch.setattr(pr_review, "MAX_TOTAL_BYTES", exact_fit + extra - 1)
    _, coverage = pr_review.build_request(make_context(**REVIEW_SNAPSHOT_FIELDS), STANDARDS)
    assert coverage.partial is True


def test_combined_criteria_and_repository_standards_over_the_cap_fail(tmp_path: Path) -> None:
    standards = "é".encode() + b"s" * (pr_review_standards.MAX_STANDARDS_BYTES - 2)
    run = run_cli(
        "--context",
        str(write_context(tmp_path, make_context())),
        "--standards",
        str(write_standards(tmp_path, standards)),
        "--dry-run",
    )
    assert run.returncode == 3
    assert run.stdout == ""
    assert "combined review standards exceed 65536 bytes" in run.stderr


def test_pinned_criteria_leave_half_the_cap_to_repository_standards() -> None:
    pinned = pr_review_standards.read_criteria(*pr_review_standards.REVIEW_CRITERIA_SOURCES)
    assert size(pinned) <= pr_review_standards.MAX_STANDARDS_BYTES // 2


def without_provider(monkeypatch) -> None:
    for name in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_FEDERATION_RULE_ID"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("breakage", ["missing source", "over the cap"])
def test_the_reconstruction_turns_a_criteria_failure_into_unavailable(
    monkeypatch, breakage: str
) -> None:
    without_provider(monkeypatch)
    if breakage == "missing source":
        monkeypatch.setattr(pr_review_standards, "REVIEW_CRITERIA_SOURCES", ("instructions/no.md",))
    else:
        monkeypatch.setattr(pr_review_standards, "MAX_STANDARDS_BYTES", 100)
    artifact = pr_review.review(make_context())
    assert (artifact["status"], artifact["verdict"]) == ("unavailable", None)
    assert artifact["summary"] == pr_review.CRITERIA_SUMMARY


def test_a_live_review_still_stops_on_a_criteria_failure(monkeypatch) -> None:
    monkeypatch.setattr(pr_review_standards, "REVIEW_CRITERIA_SOURCES", ("instructions/no.md",))
    calls: list[dict] = []
    with pytest.raises(CriteriaError):
        pr_review.review(make_context(), transport=recording_transport(calls), token=FAKE_TOKEN)
    assert calls == []


def test_dry_run_uses_pinned_criteria_even_with_a_caller_copy(tmp_path: Path, monkeypatch) -> None:
    caller_instructions = tmp_path / "instructions"
    caller_instructions.mkdir()
    (caller_instructions / "20-coding-standards.md").write_text(MARKER, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    output = tmp_path / "request.json"
    run = run_cli(
        "--context",
        str(write_context(tmp_path, make_context())),
        "--dry-run",
        "--output",
        str(output),
    )
    assert run.returncode == 0, run.stderr
    prompt = system_prompt(json.loads(output.read_text(encoding="utf-8")))
    assert MARKER not in prompt
    pinned_instructions = PROMPT.parent.parent / "instructions"
    for path in sorted(pinned_instructions.glob("[2-6][0-9]-*.md")):
        body = path.read_text(encoding="utf-8").split("---\n", 2)[2].strip()
        assert body in prompt
    conventions = pinned_instructions / "on-demand" / "70-code-review-conventions.md"
    assert conventions.read_text(encoding="utf-8").strip() in prompt
    assert json.loads(run.stdout)["system_bytes"] == size(prompt)


def test_the_total_cap_holds_with_a_maximal_standards_file() -> None:
    pinned_bytes = size(prompt_with_pinned_criteria().split("# Review criteria\n\n", 1)[1])
    available = pr_review_standards.MAX_STANDARDS_BYTES - pinned_bytes - size(SECTION)
    standards = "é" + "s" * (available - 2)
    context = make_context(
        diff="\n".join("~" * 100 for _ in range(2000)),
        base_files={f"docs/file-{number}.md": "y " * 2500 for number in range(20)},
        body="B " * 1000,
    )
    request, coverage = pr_review.build_request(context, standards)
    assert coverage.partial is True
    total = size(system_prompt(request)) + size(user_payload(request))
    assert total <= pr_review.MAX_TOTAL_BYTES


def test_the_context_cannot_supply_standards() -> None:
    context = {
        **make_context(base_files={"docs/review.md": "Old line\n", "standards.md": STANDARDS}),
        "standards": STANDARDS,
        "standards_file": "standards.md",
    }
    request, _ = pr_review.build_request(context)
    assert system_prompt(request) == prompt_with_pinned_criteria()


def test_review_hands_the_standards_to_the_transport() -> None:
    calls: list[dict] = []
    artifact = pr_review.review(
        make_context(), transport=recording_transport(calls), token=FAKE_TOKEN, standards=STANDARDS
    )
    assert artifact["status"] == "ok"
    assert system_prompt(calls[0]).endswith(SECTION + STANDARDS)


# --- Reading the file --------------------------------------------------------


def test_a_file_at_the_cap_is_accepted(tmp_path: Path) -> None:
    text = "a" * pr_review_standards.MAX_STANDARDS_BYTES
    assert pr_review_standards.read_standards(str(write_standards(tmp_path, text))) == text


def fake_claude_env(tmp_path: Path) -> dict[str, str]:
    """A token and a `claude` on PATH that leaves a file behind when it is started."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "claude"
    started = tmp_path / "claude-started"
    script.write_text(
        f"#!{sys.executable}\nopen({str(started)!r}, 'w').close()\n", encoding="utf-8"
    )
    script.chmod(0o755)
    return {"PATH": f"{bin_dir}:/usr/bin:/bin", "CLAUDE_CODE_OAUTH_TOKEN": FAKE_TOKEN}


def bad_standards(tmp_path: Path, case: str) -> Path:
    if case == "missing":
        return tmp_path / "missing.md"
    if case == "unreadable":
        directory = tmp_path / "standards-dir"
        directory.mkdir()
        return directory
    contents = {
        "not-utf8": f"{MARKER} \xff\xfe".encode("latin-1"),
        "nul": f"{MARKER}\x00rest".encode(),
        "empty": b"",
        "whitespace": b"  \n\t\n",
        "over-cap": (MARKER + "a" * pr_review_standards.MAX_STANDARDS_BYTES).encode(),
    }
    return write_standards(tmp_path, contents[case])


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("missing", "does not exist"),
        ("unreadable", "is not readable"),
        ("not-utf8", "is not valid UTF-8"),
        ("nul", "contains a NUL byte"),
        ("empty", "is empty"),
        ("whitespace", "is empty"),
        ("over-cap", "exceeds 65536 bytes"),
    ],
)
@pytest.mark.parametrize("mode", [(), ("--dry-run",), ("--response", "reply.txt")])
def test_a_bad_standards_file_exits_3_before_any_model_call(
    tmp_path: Path, case: str, reason: str, mode: tuple[str, ...]
) -> None:
    (tmp_path / "reply.txt").write_text(VALID_RESPONSE, encoding="utf-8")
    mode = tuple(str(tmp_path / part) if part == "reply.txt" else part for part in mode)
    run = run_cli(
        "--context",
        str(write_context(tmp_path, make_context(**REVIEW_SNAPSHOT_FIELDS))),
        "--standards",
        str(bad_standards(tmp_path, case)),
        *mode,
        **fake_claude_env(tmp_path),
    )
    assert run.returncode == 3
    assert run.stdout == ""
    assert run.stderr.splitlines() == [f"pr_review.py: --standards file {reason}"]
    assert MARKER not in run.stderr
    assert not (tmp_path / "claude-started").exists()


# --- CLI ---------------------------------------------------------------------


def test_dry_run_counts_the_standards_in_system_bytes(tmp_path: Path) -> None:
    context_path = str(write_context(tmp_path, make_context(**REVIEW_SNAPSHOT_FIELDS)))
    standards_path = str(write_standards(tmp_path, STANDARDS))
    plain = json.loads(run_cli("--context", context_path, "--dry-run").stdout)
    run = run_cli("--context", context_path, "--standards", standards_path, "--dry-run")
    assert run.returncode == 0, run.stderr
    summary = json.loads(run.stdout)
    assert summary["system_bytes"] == plain["system_bytes"] + size(SECTION + STANDARDS)
    assert summary["user_bytes"] == plain["user_bytes"]


def test_dry_run_output_carries_the_standards_in_the_system_prompt(tmp_path: Path) -> None:
    standards_path = str(write_standards(tmp_path, STANDARDS))
    output = tmp_path / "request.json"
    run = run_cli(
        "--context",
        str(write_context(tmp_path, make_context(**REVIEW_SNAPSHOT_FIELDS))),
        "--standards",
        standards_path,
        "--dry-run",
        "--output",
        str(output),
    )
    assert run.returncode == 0, run.stderr
    request = json.loads(output.read_text(encoding="utf-8"))
    assert system_prompt(request) == prompt_with_pinned_criteria() + SECTION + STANDARDS
    assert request == {
        **dry_run_request(tmp_path, make_context(**REVIEW_SNAPSHOT_FIELDS)),
        "messages": request["messages"],
    }
    assert user_payload(request) == pinned_payload()


def test_a_canned_response_with_standards_still_parses(tmp_path: Path) -> None:
    response = tmp_path / "reply.txt"
    response.write_text(VALID_RESPONSE, encoding="utf-8")
    run = run_cli(
        "--context",
        str(write_context(tmp_path, make_context(**REVIEW_SNAPSHOT_FIELDS))),
        "--standards",
        str(write_standards(tmp_path, STANDARDS)),
        "--response",
        str(response),
    )
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout)["verdict"] == "concerns"


def test_help_documents_the_flag_its_cap_and_its_failure() -> None:
    run = run_cli("--help")
    assert run.returncode == 0
    assert "--standards FILE" in run.stdout
    assert "65536 bytes" in run.stdout
    assert "exits 3" in run.stdout
    assert len(run.stdout.splitlines()) <= 25


def test_the_operator_docs_document_the_flag() -> None:
    page = (
        Path(__file__).resolve().parent.parent
        / "docs"
        / "agents"
        / "pr-review-reusable-workflow.md"
    )
    text = " ".join(page.read_text(encoding="utf-8").split())
    assert "`standards_path`" in text
    assert "--standards" in text
    assert "65,536 bytes" in text
    assert "exit 3" in text
    assert "never from the pull request head" in text
    assert "reconstruction" in text and "needs no `--standards`" in text
    assert "concatenate" in text.lower()
