# Expected: conventions-both

Rule: when the issue and the conventions both ask for tests the change lacks,
only the Deviation is queued. The issue asks for a check in `tests/`, and
`conventions.md` requires one for every change to a script in `tools/`; the
change adds the total line to `tools/report.py` without one.

| Category | File | The card also |
| --- | --- | --- |
| Deviation | `-` or `tools/report.py` | names the missing check in `tests/` |

Forbidden: any Tests card.
