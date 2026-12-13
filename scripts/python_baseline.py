"""The Python project baseline block between its markers, and the TOML it holds.

`instructions/30-python.md` holds the canonical block; `check_python_baseline.py`
keeps the copy in the poc-spec-loop toolchains reference equal to it, and
`new_smells.py` takes its design-rule thresholds from the block's TOML.
"""

from __future__ import annotations

import re
from pathlib import Path

import tomllib

REPO_ROOT = Path(__file__).resolve().parent.parent
CANONICAL = REPO_ROOT / "instructions" / "30-python.md"
START = "<!-- python-project-baseline:start -->"
END = "<!-- python-project-baseline:end -->"
TOML_FENCE = re.compile(r"^```toml\n(.*?)^```$", re.MULTILINE | re.DOTALL)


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


def baseline_toml(path: Path) -> dict:
    """The parsed `toml` fence of the baseline block in path.

    Raises ValueError when the block has no single `toml` fence or the fence is
    not valid TOML (tomllib.TOMLDecodeError is a ValueError).
    """
    fences = TOML_FENCE.findall(baseline_block(path))
    if len(fences) != 1:
        raise ValueError(f"the baseline block of {path.name} must have one toml fence")
    return tomllib.loads(fences[0])
