"""Checks for tools/report.py. Run: python3 tests/check_report.py"""

import tempfile

from tools.report import rows

with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
    f.write("id,amount\nA1,10\n")
assert rows(f.name) == [{"id": "A1", "amount": "10"}]
print("ok")
