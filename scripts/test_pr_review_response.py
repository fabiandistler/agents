"""Tests for scripts/pr_review_response.py: the fail-safe model response parser."""

from __future__ import annotations

import pr_review_response
import pytest
from pr_context_testkit import make_context

CONTEXT = make_context()


def test_response_tolerates_missing_end_and_star_bullets() -> None:
    response = (
        "RISK: low\n"
        "VERDICT: pass\n"
        "SUMMARY: Fine.\n"
        "\n"
        "FINDINGS:\n"
        "\n"
        "* docs/review.md:3 [info] No issues | fix: none\n"
        "\n"
    )
    artifact = pr_review_response.parse_response(response, CONTEXT)
    assert artifact["status"] == "ok"
    assert artifact["risk"] == "low"
    assert artifact["verdict"] == "pass"
    assert artifact["summary"] == "Fine."
    assert artifact["findings"] == [
        {
            "path": "docs/review.md",
            "line": 3,
            "severity": "info",
            "message": "No issues",
            "suggestion": "none",
        }
    ]


def test_finding_without_a_parseable_line_gets_null() -> None:
    response = (
        "RISK: low\n"
        "VERDICT: concerns\n"
        "SUMMARY: Something to say.\n"
        "FINDINGS:\n"
        "- docs/review.md [info] No line number | fix: Pick one\n"
        "END\n"
    )
    artifact = pr_review_response.parse_response(response, CONTEXT)
    assert artifact["findings"][0]["line"] is None
    assert artifact["findings"][0]["path"] == "docs/review.md"


@pytest.mark.parametrize(
    ("finding", "path", "line"),
    [
        ("- .chezmoiignore:24 [warning] msg", ".chezmoiignore", 24),
        ("- **.github/workflows/x.yml:3** [info] msg", ".github/workflows/x.yml", 3),
        ("- `.pre-commit-config.yaml:7` [info] msg", ".pre-commit-config.yaml", 7),
        ("- ./src/a.py:1 [info] msg", "src/a.py", 1),
        ("- `src/a.py`: [info] msg", "src/a.py", None),
        ("- /etc/hosts:2 [info] msg", "/etc/hosts", 2),
    ],
)
def test_finding_path_keeps_its_leading_dot_and_line(finding: str, path: str, line) -> None:
    response = f"RISK: low\nVERDICT: concerns\nSUMMARY: s.\nFINDINGS:\n{finding}\nEND\n"
    artifact = pr_review_response.parse_response(response, CONTEXT)
    assert (artifact["findings"][0]["path"], artifact["findings"][0]["line"]) == (path, line)


@pytest.mark.parametrize(
    "findings",
    [
        "FINDINGS: none\nEND\n",
        "**Findings:** `None`.",
        "FINDINGS:\nnone\nEND\n",
        "FINDINGS:\n\n- **None.**\n\nEND\n",
    ],
)
def test_a_passing_answer_that_says_none_has_no_findings(findings: str) -> None:
    response = f"RISK: medium\nVERDICT: pass\nSUMMARY: Reads well.\n{findings}"
    artifact = pr_review_response.parse_response(response, CONTEXT)
    read = [artifact[field] for field in ("risk", "verdict", "summary", "findings", "raw")]
    assert read == ["medium", "pass", "Reads well.", [], None]


@pytest.mark.parametrize(
    ("said", "severity", "verdict"),
    [
        ("pass", "info", "pass"),
        ("pass", "warning", "concerns"),
        ("pass", "blocker", "block"),
        ("concerns", "blocker", "block"),
        # The model can hold more against a change than one finding says.
        ("concerns", "info", "concerns"),
        ("block", "warning", "block"),
    ],
)
def test_a_fault_raises_the_verdict_and_nothing_lowers_it(said, severity, verdict) -> None:
    response = (
        f"RISK: low\nVERDICT: {said}\nSUMMARY: Fine.\n"
        f"FINDINGS:\n- docs/x.md:1 [info] Wording\n- docs/x.md:2 [{severity}] Off\nEND\n"
    )
    assert pr_review_response.parse_response(response, CONTEXT)["verdict"] == verdict


