"""The Python project baseline block between its markers.

`instructions/30-python.md` holds the canonical block; `check_python_baseline.py`
keeps the copy in the poc-spec-loop toolchains reference equal to it.
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CANONICAL = REPO_ROOT / "instructions" / "30-python.md"
START = "<!-- python-project-baseline:start -->"
END = "<!-- python-project-baseline:end -->"


def baseline_block(path: Path) -> str:
    """The text between the baseline markers of path, stripped.

    Raises ValueError when path has no single, ordered pair of markers.
    """
    text = path.read_text(encoding="utf-8")
    if text.count(START) != 1 or text.count(END) != 1:
        raise ValueError(f"{path.name} must have one start and end marker")
    start = text.index(START) + len(START)
    end = text.index(END)
    if end < start:
        raise ValueError(f"{path.name} has reversed baseline markers")
    return text[start:end].strip()
