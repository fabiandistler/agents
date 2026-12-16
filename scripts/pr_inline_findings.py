"""Map parsed findings to the head side of the fresh pull request diff."""

from __future__ import annotations

from pr_comment import finding_body
from pr_risk_skills import diff_sections, head_lines


def place_findings(context: dict, review: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """Return inline payloads, placed findings and findings without a location."""
    findings = review.get("findings") or []
    if not findings or review["status"] != "ok" or review["head_sha"] != context["head_sha"]:
        return [], [], findings
    sections = diff_sections(context["diff"])
    positions = {
        file["path"]: head_lines(sections[file["path"]] or [])
        for file in context["files"]
        if not file["binary"] and file["path"] in sections
    }
    inline, placed, unplaced = [], [], []
    for finding in findings:
        path, line = finding.get("path"), finding.get("line")
        if isinstance(path, str) and type(line) is int and line in positions.get(path, ()):
            placed.append(finding)
            inline.append({"path": path, "line": line, "body": finding_body(finding)})
        else:
            unplaced.append(finding)
    return inline, placed, unplaced
