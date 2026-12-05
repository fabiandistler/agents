"""Which paths are credential files: the catalogue behind secret_read_guard.py.

The guard asks secret_file() about every path a tool call reads, whether it
comes from a shell word or a file tool. Stdlib-only.
"""

from __future__ import annotations

import re
from fnmatch import fnmatch
from pathlib import PurePosixPath

DOTENV_TEMPLATES = {"example", "sample", "template"}
# Blocked even where a copy holds no secret (a registry-only .npmrc, a local
# kubeconfig): an over-block costs one question, a leaked token a rotation.
SECRET_NAMES = {
    ".Renviron", ".git-credentials", ".netrc", ".npmrc", ".pypirc", ".envrc", ".claude.json",
}  # fmt: skip
# (parent directory, file name) pairs.
SECRET_FILES = {
    ("gh", "hosts.yml"): "GitHub CLI credentials",
    (".aws", "credentials"): "AWS credentials",
    (".docker", "config.json"): "Docker registry credentials",
    (".kube", "config"): "a kubeconfig",
    (".claude", ".credentials.json"): "Claude Code credentials",
    (".codex", "auth.json"): "Codex credentials",
    ("opencode", "auth.json"): "opencode credentials",
    ("opencode", "mcp-auth.json"): "opencode MCP credentials",
    (".gemini", "oauth_creds.json"): "Gemini CLI credentials",
    (".gemini", "gemini-credentials.json"): "Gemini CLI credentials",
    (".azure", "msal_token_cache.json"): "Azure CLI tokens",
    (".azure", "msal_http_cache.bin"): "Azure CLI tokens",
    # The Kaggle CLI uses $XDG_CONFIG_HOME/kaggle where ~/.kaggle does not exist.
    (".kaggle", "kaggle.json"): "Kaggle credentials",
    (".kaggle", "access_token"): "Kaggle credentials",
    ("kaggle", "kaggle.json"): "Kaggle credentials",
    ("kaggle", "access_token"): "Kaggle credentials",
    ("todoist-cli", "config.json"): "Todoist CLI credentials",
}
# Names a glob is tried against, so `cat ~/.ssh/*` counts as reading id_rsa.
# The last three stand for the names that secret_file() matches by prefix.
GLOB_PROBES = (
    [".env", ".env.local", "id_rsa", "id_ed25519", *SECRET_NAMES]
    + [name for _, name in SECRET_FILES]
    + [".claude.json.backup", "rclone.conf", "rclone.conf.backup"]
)
PROC_ENVIRON = re.compile(r"(?:^|/)proc/[^/]+/environ$")
GLOB_CHARS = re.compile(r"[*?\[]")


def secret_file(path: str, is_path: bool = False) -> str | None:
    """Name the kind of credential file `path` points at, or None.

    A shell word with whitespace is taken for prose (a commit message, a PR
    body), not a path, unless `is_path` says it comes from a file tool.
    """
    if not path or (not is_path and any(c.isspace() for c in path)):
        return None
    if PROC_ENVIRON.search(path):
        return "a process environment (/proc/<pid>/environ)"
    parts = PurePosixPath(path).parts
    if not parts:
        return None  # "."
    if kind := secret_directory(parts):
        return kind
    name, parent = parts[-1], parts[-2] if len(parts) > 1 else ""
    if GLOB_CHARS.search(name):
        return secret_glob(parent, name, is_path)
    return secret_name(parent, name)


def secret_directory(parts: tuple[str, ...]) -> str | None:
    """The kind of store whose every file is secret, so a glob in the name changes nothing."""
    if ".password-store" in parts:
        return "the pass password store"
    if ".gnupg" in parts and ("private-keys-v1.d" in parts or parts[-1] == "secring.gpg"):
        return "a gpg secret key"
    if any(part.startswith(".pyicloud") for part in parts):
        return "a pyicloud session file"
    return None


def secret_glob(parent: str, pattern: str, is_path: bool) -> str | None:
    """The kind of the first credential file the glob `pattern` in `parent` matches."""
    if pattern.endswith(".env"):
        # No probe stands for every `*.env` name, such as secrets.env.
        return "a dotenv file"
    # A shell glob skips dotfiles unless the pattern starts with a dot.
    probes = [p for p in GLOB_PROBES if pattern.startswith(".") or not p.startswith(".")]
    hits = (secret_file(f"{parent}/{p}", is_path) for p in probes if fnmatch(p, pattern))
    return next((hit for hit in hits if hit), None)


def secret_name(parent: str, name: str) -> str | None:
    """The kind of credential file a literal file `name` in directory `parent` is."""
    if name.endswith(".env") and name.removesuffix(".env") not in DOTENV_TEMPLATES:
        return "a dotenv file"
    if name.startswith(".env.") and name.removeprefix(".env.") not in DOTENV_TEMPLATES:
        return "a dotenv file"
    if name in SECRET_NAMES:
        return f"`{name}`"
    if name.startswith(".claude.json"):
        return "a copy of Claude Code's `.claude.json`"
    if parent == "rclone" and name.startswith("rclone.conf"):
        return "rclone remote credentials"
    if (parent, name) in SECRET_FILES:
        return SECRET_FILES[(parent, name)]
    if parent == ".ssh" and name.startswith("id_") and not name.endswith(".pub"):
        return "an SSH private key"
    return None
