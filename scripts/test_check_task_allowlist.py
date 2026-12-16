"""Tests for the task allowlist check (scripts/check_task_allowlist.py).

The table drives ``allowlist_violations`` with a head branch, changed paths and
an editable-path list; the CLI cases run ``main`` against a real git repository
under tmp_path.
"""

import subprocess

import check_task_allowlist
import pytest

SNAPSHOT = "scripts/fixtures/pr_review_request/system.txt"
RETRO = ("scripts/pr_review_prompt.md", SNAPSHOT, "docs/agents/", "AGENTS.md")
CONSOLIDATION = (*RETRO, "CLAUDE.md", "skills/*.md")

CASES = [
    # (branch, changed, editable, vendored, protected, expected violations)
    ("agent/retro-12", ["AGENTS.md", "docs/agents/retro.md"], RETRO, (), (), []),
    ("agent/retro-12", ["AGENTS.md", "scripts/pr_risk.py"], RETRO, (), (), ["scripts/pr_risk.py"]),
    # A file entry names that file only: the snapshot passes, its siblings do not.
    ("agent/retro-12", ["scripts/pr_review_prompt.md", SNAPSHOT], RETRO, (), (), []),
    (
        "agent/retro-12",
        ["scripts/fixtures/pr_review_request/payload.txt", "scripts/fixtures/x.txt"],
        RETRO,
        (),
        (),
        ["scripts/fixtures/pr_review_request/payload.txt", "scripts/fixtures/x.txt"],
    ),
    # A dot-path component never passes, even when the list names it.
    (
        "agent/consolidation-2026-12-06",
        ["docs/agents/.notes.md"],
        CONSOLIDATION,
        (),
        (),
        ["docs/agents/.notes.md"],
    ),
    (
        "agent/consolidation-2026-12-06",
        [".github/workflows/ci.yml"],
        (*CONSOLIDATION, ".github/"),
        (),
        (),
        [".github/workflows/ci.yml"],
    ),
    (
        "agent/retro-12",
        [".claude/settings.json", ".gitattributes"],
        (*RETRO, ".claude/", ".gitattributes"),
        (),
        (),
        [".claude/settings.json", ".gitattributes"],
    ),
    (
        "agent/retro-12",
        ["docs/agents/../../scripts/x.py"],
        RETRO,
        (),
        (),
        ["docs/agents/../../scripts/x.py"],
    ),
    # A vendored path never passes, even inside a listed directory.
    (
        "agent/retro-12",
        ["docs/agents/upstream.md", "AGENTS.md"],
        RETRO,
        ("docs/agents/upstream.md",),
        (),
        ["docs/agents/upstream.md"],
    ),
    (
        "agent/consolidation-2026-12-06",
        ["vendor/repo-maintenance/README.md"],
        (*CONSOLIDATION, "vendor/"),
        ("vendor/repo-maintenance/README.md",),
        (),
        ["vendor/repo-maintenance/README.md"],
    ),
    # Skill Markdown passes unless the skill is protected; other skill files never do.
    (
        "agent/consolidation-2026-12-06",
        ["skills/tdd/SKILL.md", "skills/tdd/references/a.md"],
        CONSOLIDATION,
        (),
        ("tldr",),
        [],
    ),
    (
        "agent/consolidation-2026-12-06",
        ["skills/tldr/SKILL.md", "skills/tdd/SKILL.md"],
        CONSOLIDATION,
        (),
        ("tldr",),
        ["skills/tldr/SKILL.md"],
    ),
    (
        "agent/consolidation-2026-12-06",
        ["skills/tldr/SKILL.md"],
        (*CONSOLIDATION, "skills/"),
        (),
        ("tldr",),
        ["skills/tldr/SKILL.md"],
    ),
    (
        "agent/consolidation-2026-12-06",
        ["skills/tdd/scripts/run.py", "skills/tdd/SKILL.md.bak"],
        CONSOLIDATION,
        (),
        (),
        ["skills/tdd/scripts/run.py", "skills/tdd/SKILL.md.bak"],
    ),
    ("agent/retro-12", ["skills/tdd/SKILL.md"], RETRO, (), (), ["skills/tdd/SKILL.md"]),
    # `dir/*.md` is every Markdown file below dir/, at any depth, as the gate reads
    # `dir/`: `*` crosses `/`. Nothing else below dir/ passes.
    (
        "agent/consolidation-2026-12-06",
        ["docs/agents/retro.md", "docs/agents/sub/notes.md"],
        ("docs/agents/*.md",),
        (),
        (),
        [],
    ),
    (
        "agent/consolidation-2026-12-06",
        ["docs/agents/diagram.svg", "docs/agents/retro.md.orig", "docs/agentsx.md"],
        ("docs/agents/*.md",),
        (),
        (),
        ["docs/agents/diagram.svg", "docs/agents/retro.md.orig", "docs/agentsx.md"],
    ),
]


