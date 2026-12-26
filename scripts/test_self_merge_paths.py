"""Tests for the files that may merge without a click (scripts/self_merge_paths.py, ADR-0044)."""

from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path

import pytest
from new_smells_testkit import git
from pr_context import SELF_MERGE_PATHS_PATH
from pr_context_testkit import MISSING, file_edit, file_entry, make_context
from pr_risk import classify_pull_request
from self_merge_paths import HOLD, frees, held_files, may_merge_itself, patterns

REPO_ROOT = Path(__file__).resolve().parent.parent

LIST = """
# Texts, but no decision
docs/*

!docs/adr/*  # held although the line above frees it
README.md
"""


def test_a_path_is_free_when_a_line_frees_it_and_none_holds_it_in_any_order():
    for listed in (LIST, "\n".join(reversed(LIST.split("\n"))), LIST.replace("\n", "\r\n")):
        for path in ("docs/guide.md", "docs/deep/down/guide.py", "README.md"):
            assert frees(listed, path), path
        for path in ("docs/adr/0001-a.md", "scripts/pr_risk.py", "skills/README.md", "readme.md"):
            assert not frees(listed, path), path


# MISSING: the context of a run of an older pin.
@pytest.mark.parametrize(
    "listed", [MISSING, None, "", " \n", "# docs/*", "  # docs/*", "!README.md"]
)
def test_without_a_line_that_frees_nothing_is_free(listed):
    context = make_context(self_merge_paths_file=listed)

    assert held_files(context) == ["docs/guide.md"]
    assert not may_merge_itself(context)


def waiting(*files: dict, listed: str = "*", **context) -> list[str]:
    """What waits under a list that frees every path; only the skill `guarded` is protected."""
    fields = {"protected_skills_file": "guarded\n", "self_merge_paths_file": listed, **context}
    whole = make_context(files=list(files), **fields)
    held = held_files(whole)
    assert may_merge_itself(whole) == (not held)
    return held


def test_every_file_off_the_list_waits():
    files = [file_entry(path) for path in ("docs/a.md", "b.py", "docs/c.md", "d.py")]

    assert waiting(*files, listed="docs/*") == ["b.py", "d.py"]
    assert waiting(files[0], listed="docs/*") == []


WAIT_BY_PATH = """
.github/workflows/ci.yml .github/self-merge-paths.txt skills/README.md docs/evals/widget/SKILL.md
skills/guarded/notes.md skills/widget/scripts/run.py skills/widget/members/part/scripts/run.py
plugins/tools/skills/guarded/notes.md plugins/tools/skills/widget/scripts/run.py
plugins/tools/skills/widget plugins/tools/hooks/skills/run.py plugins/a/b/skills/c/scripts/run.py
"""


@pytest.mark.parametrize(
    "file",
    [
        *map(file_entry, WAIT_BY_PATH.split()),
        file_entry("skills/widget/SKILL.md", status="added"),
        file_entry("docs/old.md", status="removed"),
        file_entry("docs/new.md", status="renamed", renamed_from="docs/old.md"),
        file_entry("plugins/line\nbreak/skills/widget/scripts/run.py"),
        file_entry("docs/logo.png", binary=True),
    ],
)
def test_some_files_wait_whatever_the_list_says(file):
    assert waiting(file_entry("docs/guide.md"), file) == [file["path"]]


@pytest.mark.parametrize("place", ["skills/widget", "plugins/tools/skills/widget"])
def test_a_skill_text_is_free_while_the_protected_list_is_readable(place):
    text = file_entry(f"{place}/references/notes.md", status="added", additions=2000)

    assert waiting(text) == []
    assert waiting(text, protected_skills_file=None) == [text["path"]]


BASE = "---\nname: widget\ndescription: Does it.\n---\n\nBody.\n"


@pytest.mark.parametrize("place", ["skills/widget", "plugins/tools/skills/widget"])
@pytest.mark.parametrize(("old", "new", "free"), [("Body", "Text", True), ("Does", "Did", False)])
def test_a_skill_md_is_free_while_its_frontmatter_stays(place, old, new, free):
    path = f"{place}/SKILL.md"
    entry, diff = file_edit(path, BASE, BASE.replace(old, new))

    assert (waiting(entry, diff=diff, base_files={path: BASE}) == []) == free


