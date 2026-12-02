"""The accepted-findings file: design smells the team decided to keep.

A smell a spec mandates (a keyword-only builder with one parameter per field) is
recorded in `.habit-hooks/accepted-findings.json` at the repo root, next to the
habit-mapper config. Callers of `new_smells` read it, not `new_smells` itself,
because accepting is a decision about reporting, not about detection. The file
is optional:

    {"accepted": [{"rule": "PLR0913", "file": "scripts/build.py",
                   "function": "Builder.build", "reason": "the spec mandates the builder"}]}

An entry matches the findings of one rule in one function of one file, whatever
their line, so moving the function does not revive them. `function` is the
dotted name `new_smells.Finding` carries (`<module>` outside functions). Every
entry needs all four fields as non-empty strings and a rule from
`new_smells.SMELL_RULES`; otherwise loading raises AcceptedFindingsError naming
the entry.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import new_smells
from new_smells import Finding

ACCEPTED_FINDINGS = Path(".habit-hooks") / "accepted-findings.json"
ACCEPTED_FIELDS = ("rule", "file", "function", "reason")


class AcceptedFindingsError(Exception):
    """The accepted-findings file is unreadable or has an invalid entry; the message says which."""


@dataclass(frozen=True)
class AcceptedEntry:
    rule: str
    file: str
    function: str
    reason: str
    number: int  # 1-based position in the file, for messages

    @property
    def identity(self) -> tuple[str, str, str]:
        return (self.rule, self.file, self.function)


def load(repo: Path) -> list[AcceptedEntry]:
    """The entries of the repo's accepted-findings file; none if it has no file.

    Raises AcceptedFindingsError on a bad file.
    """
    path = repo / ACCEPTED_FINDINGS
    if not path.is_file():
        return []
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AcceptedFindingsError(
            f"{ACCEPTED_FINDINGS} is not valid UTF-8 JSON: {error}"
        ) from error
    entries = document.get("accepted") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        raise AcceptedFindingsError(
            f'{ACCEPTED_FINDINGS} must be an object with an "accepted" list'
        )
    return [_validated(number, entry) for number, entry in enumerate(entries, start=1)]


def drop_covered(entries: list[AcceptedEntry], findings: list[Finding]) -> list[Finding]:
    """The findings no entry covers."""
    accepted = {entry.identity for entry in entries}
    return [f for f in findings if (f.rule, f.file, f.function) not in accepted]


def _validated(number: int, entry: object) -> AcceptedEntry:
    where = f"{ACCEPTED_FINDINGS} entry {number}"
    if not isinstance(entry, dict):
        raise AcceptedFindingsError(f"{where}: must be an object")
    for field in ACCEPTED_FIELDS:
        value = entry.get(field)
        if not isinstance(value, str) or not value.strip():
            raise AcceptedFindingsError(f"{where}: {field} is missing or not a non-empty string")
    unknown_fields = sorted(set(entry) - set(ACCEPTED_FIELDS))
    if unknown_fields:
        raise AcceptedFindingsError(f"{where}: unknown field {', '.join(unknown_fields)}")
    if entry["rule"] not in new_smells.SMELL_RULES:
        raise AcceptedFindingsError(
            f"{where}: rule is not one of {', '.join(new_smells.SMELL_RULES)}"
        )
    return AcceptedEntry(
        rule=entry["rule"],
        file=entry["file"],
        function=entry["function"],
        reason=entry["reason"],
        number=number,
    )