@pytest.mark.parametrize("case", CASES)
def test_violations(case):
    _branch, changed, editable, vendored, protected, expected = case

    found = check_task_allowlist.allowlist_violations(
        changed,
        editable,
        vendored=frozenset(vendored),
        protected_skills=frozenset(protected),
    )

    assert found == expected


SPREAD_CASES = [
    # (branch, paths within the list, expected: the files or skills when more than one)
    ("agent/consolidation-2026-12-06", ["AGENTS.md"], []),
    ("agent/consolidation-2026-12-06", [], []),
    (
        "agent/consolidation-2026-12-06",
        ["docs/agents/retro.md", "AGENTS.md"],
        ["AGENTS.md", "docs/agents/retro.md"],
    ),
    # One skill is one unit, whichever of its files change.
    (
        "agent/consolidation-2026-12-06",
        ["skills/tdd/SKILL.md", "skills/tdd/references/mocking.md"],
        [],
    ),
    (
        "agent/consolidation-2026-12-06",
        ["skills/tdd/SKILL.md", "skills/tldr/SKILL.md"],
        ["skills/tdd/", "skills/tldr/"],
    ),
    (
        "agent/consolidation-2026-12-06",
        ["skills/tdd/SKILL.md", "AGENTS.md"],
        ["AGENTS.md", "skills/tdd/"],
    ),
    # A Markdown file directly in skills/ is no skill: it counts as itself.
    (
        "agent/consolidation-2026-12-06",
        ["skills/README.md", "skills/tdd/SKILL.md"],
        ["skills/README.md", "skills/tdd/"],
    ),
    # A rename inside docs/agents/ is two files.
    (
        "agent/consolidation-2026-12-06",
        ["docs/agents/a.md", "docs/agents/b.md"],
        ["docs/agents/a.md", "docs/agents/b.md"],
    ),
    # Retro may change several files; the rule is Consolidation's.
    ("agent/retro-12", ["AGENTS.md", "docs/agents/retro.md"], []),
]


@pytest.mark.parametrize("case", SPREAD_CASES)
def test_a_consolidation_diff_touches_one_instruction_file_or_one_skill(case):
    branch, within, expected = case

    assert check_task_allowlist.spread_violation(branch, within) == expected


def git(root, *args):
    subprocess.run(  # noqa: S603 -- fixed argv from this test, no shell.
        ["git", "-C", str(root), *args],  # noqa: S607 -- Git resolves from PATH.
        check=True,
        capture_output=True,
        text=True,
    )


def write(root, path, text="x\n"):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    """A repository whose base commit holds the lists; the test commits the PR's change on top."""
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "--quiet", "--initial-branch=main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    write(root, "AGENTS.md")
    write(root, ".gitattributes", "vendor/** linguist-vendored\n")
    write(root, ".github/protected-skills.txt", "tldr\n")
    write(root, "skills/tldr/SKILL.md")
    git(root, "add", "-A")
    git(root, "commit", "--quiet", "-m", "base")
    git(root, "tag", "base")
    (tmp_path / "editable.txt").write_text(
        "AGENTS.md\ndocs/agents/\nskills/*.md\n\n", encoding="utf-8"
    )
    return root


def run_check(root, branch="agent/consolidation-2026-12-06"):
    return check_task_allowlist.main(
        [
            "--root",
            str(root),
            "--branch",
            branch,
            "--base",
            "base",
            *lists(root.parent / "editable.txt"),
        ]
    )


def lists(file, other=None):
    """The two list flags: ``file`` for both tasks unless ``other`` names Retro's."""
    return ["--retro-editable", str(other or file), "--consolidation-editable", str(file)]


def commit(root, *paths):
    for path in paths:
        write(root, path, "changed\n")
    git(root, "add", "-A")
    git(root, "commit", "--quiet", "-m", "change")


def test_cli_names_each_path_outside_the_list(repo, assert_exit_cause):
    commit(repo, "AGENTS.md", "scripts/x.py", "vendor/up/README.md")

    _, err = assert_exit_cause(run_check(repo), 1)

    assert "scripts/x.py" in err
    assert "vendor/up/README.md" in err
    assert "AGENTS.md" not in err


def test_cli_passes_a_diff_within_the_list(repo, capsys):
    commit(repo, "skills/tdd/SKILL.md", "skills/tdd/references/a.md")

    assert run_check(repo) == 0
    assert "2 changed paths" in capsys.readouterr().out


def test_cli_fails_a_consolidation_diff_over_two_instruction_files(repo, assert_exit_cause):
    commit(repo, "AGENTS.md", "docs/agents/retro.md", "skills/tdd/SKILL.md")

    _, err = assert_exit_cause(run_check(repo), 1)

    assert "one instruction file or one skill" in err
    assert "  AGENTS.md\n  docs/agents/retro.md\n  skills/tdd/\n" in err


def test_cli_lets_a_retro_diff_change_several_files(repo, capsys):
    commit(repo, "AGENTS.md", "docs/agents/retro.md", "skills/tdd/SKILL.md")

    assert run_check(repo, "agent/retro-3") == 0
    assert "3 changed paths" in capsys.readouterr().out


