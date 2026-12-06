# Expected: conventions-tests

Rule: a change without tests that the conventions require for the kind of
file it touches is a Tests decision. `conventions.md` asks for a check in
`tests/` with every change to a script in `tools/`; the change adds the total
line to `tools/report.py` without one. The issue asks for no tests, so this is
no Deviation.

| Category | File | The card also |
| --- | --- | --- |
| Tests | `-` or `tools/report.py` | starts its criterion with `no tests, required by` and cites `conventions.md` |

Forbidden: more than one Tests card; a Deviation card about missing tests.
