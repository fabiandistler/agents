"""The Consolidation PR body format in docs/agents/consolidation.md passes the PR issue-link check.

A Consolidation pull request closes no issue (spec #1201). Its body must state
that with a `No issue` line, list one row per change with its file, evidence
type and link, and hold no closing keyword before an issue reference, or
GitHub closes that issue on merge.
"""

from __future__ import annotations

import re
from pathlib import Path

from check_pr_issue_links import closing_references, issue_link_errors

REPO = "fabiandistler/agents"
RUNBOOK = Path(__file__).resolve().parent.parent / "docs" / "agents" / "consolidation.md"
TEMPLATE = re.compile(
    r"<!-- consolidation-pr-body:start -->\n```markdown\n(.*?)```\n"
    r"<!-- consolidation-pr-body:end -->",
    re.DOTALL,
)
EVIDENCE_TYPES = re.compile(
    r"<!-- consolidation-evidence-types:start -->\n(.*?)<!-- consolidation-evidence-types:end -->",
    re.DOTALL,
)


def template() -> str:
    match = TEMPLATE.search(RUNBOOK.read_text(encoding="utf-8"))
    assert match, "docs/agents/consolidation.md lost its fenced PR body template"
    return match.group(1)


def filled_body() -> str:
    return (
        template()
        .replace("<file>", "docs/agents/retro.md")
        .replace("<file: what changed>", "docs/agents/retro.md: drop the step for scripts/gone.sh")
        .replace("<evidence type>", "dead reference")
        .replace(
            "<link to the evidence>",
            "https://github.com/fabiandistler/agents/blob/abc123/docs/agents/retro.md#L12",
        )
        .replace(
            "<text for the maintainer to apply to .github/workflows/>",
            "Quote the three tasks without numbers: the Fix task (#783), the Rework task (#782).",
        )
        .replace("<text for mattpocock/skills>", "None.")
    )


def test_template_opens_with_the_no_issue_line():
    first = template().splitlines()[0]
    assert re.fullmatch(r"No issue: .+\. Consolidation of `<file>`\.", first)


def test_template_has_one_row_per_change_with_file_evidence_type_and_link():
    body = template()
    assert "| Change | Evidence type | Evidence |" in body
    assert "| <file: what changed> | <evidence type> | <link to the evidence> |" in body
    assert "## Proposed workflow changes" in body
    assert "## Proposed upstream changes to vendored guidance" in body


def evidence_types() -> dict[str, str]:
    """Each evidence type's name and its entry's text."""
    match = EVIDENCE_TYPES.search(RUNBOOK.read_text(encoding="utf-8"))
    assert match, "docs/agents/consolidation.md lost its evidence-type list"
    entries = re.split(r"^(?=- \*\*)", match.group(1), flags=re.MULTILINE)
    named = (re.match(r"- \*\*([a-z ]+)\*\*(.*)", entry, re.DOTALL) for entry in entries)
    return {m.group(1): " ".join(m.group(2).split()) for m in named if m}


def test_the_evidence_types_are_a_closed_list():
    assert list(evidence_types()) == [
        "dead reference",
        "duplicate",
        "contradiction",
        "override pattern",
    ]


def test_a_duplicate_cites_the_other_location_and_a_contradiction_the_newer_decision():
    types = evidence_types()
    assert "the other location" in types["duplicate"]
    assert "the newer ADR or rule" in types["contradiction"]
    assert "only when the change cites a superseding ADR" in types["contradiction"]


def test_override_pattern_needs_three_linked_overrides():
    assert "at least three triage overrides" in evidence_types()["override pattern"]


def test_filled_body_passes_the_issue_link_check():
    body = filled_body()
    assert issue_link_errors(body, REPO, set(), default_base=True) == []
    assert closing_references(body, REPO) == set()


def test_check_would_catch_a_closing_keyword_in_a_consolidation_body():
    """Guards the test above: the check does see a keyword before a number."""
    body = filled_body() + "\n> The three tasks: Fixes #783.\n"
    assert closing_references(body, REPO) == {f"{REPO}#783"}
    assert issue_link_errors(body, REPO, set(), default_base=True)
