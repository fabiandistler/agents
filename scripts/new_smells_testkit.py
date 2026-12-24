"""Throwaway git projects for the tests of new_smells.py and check_new_smells.py."""

from __future__ import annotations

import subprocess
from pathlib import Path

MANY_PARAMETERS = "def bill(a, b, c, d, e, f, g):\n    return a + b + c + d + e + f + g\n"


def complex_function(branches: int) -> str:
    """A function whose McCabe complexity is branches + 1."""
    body = "".join(f"    if x == {n}:\n        return {n}\n" for n in range(branches))
    return f"def pick(x):\n{body}    return -1\n"


def run(argv: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 -- test runs fixed argv, no shell
        argv, capture_output=True, text=True, check=False, **kwargs
    )


def git(repo: Path, *args: str) -> str:
    completed = run(["git", "-C", str(repo), *args])
    assert completed.returncode == 0, completed.stderr
    return completed.stdout


def commit_all(repo: Path, message: str) -> None:
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message)


def init_project(root: Path) -> Path:
    """A repo whose main holds legacy.py with a complexity-14 function; HEAD is a branch off it."""
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    # An empty project config stops ruff from falling back to a user-level
    # ruff.toml; the thresholds come from the Python baseline block either way.
    (root / "ruff.toml").write_text("", encoding="utf-8")
    (root / "legacy.py").write_text(complex_function(13) + "\n\nVALUE = 1\n", encoding="utf-8")
    commit_all(root, "base")
    git(root, "switch", "-qc", "work")
    return root
