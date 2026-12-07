"""Shared helpers for the protocol.py test suites."""

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).with_name("protocol.py")


def run(*args, env=None):
    return subprocess.run(  # noqa: S603 -- test invokes protocol.py with argv, no shell.
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env, check=False
    )


def git(*args) -> str:
    proc = subprocess.run(  # noqa: S603 -- fixture Git commands use argv; no shell.
        ["git", *args],  # noqa: S607 -- Git intentionally resolves from PATH.
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


def git_repo(path: Path) -> Path:
    path.mkdir()
    git("init", "-q", "-b", "feature/x", str(path))
    return path


def state_env(tmp_path: Path) -> dict:
    return {
        "PATH": "/usr/bin:/bin",
        "HOME": str(tmp_path / "home"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
    }


def initialize(tmp_path: Path, cards: list[dict]) -> Path:
    repo = git_repo(tmp_path / "demo")
    git(
        "-C",
        str(repo),
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.com",
        "commit",
        "--allow-empty",
        "-qm",
        "Start",
    )
    queue = tmp_path / "queue.json"
    queue.write_text(json.dumps({"cards": cards, "files": ["docs.md", "src.py"]}))
    command = run(
        "init",
        "--repo",
        str(repo),
        "--base",
        "main",
        "--cards",
        str(queue),
        "--header-line",
        "inputs: inputs.json",
        env=state_env(tmp_path),
    )
    assert command.returncode == 0, command.stderr
    path = Path(command.stdout.strip())
    assert f"- Head: {git('-C', str(repo), 'rev-parse', 'HEAD').strip()}" in path.read_text()
    return path


CARD = """\
## Card {n} of 3

- Location: `src/app.py:{n}`
- Criterion: public surface
{answer}
"""


def protocol(tmp_path: Path, answers: list[str], closing: bool = False) -> Path:
    cards = "\n".join(CARD.format(n=i + 1, answer=a) for i, a in enumerate(answers))
    text = "# Review decisions protocol\n\n" + cards
    if closing:
        text += "\nReview decisions settled, no defect review.\n"
    path = tmp_path / "p.md"
    path.write_text(text)
    return path


ANSWERED = """\
# Review decisions protocol

A defect review was not run.

## Card 1 of 3

- Location: `src/config.py:12`
- Answer: change
- Draft comment: `src/config.py:12`: keep `timeout` in seconds; the new
  `timeout_ms` key breaks existing config files.

## Card 2 of 3

- Location: `src/app.py:40`
- Answer: ok

## Card 3 of 3

- Location: `tests/test_app.py:8`
- Question: why was this test removed?
- Reply: the diff does not say.
- Answer: change
- Draft comment: `tests/test_app.py:8`: restore the deleted retry test.

Review decisions settled, no defect review.
"""
