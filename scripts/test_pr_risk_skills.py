"""Small edits to unprotected skills (ADR-0025): scripts/pr_risk_skills.py.

The seam is ``pr_risk.classify_pull_request(context)``; the diffs are real
unified diffs built with difflib from a base and a new text, in the layout
GitHub serves. ``parse_protected_skills`` and the diff parsing get a few direct
cases for inputs a fetched context does not produce.
"""

from __future__ import annotations

import difflib
import re

import pr_risk
import pr_risk_skills
import pytest
from pr_context_testkit import file_entry, make_context

PROTECTED = (
    "# protected\ndocumentation\nhtml-artifacts\nproblem-first-explanation\n"
    "refactoring\ntldr\nwas\n"
)
BASE_SKILL = (
    "---\nname: foo\ndescription: >-\n  Does foo. Use when foo.\ncategory: workflow\n---\n"
    "\n# Foo\n\nFirst line.\nSecond line.\nThird line.\nFourth line.\n"
)
# The frontmatter ends on line 6; the body starts with the blank line 7.
BODY_EDIT = BASE_SKILL.replace("Third line.", "Third line, clearer.")
NOT_APPLIED = "small-skill-edit: not applied, "


def edit(path: str, base: str, new: str) -> tuple[dict, str]:
    """The file entry and the GitHub-style diff section of one modified file."""
    lines = list(
        difflib.unified_diff(
            base.split("\n"), new.split("\n"), f"a/{path}", f"b/{path}", lineterm=""
        )
    )
    body = [line for line in lines[2:] if not line.startswith("@@")]
    entry = file_entry(
        path,
        additions=sum(line.startswith("+") for line in body),
        deletions=sum(line.startswith("-") for line in body),
    )
    header = f"diff --git a/{path} b/{path}\nindex 1111111..2222222 100644\n"
    return entry, header + "\n".join(lines) + "\n"


def skill_context(
    path: str = "skills/foo/SKILL.md", new: str = BODY_EDIT, base: str = BASE_SKILL, **overrides
) -> dict:
    entry, diff = edit(path, base, new)
    fields = {
        "files": [entry],
        "diff": diff,
        "base_files": {path: base},
        "protected_skills_file": PROTECTED,
    }
    return make_context(**{**fields, **overrides})


def classify(context: dict) -> dict:
    return pr_risk.classify_pull_request(context)


# --- Low ---------------------------------------------------------------------


def test_small_body_edit_of_an_unprotected_skill_is_low_and_auto_merge_eligible():
    decision = classify(skill_context())

    assert decision["risk"] == "low"
    assert decision["auto_merge_eligible"] is True
    assert decision["reasons"] == ["small-skill-edit: skills/foo/SKILL.md"]


@pytest.mark.parametrize(
    "new",
    [
        BASE_SKILL.replace("\n# Foo\n", "\nAdded right after the fence.\n# Foo\n"),
        BASE_SKILL + "Appended line.\n",
        BASE_SKILL.removesuffix("\n"),
    ],
    ids=["after-fence", "appended", "no-newline-at-end"],
)
def test_body_edits_next_to_the_fence_or_at_the_end_are_low(new):
    assert classify(skill_context(new=new))["risk"] == "low"


def test_reference_page_needs_no_frontmatter_check():
    path = "skills/foo/references/guide.md"
    context = skill_context(path, base="# Guide\n\nOld.\n", new="# Guide\n\nNew.\n")
    context["base_files"] = {}

    assert classify(context)["risk"] == "low"


def test_router_members_are_their_own_skills():
    assert classify(skill_context("skills/improve-codebase/SKILL.md"))["risk"] == "low"


def test_mixed_with_low_docs_stays_low():
    context = skill_context()
    context["files"].append(file_entry("docs/guide.md", additions=2))

    decision = classify(context)

    assert decision["risk"] == "low"
    assert decision["reasons"] == ["small-skill-edit: skills/foo/SKILL.md", "docs: docs/guide.md"]