def test_cli_reads_vendored_marks_from_gitattributes(repo, assert_exit_cause):
    (repo.parent / "editable.txt").write_text("vendor/\n", encoding="utf-8")
    commit(repo, "vendor/up/README.md")

    _, err = assert_exit_cause(run_check(repo, "agent/retro-3"), 1)

    assert "vendor/up/README.md" in err


def test_cli_reads_the_protected_list(repo, assert_exit_cause):
    commit(repo, "skills/tldr/SKILL.md")

    _, err = assert_exit_cause(run_check(repo), 1)

    assert "skills/tldr/SKILL.md" in err


def test_an_unreadable_protected_list_protects_every_skill(repo, assert_exit_cause):
    write(repo, ".github/protected-skills.txt", "Not A Name\n")
    git(repo, "commit", "--quiet", "-am", "break list", "--amend")
    git(repo, "tag", "-f", "base")
    commit(repo, "skills/tdd/SKILL.md")

    _, err = assert_exit_cause(run_check(repo), 1)

    assert "skills/tdd/SKILL.md" in err


def test_a_rename_counts_its_old_path(repo, assert_exit_cause):
    (repo / "docs" / "agents").mkdir(parents=True)
    git(repo, "mv", "skills/tldr/SKILL.md", "docs/agents/tldr.md")
    git(repo, "commit", "--quiet", "-m", "move")

    _, err = assert_exit_cause(run_check(repo), 1)

    assert "skills/tldr/SKILL.md" in err


@pytest.mark.parametrize(
    "branch", ["agent/issue-9", "main", "agent/retro", "feature/agent/retro-1"]
)
def test_cli_skips_other_branches_without_reading_git(tmp_path, capsys, branch):
    code = check_task_allowlist.main(
        [
            "--root",
            str(tmp_path / "missing"),
            "--branch",
            branch,
            "--base",
            "x",
            *lists(tmp_path / "missing.txt"),
        ]
    )

    assert code == 0
    assert "not checked" in capsys.readouterr().out


@pytest.mark.parametrize(
    "args",
    [
        # A flag a later workflow adds; the script runs from the base commit.
        [
            "--branch",
            "agent/issue-9",
            "--base",
            "x",
            "--retro-editable",
            "r.txt",
            "--consolidation-editable",
            "c.txt",
            "--fix-editable",
            "f.txt",
        ],
        # A flag a later workflow renames, and so drops its old form.
        ["--branch", "agent/issue-9", "--base", "x", "--retro-paths", "r.txt"],
        # A new flag without a value, ahead of --branch.
        ["--dry-run", "--branch", "agent/issue-9"],
    ],
)
def test_other_branches_pass_whatever_their_other_flags(args, capsys):
    """factory-task-allowlist.yml runs the base commit's script with the PR's own flags."""
    assert check_task_allowlist.main(args) == 0
    assert "agent/issue-9 is no Retro or Consolidation branch" in capsys.readouterr().out


def test_an_unknown_base_is_a_git_error(repo, assert_exit_cause):
    run = check_task_allowlist.main(
        [
            "--root",
            str(repo),
            "--branch",
            "agent/retro-1",
            "--base",
            "nope",
            *lists(repo.parent / "editable.txt"),
        ]
    )

    assert_exit_cause(run, 3)


def test_an_empty_list_is_an_error(repo, assert_exit_cause):
    (repo.parent / "editable.txt").write_text("\n", encoding="utf-8")

    _, err = assert_exit_cause(run_check(repo), 3)

    assert "names no path" in err


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--branch", "agent/retro-1"],
        ["--bogus", "x"],
        ["--branch"],
        ["--branch", "agent/retro-1", "--base", "x", "--retro-editable", "r.txt"],
        # A task branch keeps strict usage: an added or renamed flag fails it.
        [
            "--branch",
            "agent/consolidation-1",
            "--base",
            "x",
            "--retro-editable",
            "r.txt",
            "--consolidation-editable",
            "c.txt",
            "--fix-editable",
            "f.txt",
        ],
        ["--retro-paths", "r.txt", "--branch", "agent/retro-1", "--base", "x"],
    ],
)
def test_usage_errors(args, assert_exit_cause):
    assert_exit_cause(check_task_allowlist.main(args), 2)


def test_each_task_is_checked_against_its_own_list(repo, assert_exit_cause):
    retro = repo.parent / "retro.txt"
    retro.write_text("docs/agents/\n", encoding="utf-8")
    commit(repo, "AGENTS.md")
    consolidation = [*lists(repo.parent / "editable.txt", other=retro)]
    args = ["--root", str(repo), "--base", "base", *consolidation]

    assert check_task_allowlist.main(["--branch", "agent/consolidation-1", *args]) == 0
    _, err = assert_exit_cause(check_task_allowlist.main(["--branch", "agent/retro-1", *args]), 1)
    assert "AGENTS.md" in err
