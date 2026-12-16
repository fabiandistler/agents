"""Git of the Conflict merge task (spec #1461, ADR-0040), for conflict_merge_push.py.

Every git call of the merge-and-push script goes through ``git_status``:
none rebases, none forces a push, and none runs a hook. This module reads
git's automatic merge and the merge the model left in the checkout, and
commits that merge into a git bundle. In the push job's empty repository it
fetches from GitHub, reads the bundle, writes the bundled commit's tree anew
and pushes one commit, and tells GitHub's refusal for want of the workflows
permission apart. It knows nothing about outcomes, the work directory or the
pull request on GitHub. Standard library only.

The token reaches git as an http extraheader for github.com in the
environment of the fetch and the push, never in argv or a git config file.
"""

from __future__ import annotations

import base64
import contextlib
import os
import re
import subprocess
import tempfile
from collections.abc import Generator, Mapping, Sequence
from pathlib import Path

# Where push-bundle fetches and pushes: `<GITHUB><owner>/<repo>`.
GITHUB = "https://github.com/"
# No hook runs: the model could plant one in the checkout, and a hook the
# setup installed could rewrite the merge commit after the scope check.
NO_HOOKS = ("-c", "core.hooksPath=/dev/null")

# A conflict marker at the start of a line: ours, the diff3 base, or theirs.
# `=======` alone is left out: it also underlines a Markdown heading.
_MARKER = re.compile(rb"^(?:<{7}|\|{7}|>{7})(?: |\r?$)", re.MULTILINE)
# GitHub's refusal of a push that touches `.github/workflows/` without the
# workflows permission: "refusing to allow a GitHub App to create or update
# workflow `<path>` without `workflows` permission" (an OAuth App: `workflow` scope).
_WORKFLOW_REFUSAL = re.compile(r"refusing to allow an? .+ to create or update workflow")


class GitError(RuntimeError):
    """A git command failed; the message names the subcommand and its exit status.

    ``stderr`` holds what git wrote there, for a diagnosis; the message never
    does. A config value the call set in git's environment, such as the
    token's header, is hidden in it.
    """

    def __init__(self, message: str, stderr: str = "") -> None:
        super().__init__(message)
        self.stderr = stderr


class BrokenMergeError(RuntimeError):
    """The merge the push expects is no longer in progress."""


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


def git(*args: str, env: Mapping[str, str] | None = None) -> str:
    """Run git and return its stdout; GitError names the subcommand when it fails."""
    completed = git_status(*args, env=env)
    if completed.returncode != 0:
        stderr = completed.stderr
        # Git prints a config value when asked to (GIT_TRACE2_CONFIG_PARAMS).
        for name, value in (env or {}).items():
            if name.startswith("GIT_CONFIG_VALUE_"):
                stderr = stderr.replace(value, f"<{name}>")
        raise GitError(f"git {args[0]} exited {completed.returncode}", stderr)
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
        raise GitError(f"git merge-tree exited {completed.returncode}", completed.stderr)
    tree, *paths = listed
    return tree, sorted(set(paths))


def merge_head() -> str:
    """The commit the merge in progress merges, or an empty string without one."""
    return git_status("rev-parse", "-q", "--verify", "MERGE_HEAD").stdout.strip()


def merge_in_progress(head: str, main: str) -> None:
    """BrokenMergeError unless HEAD is ``head`` and the merge of ``main`` is in progress."""
    if git("rev-parse", "HEAD").strip() != head:
        raise BrokenMergeError("HEAD is no longer the gate's head; do not commit yourself")
    if merge_head() != main:
        raise BrokenMergeError(f"no merge of {main} is in progress")


def has_marker(path: str) -> bool:
    file = Path(path)
    return file.is_file() and _MARKER.search(file.read_bytes()) is not None


def marked_in_commit(commit: str, paths: Sequence[str]) -> list[str]:
    """The ``paths`` whose blob in ``commit`` holds a conflict marker.

    A deleted path has none, nor has a submodule: its entry is a commit, not a blob.
    """
    entries = nul_list(git("ls-tree", "-z", commit, "--", *paths)) if paths else []
    fields = ((info.split(" "), path) for info, path in (e.split("\t", 1) for e in entries))
    blobs = {path: info[2] for info, path in fields if info[1] == "blob"}
    return sorted(path for path, blob in blobs.items() if _MARKER.search(_blob(blob)) is not None)