# --- Medium ------------------------------------------------------------------


@pytest.mark.parametrize("skill", ["tldr", "refactoring", "documentation"])
def test_the_same_edit_in_a_protected_skill_is_medium(skill):
    decision = classify(skill_context(f"skills/{skill}/SKILL.md"))

    assert decision["risk"] == "medium"
    assert decision["auto_merge_eligible"] is False
    assert f"{NOT_APPLIED}skill {skill} is protected" in decision["reasons"]


@pytest.mark.parametrize(("lines", "risk"), [(20, "low"), (21, "medium")])
def test_the_whole_pull_request_may_change_at_most_20_lines(lines, risk):
    context = skill_context()
    context["files"].append(file_entry("docs/guide.md", additions=lines - 2))

    decision = classify(context)

    assert decision["counts"]["changed_lines"] == lines
    assert decision["risk"] == risk
    assert (f"{NOT_APPLIED}21 changed lines > 20" in decision["reasons"]) is (risk == "medium")


@pytest.mark.parametrize(
    "new",
    [
        BASE_SKILL.replace("Does foo.", "Does foo and bar."),
        BASE_SKILL.replace("name: foo", "name: foo2"),
        BASE_SKILL.replace("category: workflow", "category: other"),
        BASE_SKILL.replace("category: workflow\n", "category: workflow\nactivation: command\n"),
        BASE_SKILL.replace("---\n\n# Foo", "----\n\n# Foo", 1),
        "Intro.\n" + BASE_SKILL,
    ],
    ids=["description", "name", "other-field", "new-field", "closing-fence", "before-fence"],
)
def test_any_frontmatter_change_is_medium(new):
    decision = classify(skill_context(new=new))

    assert decision["risk"] == "medium"
    assert f"{NOT_APPLIED}frontmatter may change in skills/foo/SKILL.md" in decision["reasons"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"base_files": {}},
        {"diff": ""},
        {"diff": "diff --git a/skills/foo/SKILL.md b/skills/foo/SKILL.md\n"},
    ],
    ids=["no-base-content", "no-diff-section", "no-hunks"],
)
def test_a_skill_md_whose_frontmatter_cannot_be_checked_is_medium(overrides):
    assert classify(skill_context(**overrides))["risk"] == "medium"


def test_a_diff_against_another_base_is_no_proof():
    # The base gained a frontmatter line after the diff's base: line numbers differ.
    context = skill_context()
    context["base_files"] = {
        "skills/foo/SKILL.md": BASE_SKILL.replace("name: foo\n", "name: foo\nlicense: MIT\n")
    }

    assert classify(context)["risk"] == "medium"


def test_line_counts_that_disagree_with_the_diff_are_medium():
    context = skill_context()
    context["files"][0]["additions"] += 1

    assert classify(context)["risk"] == "medium"


def test_a_new_skill_md_is_medium():
    context = skill_context(new=BASE_SKILL, base="")
    context["files"][0]["status"] = "added"
    context["base_files"] = {}

    assert classify(context)["risk"] == "medium"


@pytest.mark.parametrize("status", ["truncated", "unavailable"])
def test_an_incomplete_diff_keeps_skills_medium_or_higher(status):
    decision = classify(skill_context(diff_status=status))

    assert decision["risk"] == ("medium" if status == "truncated" else "high")
    assert f"{NOT_APPLIED}the diff is not complete" in decision["reasons"]


@pytest.mark.parametrize(
    "listed", [None, "", "# only a comment\n", "Tldr\n", "tldr was\n", "skills/tldr\n"]
)
def test_a_missing_or_unparsable_list_protects_every_skill(listed):
    decision = classify(skill_context(protected_skills_file=listed))

    assert decision["risk"] == "medium"
    assert f"{NOT_APPLIED}the protected-skills list is unreadable" in decision["reasons"]


