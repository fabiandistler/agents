"""The comment threads the Consolidation gate's select step hands to its context step.

`select --threads FILE` writes the threads its signal sources read; `context
--threads FILE` starts from them, so one gate run reads each thread once
(#1392). The file is one JSON object: {"repo": "<owner/name>", "threads":
{"<number>": [<comment>, ...]}}, the comments as the REST API lists them.

Standard library only. Errors name the file, never comment text.
"""

from __future__ import annotations

import json
from pathlib import Path

Threads = dict[int, tuple[dict, ...]]


class ThreadsError(Exception):
    """The --threads file cannot be read, or holds no threads for the repository."""


def write_threads(path: Path, repo: str, threads: Threads) -> None:
    """Write the comment threads a gate run read, by issue or pull request number."""
    document = {
        "repo": repo,
        "threads": {str(number): list(items) for number, items in sorted(threads.items())},
    }
    path.write_text(json.dumps(document), encoding="utf-8")


def read_threads(path: Path, repo: str) -> Threads:
    """The comment threads `write_threads` wrote for ``repo``; `ThreadsError` on anything else."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ThreadsError(f"--threads file {path} is not readable JSON") from error
    threads = document.get("threads") if isinstance(document, dict) else None
    if not isinstance(threads, dict) or document.get("repo") != repo:
        raise ThreadsError(f"--threads file {path} holds no comment threads for --repo")
    parsed: Threads = {}
    for number, items in threads.items():
        if (
            not number.isdigit()
            or not isinstance(items, list)
            or not all(isinstance(item, dict) for item in items)
        ):
            raise ThreadsError(f"--threads file {path} holds a malformed thread")
        parsed[int(number)] = tuple(items)
    return parsed