def _blob(sha: str) -> bytes:
    # Bytes, not git()'s text: a conflicted path may be binary.
    completed = subprocess.run(  # noqa: S603 -- git with an argument list, no shell.
        ["git", *NO_HOOKS, "cat-file", "blob", sha],  # noqa: S607 -- git resolves from PATH.
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", errors="replace")
        raise GitError(f"git cat-file exited {completed.returncode}", stderr)
    return completed.stdout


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


def stage(paths: Sequence[str]) -> None:
    """Stage the paths; BrokenMergeError when unmerged index entries remain.

    Unlike ``git add``, ``update-index`` stages a deletion that is staged
    already, so the plain step can stage again what the model's call staged.
    """
    git("update-index", "--add", "--remove", "--", *paths)
    if git("ls-files", "-u", "-z"):
        raise BrokenMergeError("unmerged index entries remain after staging the conflicted paths")


def blocking_paths(tree: str, paths: Sequence[str]) -> list[str]:
    """What blocks a commit of the merge in the checkout, against git's automatic ``tree``.

    A conflict marker in one of the conflicted ``paths``, an unmerged path
    (one of ``paths`` still one side's file counts), or a change outside ``paths``.
    """
    allowed = set(paths)
    unmerged = set(nul_list(git("diff", "--name-only", "-z", "--diff-filter=U")))
    outside = changed_paths(tree) - allowed
    marked = {path for path in allowed if has_marker(path)}
    return sorted(outside | marked | one_sided(paths) | (unmerged - allowed))


def _as_author(identity: tuple[str, str]) -> dict[str, str]:
    """The environment that makes ``identity`` (name, email) both author and committer."""
    name, email = identity
    return {
        "GIT_AUTHOR_NAME": name,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": name,
        "GIT_COMMITTER_EMAIL": email,
    }


def _with_token(token: str) -> dict[str, str]:
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
        "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
    }


@contextlib.contextmanager
def empty_repository() -> Generator[None, None, None]:
    """Run the block's git calls in a new repository with no files, removed afterwards.

    Not bare: the model's Bash tool sets safe.bareRepository=explicit, so git
    refuses a bare repository it finds in the working directory (run
    49637907057). The block's calls read and write objects and FETCH_HEAD,
    never the work tree.
    """
    with tempfile.TemporaryDirectory(prefix="conflict-merge-") as empty, contextlib.chdir(empty):
        git("init", "-q")
        yield


def fetch_branch(repo: str, branch: str, main: str, token: str) -> str:
    """Fetch ``branch`` and the commit ``main`` of ``repo``; the branch's tip."""
    url = f"{GITHUB}{repo}"
    git("fetch", "-q", "--no-tags", url, f"refs/heads/{branch}", main, env=_with_token(token))
    # FETCH_HEAD lists the fetched commits in the order asked for: the branch first.
    return git("rev-parse", "FETCH_HEAD").strip()


def commit_to_bundle(bundle: Path, head: str, main: str, identity: tuple[str, str]) -> str:
    """Commit the merge in progress as ``identity`` and write that one commit to ``bundle``.

    A plain step has no git identity of its own. Returns the commit.
    """
    git("commit", "--no-verify", "--no-edit", "-q", env=_as_author(identity))
    commit = git("rev-parse", "HEAD").strip()
    git("bundle", "create", str(bundle), "HEAD", f"^{head}", f"^{main}")
    return commit


def unbundle(bundle: Path) -> str:
    """Read ``bundle`` into the repository; the one commit it carries."""
    heads = git("bundle", "unbundle", str(bundle)).split()
    if len(heads) != 2:
        raise GitError("git bundle unbundle did not list exactly one commit")
    return git("rev-parse", "-q", "--verify", f"{heads[0]}^{{commit}}").strip()


def recommit(commit: str, parents: Sequence[str], message: str, identity: tuple[str, str]) -> str:
    """A new commit of ``commit``'s tree: ``parents``, ``message``, ``identity`` as both authors.

    The commit keeps nothing else of ``commit``: no message, author, committer
    or signature its writer chose.
    """
    flags = [flag for parent in parents for flag in ("-p", parent)]
    env = _as_author(identity)
    return git("commit-tree", f"{commit}^{{tree}}", *flags, "-m", message, env=env).strip()


def push_commit(
    repo: str, commit: str, branch: str, token: str
) -> subprocess.CompletedProcess[str]:
    """Push ``commit`` to ``branch`` of ``repo`` without force, tags or hooks."""
    return git_status(
        *("push", "--no-verify", "--porcelain", "--no-follow-tags", f"{GITHUB}{repo}"),
        f"{commit}:refs/heads/{branch}",
        env=_with_token(token),
    )


def refused_for_workflows(push: subprocess.CompletedProcess[str]) -> bool:
    """Whether GitHub refused ``push`` for want of the permission to write workflows."""
    return _WORKFLOW_REFUSAL.search(push.stderr) is not None
