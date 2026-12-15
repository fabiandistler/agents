"""Git of the Conflict merge fix job (spec #1461, ADR-0040), for conflict_merge_push.py.

Every git call of the merge-and-push script goes through ``git_status``:
none rebases, none forces a push, and none runs a hook of the checkout. This
module also reads git's automatic merge and the merge the model left in the
checkout, and pushes HEAD to the pull request's branch. It knows nothing about
outcomes, the work directory or the pull request on GitHub. Standard library
only.

The push credential stays out of the checkout: ``push_head`` hands the token to
git as an http extraheader for github.com in the environment of that one call,
never in argv or the git config, and ``saved_credential`` finds a secret that
the checkout's git config holds, where the check script could read it.
"""

from __future__ import annotations

import base64
import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

REMOTE = "origin"
# No hook of the checkout runs: the model could plant one, and a hook the setup
# installed could rewrite the merge commit after the scope check.
NO_HOOKS = ("-c", "core.hooksPath=/dev/null")

# A conflict marker at the start of a line: ours, the diff3 base, or theirs.
# `=======` alone is left out: it also underlines a Markdown heading.
_MARKER = re.compile(rb"^(?:<{7}|\|{7}|>{7})(?: |\r?$)", re.MULTILINE)
# The header actions/checkout saves, here given to the push alone.
PUSH_HEADER_KEY = "http.https://github.com/.extraheader"
# A secret in `git config --list`: an http extraheader, or a password in a URL,
# where claude-code-action puts its token when it installs no credential helper.
_SAVED_SECRET = re.compile(r"^http\.[^=\n]*extraheader=|://[^/@\s]*:[^/@\s]*@", re.MULTILINE)


class GitError(RuntimeError):
    """A git command failed; the message names the subcommand and its exit status."""


def git_status(
    *args: str, env: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run git with fixed arguments in the working directory, whatever its exit status."""
    return subprocess.run(  # noqa: S603 -- git with an argument list, no shell.
        ["git", *NO_HOOKS, *args],  # noqa: S607 -- git resolves from PATH.
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "GIT_LITERAL_PATHSPECS": "1", **(env or {})},
    )


def git(*args: str) -> str:
    """Run git and return its stdout; GitError names the subcommand when it fails."""
    completed = git_status(*args)
    if completed.returncode != 0:
        raise GitError(f"git {args[0]} exited {completed.returncode}")
    return completed.stdout


def nul_list(output: str) -> list[str]:
    return [entry for entry in output.split("\0") if entry]


def auto_merge(head: str, main: str) -> tuple[str, list[str]]:
    """Git's automatic merge of ``main`` into ``head``: its tree and its conflicted paths."""
    for commit in (head, main):
        git("rev-parse", "-q", "--verify", f"{commit}^{{commit}}")
    completed = git_status(
        "merge-tree", "--write-tree", "--name-only", "-z", "--no-messages", head, main
    )
    listed = nul_list(completed.stdout)
    if completed.returncode not in (0, 1) or not listed:
        raise GitError(f"git merge-tree exited {completed.returncode}")
    tree, *paths = listed
    return tree, sorted(set(paths))


def merge_head() -> str:
    """The commit the merge in progress merges, or an empty string without one."""
    return git_status("rev-parse", "-q", "--verify", "MERGE_HEAD").stdout.strip()


def has_marker(path: str) -> bool:
    file = Path(path)
    return file.is_file() and _MARKER.search(file.read_bytes()) is not None


def one_sided(paths: Sequence[str]) -> set[str]:
    """Unmerged ``paths`` whose file is still one side's version, without a marker.

    Git leaves a binary or modify/delete conflict that way. Staging the path
    (``git add``) accepts that side; deleting the file chooses the deletion.
    """
    sides: dict[str, set[str]] = {}
    for entry in nul_list(git("ls-files", "-u", "-z", "--", *paths)):
        info, path = entry.split("\t", 1)
        _, blob, stage = info.split(" ")
        if stage in ("2", "3"):
            sides.setdefault(path, set()).add(blob)
    return {
        path
        for path, blobs in sides.items()
        if Path(path).is_file() and git("hash-object", "--", path).strip() in blobs
    }


def changed_paths(tree: str) -> set[str]:
    """Paths whose worktree or index differs from ``tree``, and new untracked files."""
    return {
        *nul_list(git("diff", "--name-only", "-z", tree, "--")),
        *nul_list(git("diff", "--cached", "--name-only", "-z", tree, "--")),
        *nul_list(git("ls-files", "--others", "--exclude-standard", "-z")),
    }


def saved_credential() -> bool:
    """True when the checkout's git config, with its includes, holds a secret."""
    return _SAVED_SECRET.search(git("config", "--local", "--includes", "--list")) is not None


def push_head(branch: str, token: str) -> subprocess.CompletedProcess[str]:
    """Push HEAD to ``branch`` on the remote with ``token``, without force, tags or hooks."""
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    header = {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": PUSH_HEADER_KEY,
        "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
    }
    return git_status(
        "push",
        "--no-verify",
        "--porcelain",
        "--no-follow-tags",
        REMOTE,
        f"HEAD:refs/heads/{branch}",
        env=header,
    )