@pytest.mark.parametrize("none", ["FINDINGS: none", "FINDINGS:\nnone", "FINDINGS:\n- none"])
def test_an_answer_that_says_none_and_lists_a_finding_is_read_by_the_finding(none: str) -> None:
    listed = "- src/a.py:3 [warning] Off by one."
    response = f"RISK: low\nVERDICT: concerns\nSUMMARY: s.\n{none}\n{listed}\nEND\n"
    artifact = pr_review_response.parse_response(response, CONTEXT)
    assert [finding["message"] for finding in artifact["findings"]] == ["Off by one."]


LOW_QUALITY_RESPONSES = [
    "VERDICT: pass\nSUMMARY: Fine.\nFINDINGS:\n- docs/x.md:1 [info] ok | fix: none\nEND\n",
    "RISK: low\nSUMMARY: Fine.\nFINDINGS:\n- docs/x.md:1 [info] ok | fix: none\nEND\n",
    "RISK: low\nVERDICT: pass\nFINDINGS:\n- docs/x.md:1 [info] ok | fix: none\nEND\n",
    (
        "RISK: severe\nVERDICT: pass\nSUMMARY: Fine.\n"
        "FINDINGS:\n- docs/x.md:1 [info] ok | fix: none\nEND\n"
    ),
    (
        "RISK: low\nVERDICT: maybe\nSUMMARY: Fine.\n"
        "FINDINGS:\n- docs/x.md:1 [info] ok | fix: none\nEND\n"
    ),
    "RISK: low\nVERDICT: pass\nSUMMARY: Fine.\nEND\n",
    "RISK: low\nVERDICT: pass\nSUMMARY: Fine.\nFINDINGS:\n\nEND\n",
    "Not a review at all.",
    (
        "RISK: low\nVERDICT: pass\nSUMMARY: Fine.\n"
        "FINDINGS:\n- docs/x.md:1 [minor] ok | fix: none\nEND\n"
    ),
    # `none` counts only beside `pass`, as the last word of the answer, with no finding before it.
    "RISK: low\nVERDICT: concerns\nSUMMARY: Fine.\nFINDINGS: none\nEND\n",
    "RISK: low\nVERDICT: block\nSUMMARY: Fine.\nFINDINGS:\n- none\nEND\n",
    "RISK: low\nVERDICT: pass\nSUMMARY: Fine.\nFINDINGS: none of them blocks\nEND\n",
    "RISK: low\nVERDICT: pass\nSUMMARY: Fine.\nFINDINGS: none\n- docs/x.md:1 (blocker) Off\nEND\n",
    "RISK: low\nVERDICT: pass\nSUMMARY: Fine.\n- docs/x.md:1 [blocker] Off\nFINDINGS: none\nEND\n",
    "RISK: low\nVERDICT: pass\nSUMMARY: Fine.\nFINDINGS: none\nEND\n- docs/x.md:1 [blocker] Off\n",
    "RISK: low\nVERDICT: pass\nSUMMARY: Fine.\nFINDINGS: none\nEND\n1. docs/x.md:1 [blocker] Off\n",
    "RISK: low\nVERDICT: pass\nSUMMARY: Fine.\nFINDINGS: none\nEND\nThe token is logged.\n",
]


def test_low_quality_response_is_concerns_high_with_raw() -> None:
    for response in LOW_QUALITY_RESPONSES:
        artifact = pr_review_response.parse_response(response, CONTEXT)
        assert artifact["status"] == "ok", response
        assert artifact["risk"] == "high", response
        assert artifact["verdict"] == "concerns", response
        assert artifact["raw"] == response, response
        assert artifact["findings"] == [], response