@pytest.mark.parametrize(
    "header", ["new file mode 120000\nindex 0000000..1de5659", "index 1de5659..3a1c2b4 120000"]
)
def test_a_symbolic_link_holds_the_whole_pull_request(header):
    names = "--- a/docs/a.md\n+++ b/docs/a.md"
    link = f"diff --git a/docs/a.md b/docs/a.md\n{header}\n{names}\n@@ -1 +1 @@\n-b.md\n+c.md\n"
    files = [file_entry("docs/a.md"), file_entry("docs/other.md")]

    assert waiting(*files, diff=link) == ["docs/a.md", "docs/other.md"]
    assert waiting(*files, diff=link.replace("120000", "100644")) == []


# A symbolic link or a new command could stand in the part that is missing.
@pytest.mark.parametrize("status", ["truncated", "unavailable"])
def test_a_diff_that_was_cut_holds_the_whole_pull_request(status):
    assert waiting(file_entry("docs/a.md"), diff_status=status) == ["docs/a.md"]


@pytest.mark.parametrize("command", ["Now: !`git status`", "```!"])
def test_a_command_that_a_skill_runs_while_it_loads_holds_it(command):
    without, with_it = "Old.\n", f"Old.\n{command}\n"
    for path in ("skills/widget/notes.md", "plugins/tools/skills/widget/notes.md"):
        entry, diff = file_edit(path, without, with_it)
        assert waiting(entry, diff=diff) == [path]
        entry, diff = file_edit(path, with_it, without)
        assert waiting(entry, diff=diff) == []

    entry, diff = file_edit("docs/a.md", without, with_it)
    assert waiting(entry, diff=diff) == []


# --- This repository's own list -----------------------------------------------

OWN_LIST = (REPO_ROOT / SELF_MERGE_PATHS_PATH).read_text(encoding="utf-8")
TRACKED = git(REPO_ROOT, "ls-files", "-z").split("\0")[:-1]


def test_every_line_of_the_list_still_matches_a_tracked_file():
    # A line that starts with `*` holds a kind of file that may come, such as CLAUDE.md, and so
    # does one that reaches below any folder, such as a conftest.py in a new one.
    named = [line.removeprefix(HOLD) for line in patterns(OWN_LIST)]
    paths = [name for name in named if not name.startswith("*") and "*/" not in name]
    assert [p for p in paths if not any(fnmatchcase(path, p) for path in TRACKED)] == []


def test_the_list_frees_no_reach_path_and_none_that_a_risk_rule_calls_high():
    for path in (path for path in TRACKED if frees(OWN_LIST, path)):
        decision = classify_pull_request(make_context(files=[file_entry(path)]))
        # `unknown` is no rule: pr_risk does not know the path, and the list names it.
        by_rule = not decision["reasons"][0].startswith("unknown: ")
        assert not decision["reach"] and not (decision["risk"] == "high" and by_rule), path


def test_a_line_frees_a_kind_of_file_never_a_whole_folder():
    # Below a free folder a new script would be free too.
    assert [line for line in patterns(OWN_LIST) if line[0] != HOLD and line.endswith("*")] == []


def test_the_test_of_a_guard_waits():
    for path in (
        "scripts/test_secret_read_guard.py",
        "scripts/test_check_secret_argv.py",
        "scripts/test_default_branch_push_guard.py",
        "scripts/test_agent_run_settings.py",
        "scripts/test_task_allowlist_workflow.py",
        "scripts/test_check_protected_skills.py",
        "scripts/test_workflow_action_pins.py",
        "test/install_guards.bats",
    ):
        assert not frees(OWN_LIST, path), path


def test_the_pages_an_agent_follows_for_a_skill_wait():
    # AGENTS.md sends every agent that adds or changes a skill to these two.
    for path in ("docs/contributing.md", "docs/skill-conventions.md"):
        assert not frees(OWN_LIST, path), path


def test_a_new_file_waits_unless_it_is_a_text_or_a_test():
    for path in ("scripts/test_review_retry.py", "maintenance/runs/2026-12-19-deps-audit.md"):
        assert frees(OWN_LIST, path), path
    for path in (
        "docs/CLAUDE.local.md",
        "skills/x/GEMINI.md",
        "docs/.claude/commands/x.md",
        "conftest.py",
        "docs/evals/shared/gh-stub.sh",
        "scripts/fixtures/stub.py",
        "scripts/test_new/conftest.py",
        "scripts/test_new/test_x.py",
        "scripts/new/helper_testkit.py",
        "skills/x/scripts",
        "skills/x/run.py",
        "skills/x/.mcp.json",
        "skills/x/hooks/hooks.json",
        "skills/x/agents/openai.yaml",
        "plugins/workflow/skills/x",
        "plugins/workflow/agents/skills/x/helper.md",
    ):
        assert not frees(OWN_LIST, path), path
