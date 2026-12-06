"""The Consolidation gate's dead-reference check: names in an instruction text that no longer exist.

Model-free and deliberately narrow (spec #1201, "dead reference"): it flags only
what it can check against the checkout and the repository's labels, and leaves
everything ambiguous alone. A false alarm would send a weekly run to the wrong
file; a miss only waits for a later run.

- **Path** (also a script or a command's script): a word inside an inline code
  span that names a repository path, or the target of a relative Markdown link.
  A code-span word counts as a path only when it starts with `./` or `../`
  (relative to the text's directory or the root), or when it contains a `/`
  and its first segment is a directory at its base: the root, or for a file
  under `skills/<name>/` that skill's directory, since a skill names its own
  files relative to itself and any other path in it is the target project's
  (`scripts/gone.py`, not `owner/repo` or `agent/issue-1`). It is dead when no
  reading of it exists, and, in a checkout with git history, one of them once
  did: a path that never existed here is another repository's or an example.
- **Label**: a code span right before the word "label", or right after
  "label"/"labels" (`` `ready-for-agent` label ``, ``label `review:pass` ``),
  dead when the repository has no label of that name, in any letter case.

Fenced code blocks are skipped: they hold examples and output more often than
instructions. Placeholders and globs (`<n>`, `*`, `{a,b}`, `$VAR`) and URLs are
never checked.

Standard library only.
"""

from __future__ import annotations

import posixpath
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

FENCE = re.compile(r"^ {0,3}(```|~~~)")
CODE_SPAN = re.compile(r"`([^`\n]+)`")
LINK_TARGET = re.compile(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
LABEL_AFTER = re.compile(r"`([^`\s]+)`\s+label\b", re.IGNORECASE)
LABEL_BEFORE = re.compile(r"\blabels?\s+`([^`\s]+)`", re.IGNORECASE)
URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
LINE_SUFFIX = re.compile(r":\d+(-\d+)?$")
NOT_A_NAME = set("<>*?{}[]$|\"'=@\\")


@dataclass(frozen=True)
class DeadReference:
    """One name in an instruction file that no longer exists."""

    file: str
    line: int
    kind: str  # "path" or "label"
    target: str
    text: str


def _plain(word: str) -> bool:
    return bool(word) and not (NOT_A_NAME & set(word)) and "://" not in word


def _inside(relative: str) -> str | None:
    """``relative`` normalised, or None when it leaves the root."""
    normal = posixpath.normpath(relative)
    if normal == ".." or normal.startswith(("../", "/")):
        return None
    return normal


def _code_path(word: str) -> str | None:
    """The code-span word as a path to check, or None when it is not one."""
    word = word.lstrip("(").rstrip(".,;:)")
    word = word.split("#", 1)[0]
    word = LINE_SUFFIX.sub("", word)
    if not _plain(word) or word.startswith(("/", "~", "-")):
        return None
    return word


class _Checker:
    def __init__(
        self,
        root: Path,
        file: str,
        labels: frozenset[str],
        existed: Callable[[str], bool] | None,
    ) -> None:
        self.root = root
        self.base = posixpath.dirname(file)
        self.labels = frozenset(label.lower() for label in labels)
        self.existed = existed
        parts = file.split("/")
        # A skill names its own files relative to its directory; any other
        # path in it is the target project's.
        self.code_base = "/".join(parts[:2]) if parts[0] == "skills" and len(parts) > 2 else ""
        base_dir = root / self.code_base
        self.code_dirs = frozenset(entry.name for entry in base_dir.iterdir() if entry.is_dir())

    def _dead(self, options: list[str | None]) -> bool:
        """Whether no option exists, and one of them once did when history is known."""
        paths = [path for path in options if path is not None]
        if not paths or any((self.root / path).exists() for path in paths):
            return False
        return self.existed is None or any(self.existed(path) for path in paths)

    def dead_code_path(self, path: str) -> bool:
        if path.startswith(("./", "../")):
            options = [posixpath.join(self.base, path), path]
        elif "/" in path and path.split("/", 1)[0] in self.code_dirs:
            options = [posixpath.join(self.code_base, path)]
        else:
            return False
        return self._dead([_inside(option) for option in options])

    def dead_link(self, target: str) -> str | None:
        if URL_SCHEME.match(target) or target.startswith(("#", "/")):
            return None
        path = target.split("#", 1)[0]
        if not _plain(path):
            return None
        return path if self._dead([_inside(posixpath.join(self.base, path))]) else None

    def dead_label(self, name: str) -> bool:
        if not _plain(name) or name.endswith((":", "-", "/")):
            return False
        return name.lower() not in self.labels


def git_history(root: Path) -> Callable[[str], bool] | None:
    """Whether a path ever existed in the checkout's history; None without full history.

    The workflow checks out the full history, so a path another repository's
    text or a made-up example names (it never existed here) is not dead. A
    shallow clone would drop every real dead reference too, so it counts as
    no history, as does a repository without a commit.
    """
    if (
        not (root / ".git").exists()
        or _git(root, "rev-parse", "--is-shallow-repository") != "false"
        or _git(root, "rev-parse", "--verify", "--quiet", "HEAD") is None
    ):
        return None

    def existed(path: str) -> bool:
        return bool(_git(root, "log", "--all", "--format=%H", "-n", "1", "--", path))

    return existed


def _git(root: Path, *args: str) -> str | None:
    """The stripped output of a git command in ``root``, None when it fails."""
    result = subprocess.run(  # noqa: S603 -- fixed argv from this module, no shell.
        ["git", "-C", str(root), *args],  # noqa: S607 -- Git resolves from PATH.
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def find_dead_references(
    root: Path,
    file: str,
    text: str,
    labels: frozenset[str],
    existed: Callable[[str], bool] | None = None,
) -> list[DeadReference]:
    """The dead references in ``text``, the content of ``file`` (relative to ``root``).

    ``existed`` (see `git_history`) narrows paths to those that once existed.
    """
    checker = _Checker(root, file, labels, existed)
    found: list[DeadReference] = []
    in_fence = False
    for number, line in enumerate(text.splitlines(), start=1):
        if FENCE.match(line):
            in_fence = not in_fence
        elif not in_fence:
            found.extend(
                DeadReference(file, number, kind, target, line.strip())
                for kind, target in _line_references(checker, line)
            )
    return found


def _line_references(checker: _Checker, line: str) -> list[tuple[str, str]]:
    """The dead (kind, target) pairs on one line outside a fence, each once."""
    dead: list[tuple[str, str]] = []
    for span in CODE_SPAN.finditer(line):
        for word in span.group(1).split():
            path = _code_path(word)
            if path is not None and checker.dead_code_path(path):
                dead.append(("path", path))
    for link in LINK_TARGET.finditer(line):
        target = checker.dead_link(link.group(1))
        if target is not None:
            dead.append(("path", target))
    for pattern in (LABEL_AFTER, LABEL_BEFORE):
        dead.extend(
            ("label", match.group(1))
            for match in pattern.finditer(line)
            if checker.dead_label(match.group(1))
        )
    return list(dict.fromkeys(dead))