@pytest.mark.parametrize(
    ("path", "risk", "label"),
    [
        ("skills/foo/scripts/tool.py", "medium", "skills"),
        ("skills/foo/scripts/README.md", "medium", "skills"),
        ("skills/foo/evals.json", "medium", "skills"),
        ("skills/foo/AGENTS.md", "medium", "skills"),
        ("skills/foo/.claude/notes.md", "medium", "skills"),
    ],
)
def test_scripts_non_markdown_and_instruction_files_keep_their_risk(path, risk, label):
    decision = classify(make_context(files=[file_entry(path)], protected_skills_file=PROTECTED))

    assert decision["risk"] == risk
    assert decision["reasons"] == [f"{label}: {path}"]


def test_one_unqualified_skill_file_keeps_the_pull_request_medium():
    context = skill_context()
    context["files"].append(file_entry("skills/foo/evals.json"))

    decision = classify(context)

    assert decision["risk"] == "medium"
    assert "small-skill-edit: skills/foo/SKILL.md" in decision["reasons"]


@pytest.mark.parametrize(
    ("status", "risk", "reason"),
    [
        ("removed", "high", "critical-deletion: skills/foo/references/old.md"),
        ("renamed", "medium", "rename: skills/foo/references/old.md"),
    ],
)
def test_deletion_and_rename_escalations_still_apply(status, risk, reason):
    entry = file_entry("skills/foo/references/old.md", status=status, deletions=1)
    decision = classify(make_context(files=[entry], protected_skills_file=PROTECTED))

    assert decision["risk"] == risk
    assert reason in decision["reasons"]


def test_the_rule_never_lowers_a_high_path(monkeypatch):
    rule = (re.compile(r"^skills/foo/SKILL\.md$"), pr_risk.HIGH, "guarded")
    monkeypatch.setattr(pr_risk, "PATH_RULES", (*pr_risk.PATH_RULES, rule))

    decision = classify(skill_context())

    assert decision["risk"] == "high"
    assert decision["reasons"] == ["guarded: skills/foo/SKILL.md"]


def test_a_malformed_context_skips_the_rule():
    context = skill_context()
    context["protected_skills_file"] = 7

    decision = classify(context)

    assert decision["risk"] == "high"
    assert not any(reason.startswith("small-skill-edit") for reason in decision["reasons"])


# --- Parsing -----------------------------------------------------------------


def test_the_list_parses_comments_blank_lines_and_crlf():
    text = "# head\r\ntldr  # why\r\n\r\nwas\r\n"

    assert pr_risk_skills.parse_protected_skills(text) == frozenset({"tldr", "was"})


def test_a_path_shown_twice_in_the_diff_is_not_trusted():
    _, diff = edit("skills/foo/SKILL.md", BASE_SKILL, BODY_EDIT)

    assert pr_risk_skills.diff_sections(diff + diff) == {"skills/foo/SKILL.md": None}


@pytest.mark.parametrize(
    "section",
    [["@@ -1,2 +1,2 @@", " a"], ["@@ -1 +1 @@", " a", " b"], ["junk"], ["@@ -1 +1 @@", "?a"]],
    ids=["short", "long", "no-header", "bad-prefix"],
)
def test_hunks_whose_counts_do_not_add_up_do_not_parse(section):
    assert pr_risk_skills.hunk_lines(section) is None


def test_no_newline_markers_inside_and_after_a_hunk_are_skipped():
    section = ["@@ -1 +1 @@", "-old", "\\ No newline at end of file", "+new"]
    section.append("\\ No newline at end of file")

    assert pr_risk_skills.hunk_lines(section) == [("-", 1, "old"), ("+", 2, "new")]


def test_an_added_line_carries_the_old_line_it_precedes():
    lines = pr_risk_skills.hunk_lines(["@@ -3,2 +3,3 @@", " c", "+new", " d"])

    assert lines == [(" ", 3, "c"), ("+", 4, "new"), (" ", 4, "d")]
