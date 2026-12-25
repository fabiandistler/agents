"""Parse a model review response into the review artifact, failing safe.

The parser accepts only the documented header block (see
``pr_review_prompt.md``). A response without the header, with an unknown
risk, verdict or severity, or without findings becomes `verdict: concerns`
and `risk: high` with the raw text retained. The artifact shape is shared
with ``pr_review.py``, which builds the skipped and unavailable artifacts.
``InputCoverage`` is the part of that shape that says what the model was not
shown; the request builder fills it and the sticky comment names it.

One answer without findings counts: `none` as its last word, beside
`VERDICT: pass`, parses to an empty list.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from pr_context import SEVERITIES, VERDICTS, check_context, describe_findings
from pr_risk import RISK_ORDER

SCHEMA_VERSION = 1

# The artifact statuses; the verdicts and severities a model may answer with
# come from pr_context.
REVIEW_STATUSES = ("ok", "unavailable", "skipped")

# Markdown emphasis and quotes a model wraps a value in, and the punctuation
# that can follow it. A path only loses the punctuation at its end: a leading
# "." belongs to a dotfile such as .github/.
_WRAPPER_CHARS = "*_`\"'"
_TRAILING_PUNCTUATION = ".,;:"

_LEAD = r"[ \t*_#>\-]*"
_VALUE_START = r"[ \t*_`\"']*"
_VALUE_END = r"[ \t*_`\"'.,;:]*"
_RISK_RE = re.compile(rf"(?im)^{_LEAD}RISK[ \t]*:{_VALUE_START}([A-Za-z]+)")
_VERDICT_RE = re.compile(rf"(?im)^{_LEAD}VERDICT[ \t]*:{_VALUE_START}([A-Za-z]+)")
_SUMMARY_RE = re.compile(rf"(?im)^{_LEAD}SUMMARY[ \t]*:[ \t]*(.*)$")
# The only value on the FINDINGS line itself is `none`; a list starts below it.
_FINDINGS_RE = re.compile(
    rf"(?im)^{_LEAD}FINDINGS[ \t]*:(?P<value>[ \t]*|{_VALUE_START}none{_VALUE_END})$"
)
_END_RE = re.compile(r"(?im)^[ \t]*END[ \t]*$")
_BULLET_RE = re.compile(r"^[ \t]*[-*][ \t]+(?P<body>.+)$")
_FINDING_RE = re.compile(
    r"^(?P<path>.*?)[ \t]*(?::(?P<line>\d+))?[*_`\"' \t]*:?[ \t]*"
    r"\[(?P<severity>[A-Za-z]+)\][ \t]*(?P<message>.*)$"
)
_FIX_RE = re.compile(r"\s*\|\s*fix\s*:\s*", re.IGNORECASE)


# The payload note and the sticky comment name at most this many files per list.
NAMED_PATHS_LIMIT = 20


def name_paths(paths: list[str] | tuple[str, ...], render: Callable[[str], str]) -> str:
    """``paths`` as a comma list of at most NAMED_PATHS_LIMIT, then how many more."""
    named = ", ".join(render(path) for path in paths[:NAMED_PATHS_LIMIT])
    rest = len(paths) - NAMED_PATHS_LIMIT
    return f"{named} and {rest} more" if rest > 0 else named


@dataclass(frozen=True)
class InputCoverage:
    """What of a pull request the review model was not shown.

    The review is partial only when a diff line was not seen: the diff was cut
    or unavailable, or hidden markup was removed from it. Base content is
    context, so files sent without it are named but leave the review complete.
    """

    diff_cut: bool = False
    diff_markup_removed: bool = False
    diff_last_full_file: str | None = None
    diff_files_not_in_full: tuple[str, ...] = ()
    base_content_missing: tuple[str, ...] = ()

    @property
    def partial(self) -> bool:
        return self.diff_cut or self.diff_markup_removed

    def omissions(self) -> dict:
        return {
            "diff_cut": self.diff_cut,
            "diff_markup_removed": self.diff_markup_removed,
            "diff_last_full_file": self.diff_last_full_file,
            "diff_files_not_in_full": list(self.diff_files_not_in_full),
            "base_content_missing": list(self.base_content_missing),
        }


COMPLETE_INPUT = InputCoverage()


class ContextError(ValueError):
    """The context JSON is missing required fields or has the wrong shape."""


def validate_context(context: object) -> None:
    """Raise ``ContextError`` naming every field the shared context check rejects."""
    findings = check_context(context)
    if findings:
        raise ContextError(describe_findings(findings))


def _header_value(pattern: re.Pattern[str], text: str) -> str | None:
    match = pattern.search(text)
    if match is None:
        return None
    return match.group(1).strip().strip(_WRAPPER_CHARS + _TRAILING_PUNCTUATION).lower()


def _parse_finding(body: str) -> dict | None:
    match = _FINDING_RE.match(body.strip())
    if match is None:
        return None
    path = match.group("path").strip().lstrip(_WRAPPER_CHARS)
    path = path.rstrip(_WRAPPER_CHARS + _TRAILING_PUNCTUATION).removeprefix("./")
    line = int(match.group("line")) if match.group("line") else None
    severity = match.group("severity").lower()
    message = match.group("message").strip()
    parts = _FIX_RE.split(message, maxsplit=1)
    return {
        "path": path,
        "line": line,
        "severity": severity,
        "message": parts[0].strip(),
        "suggestion": parts[1].strip() if len(parts) == 2 else "",
    }


def _parse_findings(block: str) -> list[dict]:
    findings: list[dict] = []
    for line in block.splitlines():
        if not line.strip():
            continue
        bullet = _BULLET_RE.match(line)
        if bullet:
            finding = _parse_finding(bullet.group("body"))
            if finding is not None:
                findings.append(finding)
                continue
        if findings:
            findings[-1]["message"] = f"{findings[-1]['message']} {line.strip()}".strip()
    return findings


def _says_none(rest: str) -> bool:
    """Whether `none`, with or without a bullet, and `END` are all ``rest`` holds."""
    decoration = "- \t" + _WRAPPER_CHARS + _TRAILING_PUNCTUATION
    words = [line.strip(decoration).lower() for line in rest.splitlines()]
    return [word for word in words if word] in (["none"], ["none", "end"])


def build_artifact(
    context: dict,
    status: str,
    *,
    risk: str | None = None,
    verdict: str | None = None,
    summary: str = "",
    findings: list[dict] | None = None,
    coverage: InputCoverage = COMPLETE_INPUT,
    raw: str | None = None,
) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "number": context.get("number"),
        "head_sha": context.get("head_sha"),
        "status": status,
        "risk": risk,
        "verdict": verdict,
        "summary": summary,
        "findings": findings if findings is not None else [],
        "partial": coverage.partial,
        "omissions": coverage.omissions(),
        "raw": raw,
        # pr_review.py sets the HTTP status of a failed provider call.
        "provider_status": None,
    }


def parse_response(text: str, context: dict, coverage: InputCoverage = COMPLETE_INPUT) -> dict:
    """Turn a model response into the review artifact, failing safe."""
    validate_context(context)
    if not isinstance(text, str):
        raise TypeError("response text is not a string")
    # Parse normalized line endings; the raw artifact keeps what the provider sent.
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    risk = _header_value(_RISK_RE, normalized)
    verdict = _header_value(_VERDICT_RE, normalized)
    summary_match = _SUMMARY_RE.search(normalized)
    findings_match = _FINDINGS_RE.search(normalized)

    summary = ""
    if summary_match is not None:
        stop = len(normalized)
        if findings_match is not None and findings_match.start() >= summary_match.end():
            stop = findings_match.start()
        summary = " ".join(
            (summary_match.group(1) + " " + normalized[summary_match.end() : stop]).split()
        )

    findings: list[dict] = []
    found_nothing = False
    if findings_match is not None:
        end = _END_RE.search(normalized, findings_match.end())
        stop = end.start() if end is not None else len(normalized)
        findings = _parse_findings(normalized[findings_match.start("value") : stop])
        # `none` beside another verdict, or with more text, may hide a fault the parser cannot read.
        found_nothing = (
            verdict == "pass"
            and _says_none(normalized[findings_match.start("value") :])
            and not _parse_findings(normalized[: findings_match.start()])
        )

    # An unknown severity is not guessed: the whole response counts as unparseable.
    severities_known = all(finding["severity"] in SEVERITIES for finding in findings)
    if (
        risk not in RISK_ORDER
        or verdict not in VERDICTS
        or not summary
        or not (findings or found_nothing)
        or not severities_known
    ):
        return build_artifact(
            context,
            "ok",
            risk="high",
            verdict="concerns",
            summary="",
            findings=[],
            coverage=coverage,
            raw=text,
        )
    previous = context.get("previous_review")
    if previous is not None and "changed_lines" in previous:
        verdict = _rereview_verdict(findings, previous)
    else:
        # Rework only acts on a non-pass verdict, and models write `pass` beside a warning.
        verdict = stricter_verdict(verdict, findings)
    return build_artifact(
        context,
        "ok",
        risk=risk,
        verdict=verdict,
        summary=summary,
        findings=findings,
        coverage=coverage,
    )


def _rereview_verdict(findings: list[dict], previous: dict) -> str:
    earlier = [f for f in previous["findings"] if f["severity"] in {"warning", "blocker"}]
    earlier_messages = {_finding_identity(finding) for finding in earlier}
    earlier_locations = {(f["path"], f["line"]) for f in earlier if f["line"] is not None}
    changed = {path: set(lines) for path, lines in previous["changed_lines"].items()}
    for finding in findings:
        if (
            finding["severity"] == "warning"
            and finding["line"] not in changed.get(finding["path"], ())
            and _finding_identity(finding) not in earlier_messages
            and (finding["path"], finding["line"]) not in earlier_locations
        ):
            finding["severity"] = "info"
    return _verdict_of(findings)


def stricter_verdict(verdict: str, findings: list[dict]) -> str:
    """The stricter one of ``verdict`` and what these findings allow."""
    return max(verdict, _verdict_of(findings), key=VERDICTS.index)


def _verdict_of(findings: list[dict]) -> str:
    """The mildest verdict these findings allow."""
    severities = {finding["severity"] for finding in findings}
    if "blocker" in severities:
        return "block"
    return "concerns" if "warning" in severities else "pass"


def _finding_identity(finding: dict) -> tuple[str, str]:
    # Earlier line numbers can move. The harness asks the model to reuse the message.
    return finding["path"], " ".join(finding["message"].casefold().split())
