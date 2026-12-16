"""The comment threads the Consolidation gate's select step hands to context (#1392)."""

from __future__ import annotations

import json

import consolidation_gate
import consolidation_threads
import pytest
from consolidation_gate_testkit import FLOOR, REPO, TODAY, FakeRepo, comment
from test_consolidation_gate import retro_pull, two_files_one_dead_reference_each


def retro_pulls_with_threads():
    """Two merged Retro pull requests, each with a trusted comment thread."""
    return FakeRepo(
        closed_pulls=[retro_pull(31, 5), retro_pull(33, 6)],
        comments={
            31: [comment("Maintainer note on 31.", "fabiandistler", "OWNER")],
            33: [comment("Maintainer note on 33.", "fabiandistler", "OWNER")],
        },
    )


def gate_run(monkeypatch, tmp_path, client):
    """The workflow's two gate steps, select then context, both with --threads."""
    root = two_files_one_dead_reference_each(tmp_path / "repo")
    entries = tmp_path / "candidates.txt"
    entries.write_text("AGENTS.md\ndocs/agents/\n", encoding="utf-8")
    threads = tmp_path / "threads.json"
    output = tmp_path / "context.md"
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setattr(consolidation_gate, "GitHubClient", lambda token: client)
    select = ["select", "--repo", REPO, "--root", str(root), "--candidates", str(entries)]
    assert consolidation_gate.main([*select, "--threads", str(threads)], today=TODAY) == 0
    return root, threads, output


def test_one_gate_run_reads_each_comment_thread_once(monkeypatch, capsys, tmp_path):
    client = retro_pulls_with_threads().client()
    root, threads, output = gate_run(monkeypatch, tmp_path, client)
    selection = json.loads(capsys.readouterr().out)
    context = [
        "context",
        "--repo",
        REPO,
        "--root",
        str(root),
        "--file",
        selection["selected"],
        "--since",
        selection["since"],
        "--threads",
        str(threads),
        "--output",
        str(output),
    ]
    assert consolidation_gate.main(context) == 0
    for number in (31, 33):
        reads = [e for e in client.requests if e == f"GET /repos/{REPO}/issues/{number}/comments"]
        assert len(reads) == 1, number
    assert "Maintainer note on 33." in output.read_text(encoding="utf-8")


def test_the_threads_file_holds_the_repo_and_each_thread_by_number(monkeypatch, tmp_path):
    client = retro_pulls_with_threads().client()
    _, threads, _ = gate_run(monkeypatch, tmp_path, client)
    document = json.loads(threads.read_text(encoding="utf-8"))
    assert document == {
        "repo": REPO,
        "threads": {
            "31": [comment("Maintainer note on 31.", "fabiandistler", "OWNER")],
            "33": [comment("Maintainer note on 33.", "fabiandistler", "OWNER")],
        },
    }
    assert consolidation_threads.read_threads(threads, REPO) == {
        31: (comment("Maintainer note on 31.", "fabiandistler", "OWNER"),),
        33: (comment("Maintainer note on 33.", "fabiandistler", "OWNER"),),
    }


def test_the_context_from_handed_threads_equals_the_context_read_afresh(monkeypatch, tmp_path):
    client = retro_pulls_with_threads().client()
    root, threads, _ = gate_run(monkeypatch, tmp_path, client)
    known = consolidation_threads.read_threads(threads, REPO)

    def context(threads):
        fresh = retro_pulls_with_threads().client()
        return consolidation_gate.build_context(
            fresh, REPO, root=root, file="AGENTS.md", since=FLOOR, threads=threads
        )

    assert context(known) == context(None)
    assert "Maintainer note on 31." in context(known)


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        json.dumps({"repo": "someone/else", "threads": {}}),
        json.dumps({"repo": REPO, "threads": {"x": []}}),
        json.dumps({"repo": REPO, "threads": {"31": "text"}}),
    ],
)
def test_cli_context_with_an_unusable_threads_file_exits_seven(
    monkeypatch, tmp_path, content, assert_exit_cause
):
    root = two_files_one_dead_reference_each(tmp_path / "repo")
    threads = tmp_path / "threads.json"
    threads.write_text(content, encoding="utf-8")
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    client = FakeRepo().client()
    monkeypatch.setattr(consolidation_gate, "GitHubClient", lambda token: client)
    args = [
        "context",
        "--repo",
        REPO,
        "--root",
        str(root),
        "--file",
        "AGENTS.md",
        "--since",
        FLOOR.isoformat(),
        "--threads",
        str(threads),
        "--output",
        str(tmp_path / "context.md"),
    ]
    code = consolidation_gate.main(args)
    _, stderr = assert_exit_cause(code, consolidation_gate.EXIT_BAD_THREADS)
    assert "--threads file" in stderr
    assert not (tmp_path / "context.md").exists()
