#!/usr/bin/env python3
"""Block coding agents from reading credential files: a model-free pre-tool hook.

Whatever a tool call prints lands in the agent's context and transcript, so a
`cat .env` hands every secret in it to the model and the session log. This
script runs in each harness's pre-tool-call hook (Claude Code and Codex CLI
`PreToolUse`, the opencode plugin `scripts/opencode/secret-read-guard.js`),
reads the pending tool call as JSON on stdin and blocks it when it would read a
credential file or dump the environment. The block reason tells the agent to
ask the user instead.

Blocked: reading dotenv files (`.env`, `.env.*`, `*.env`, but not their
`example`, `sample` and `template` variants), `.Renviron`, `.git-credentials`,
`.netrc`, `.npmrc`, `.pypirc`, `.envrc`, `.claude.json` and its copies,
`gh/hosts.yml`, `.aws/credentials`, `.docker/config.json`, `.kube/config`,
`rclone/rclone.conf*`, private SSH keys, pyicloud sessions, the Claude, Codex,
opencode, Gemini, Azure, Kaggle and Todoist CLI credential files, the `pass`
store and gpg secret keys (also via `gopass`, `sops -d`), through a shell
command or a file tool (Read, Edit, Grep, MCP tools with a path, the file
headers of a Codex `apply_patch`, never its body); dumping the
environment with bare `env`, `printenv`,
`export -p`, `declare -x`/`-p`, bare `set` or `/proc/<pid>/environ`.
Also blocked: `echo`/`printf` of a variable whose name looks secret
(an API token variable). A path in a shell variable (`F=.env; cat "$F"`) or in a
command substitution (`cat "$(echo .env)"`) counts as written out; text in single
quotes is literal, as in the shell (`sed 's|$(cat .*|x|'` substitutes nothing).
Allowed: `env FOO=bar cmd` (a launcher), `printenv NAME` for a name that does
not look secret, commands that only name a file (`ls`, `rm`, `git add`,
`source`, `.`, `--env-file`), and writing one (`cp .env.example .env`).

Reuses the merge guard's shell parser; the catalogue of credential files lives in
secret_paths.py. Stdlib-only.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path

from pr_merge_guard import (
    EXIT_ALLOW,
    EXIT_BAD_INPUT,
    EXIT_BLOCK,
    HARNESSES,
    SHELLS,
    SUBSTITUTION,
    WORD_BREAKS,
    UsageError,
    parse_event,
    positionals,
    shell_script,
    split_heredocs,
    split_simple_commands,
    strip_prefixes,
)
from secret_paths import secret_file

HELP_EPILOG = """\
Input (stdin): claude, codex: the PreToolUse event, {"tool_name", "tool_input", "cwd"}.
  opencode: {"tool", "args", "cwd"}, as sent by scripts/opencode/secret-read-guard.js.
Exit: 0 allowed, 2 blocked (reason on stderr), 3 stdin is not a tool call,
  4 usage error. Every exit but 2 lets the tool call run.
Examples:
  echo '{"tool_name":"Bash","tool_input":{"command":"cat .env"}}' \\
    | python3 scripts/secret_read_guard.py --harness claude
  echo '{"tool":"read","args":{"filePath":"/home/me/.ssh/id_ed25519"}}' \\
    | python3 scripts/secret_read_guard.py --harness opencode
"""

REASON = (
    "Blocked by secret_read_guard: {what}. Secret values must not enter the "
    "agent's context, so ask the user to run the command themselves or to provide "
    "a sanitized value. Do not retry or work around this check."
)

HOOK_MATCHER = "^(Bash|Read|Edit|Grep|mcp__.*)$"
# Codex sends file edits as `apply_patch` (also matched by `Edit`), with the
# patch text in `tool_input.command`; check_tool_call() reads only its headers.
CODEX_HOOK_MATCHER = "^(Bash|apply_patch|mcp__.*)$"
PATCH_FILE_HEADER = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+?)\s*$", re.MULTILINE)
HOOK_STATUS = "Checking for secret reads"

# Commands that take a secret file's name without printing its contents.
NAME_ONLY_COMMANDS = {
    "ls", "rm", "touch", "stat", "test", "[", "chmod", "chown", "mkdir", "unlink",
    "realpath", "readlink", "basename", "dirname", "file", "echo", "printf", "cd",
    "find", "source", ".", "ssh", "ssh-add", "ssh-keygen",
}  # fmt: skip
GIT_NAME_ONLY = {"add", "rm", "mv", "check-ignore", "ls-files", "status"}
# Tools that only list or write files, so a secret path in them reveals nothing.
NAME_ONLY_TOOLS = {"write", "glob", "list", "ls"}
PATH_KEYS = ("file_path", "filePath", "path", "notebook_path")
GREP_FILTER_KEYS = ("glob", "include")
PASS_LISTING = {"find", "search", "help", "version", "git", "init", "sync"}
PASS_STORES = {"pass", "gopass"}
SOPS_DECRYPT = {"-d", "--decrypt", "decrypt"}
GPG_SECRET_FLAGS = {"-d", "--decrypt", "--decrypt-files"}
# Stand-ins for `$` and a backtick inside single quotes, where the shell takes
# them literally: substitution_bodies() then finds no command substitution there.
QUOTED_DOLLAR, QUOTED_BACKTICK = "\ue000", "\ue001"
# `$NAME`, `${NAME}`: a variable reference this guard can substitute. A
# single-quoted one counts too, for the script of a `bash -c '…'`.
VARIABLE_REF = re.compile(rf"[${QUOTED_DOLLAR}](?:\{{([A-Za-z_]\w*)\}}|([A-Za-z_]\w*)(?!\w))")
# An expansion that prints a variable's value: `$NAME`, `${NAME}`, `${NAME:-x}`,
# `${NAME:0:4}`, but not its length `${#NAME}` or `${NAME:+set}`.
VALUE_EXPANSION = re.compile(r"\$(?:\{([A-Za-z_]\w*)(?!\w|:?\+)|([A-Za-z_]\w*)(?!\w))")
ASSIGNMENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.DOTALL)
# Builtins whose `NAME=value` arguments assign a shell variable.
DECLARING_COMMANDS = {"export", "readonly", "local", "declare", "typeset"}
PRINTING_COMMANDS = {"echo", "printf"}
SECRET_VAR_PARTS = (
    "TOKEN", "SECRET", "KEY", "PASSWORD", "PASSWD", "PASS", "PAT", "CREDENTIAL",
    "CREDENTIALS", "AUTH", "COOKIE",
)  # fmt: skip


def secret_var(name: str) -> bool:
    """Whether an environment variable name looks like it holds a secret."""
    return any(p.endswith(SECRET_VAR_PARTS) for p in re.split(r"[^A-Z0-9]+", name.upper()))


def check_secret_print(program: str, args: list[str]) -> str | None:
    """Why `echo`/`printf` would print the value of a secret-looking variable, or None."""
    if program not in PRINTING_COMMANDS:
        return None
    refs = (m.group(1) or m.group(2) for a in args for m in VALUE_EXPANSION.finditer(a))
    if any(secret_var(name) for name in refs):
        return f"`{program}` prints a variable whose name looks secret"
    return None


def check_env_dump(program: str, args: list[str]) -> str | None:
    names = [a for a in args if not a.startswith(("-", "+"))]
    if program == "printenv":
        if not names:
            return "`printenv` without a name dumps the environment"
        if any(secret_var(n) for n in names):
            return "`printenv` prints a variable whose name looks secret"
    if program == "export" and not names:
        return "`export` without a name lists the exported environment"
    if program in {"declare", "typeset"} and not any(re.match(r"-\w*[fF]", a) for a in args):
        if not names:
            return f"`{program}` without a name lists the environment"
        if any(secret_var(n) for n in names if "=" not in n):
            return f"`{program}` prints a variable whose name looks secret"
    if program == "set" and not args:
        return "`set` without arguments lists every shell variable"
    return None


def check_secret_store(program: str, args: list[str]) -> str | None:
    names = [a for a in args if not a.startswith("-")]
    listing = not names or names in (["ls"], ["list"]) or names[0] in PASS_LISTING
    if program in PASS_STORES and not listing:
        return f"`{program}` decrypts an entry of the password store"
    if program == "sops" and (SOPS_DECRYPT & set(args)):
        return "`sops` decrypts a file"
    if program in {"gpg", "gpg2"} and any(
        a in GPG_SECRET_FLAGS or a.startswith("--export-secret") for a in args
    ):
        return f"`{program}` decrypts data or exports a secret key"
    return None


def check_file_args(program: str, args: list[str]) -> str | None:
    if program in NAME_ONLY_COMMANDS:
        return None
    subcommand = positionals(args, {"-C", "-c"})[:1] if program == "git" else []
    if subcommand and subcommand[0] in GIT_NAME_ONLY:
        return None
    if program in {"cp", "mv"} and args:
        args = args[:-1]  # the destination is written, not read
    skip = False
    for word in args:
        if skip:
            skip = False
        elif word.endswith(">") or word == "--env-file":
            skip = True  # a redirect target or a file the program loads
        elif word.startswith("--env-file="):
            continue
        elif word.startswith("-") and "=" in word:
            # `--kubeconfig=~/.kube/config` names the file as an option value.
            if kind := secret_file(word.split("=", 1)[1]):
                return f"the command reads {kind}"
        elif not word.startswith("-") and (kind := secret_file(word)):
            return f"the command reads {kind}"
    return None


def expand_variables(word: str, variables: dict[str, str]) -> str:
    """`word` with `$NAME` and `${NAME}` replaced for each variable assigned earlier."""
    return VARIABLE_REF.sub(lambda m: variables.get(m.group(1) or m.group(2), m.group(0)), word)


def record_assignments(argv: list[str], variables: dict[str, str]) -> None:
    """Remember the `NAME=value` words of a simple command, bare or after `export`."""
    words = argv
    while words and (match := ASSIGNMENT.match(words[0])):
        variables[match.group(1)] = match.group(2)
        words = words[1:]
    if words and words[0] in DECLARING_COMMANDS:
        for word in words[1:]:
            if match := ASSIGNMENT.match(word):
                variables[match.group(1)] = match.group(2)


def mask_single_quoted(text: str) -> str:
    """`text` with each `$` and backtick between single quotes replaced by a stand-in.

    Tracks double quotes and backslash escapes as the shell does, so a `'`
    inside double quotes or after a backslash opens no quote. `$'…'` counts as
    single-quoted too: it expands escapes, never commands, and a backslash
    there escapes the next character, so `\\'` does not close it. A comment
    runs to the end of the line and opens no quote.
    """
    masked: list[str] = []
    quote = ""
    ansi_c = False
    i = 0
    while i < len(text):
        char = text[i]
        if quote == "'":
            if char == "\\" and ansi_c:
                masked.append(text[i : i + 2])
                i += 2
                continue
            if char == "'":
                quote = ""
            char = {"$": QUOTED_DOLLAR, "`": QUOTED_BACKTICK}.get(char, char)
        elif char == "\\":
            char = text[i : i + 2]
            i += 1
        elif char == '"':
            quote = "" if quote else '"'
        elif char == "#" and not quote and (not masked or masked[-1] in WORD_BREAKS):
            end = text.find("\n", i)
            end = len(text) if end < 0 else end
            masked.append(text[i:end])  # a comment opens no quote
            i = end
            continue
        elif char == "'" and not quote:
            quote = "'"
            # An escaped dollar is stored as part of a two-character chunk.
            ansi_c = bool(masked) and masked[-1] == "$"
        masked.append(char)
        i += 1
    return "".join(masked)


def unmask(word: str) -> str:
    """Undo mask_single_quoted() on one word."""
    return word.replace(QUOTED_DOLLAR, "$").replace(QUOTED_BACKTICK, "`")


def substitution_bodies(word: str) -> list[str]:
    """The command text inside each `$(…)` and backtick pair of a quoted shell word."""
    bodies: list[str] = []
    i = 0
    while i < len(word):
        if word.startswith("$(", i) and not word.startswith("$((", i):
            depth, j = 1, i + 2
            while j < len(word) and depth:
                depth += {"(": 1, ")": -1}.get(word[j], 0)
                j += 1
            bodies.append(word[i + 2 : j - 1 if depth == 0 else j])
            i = j
        elif word[i] == "`" and (end := word.find("`", i + 1)) > 0:
            bodies.append(word[i + 1 : end])
            i = end + 1
        else:
            i += 1
    return bodies


def check_argv(argv: list[str], cwd: Path, depth: int) -> str | None:
    words = strip_prefixes(argv)
    if not words:
        if any(Path(w).name == "env" for w in argv):
            return "`env` without a command dumps the environment"
        return None
    for word in words:
        for body in substitution_bodies(word) if word != SUBSTITUTION else []:
            if reason := check_shell(body, cwd, depth + 1):
                return reason
            try:
                # The output of `$(echo .env)` is the file a reading command opens.
                words = words + [w for cmd in split_simple_commands(body) for w in cmd]
            except ValueError:
                continue
    words = [unmask(word) for word in words]
    # `.` is the POSIX name of `source`; Path(".").name would be "".
    program, args = (words[0] if words[0] == "." else Path(words[0]).name), words[1:]
    if program in SHELLS and (script := shell_script(args)) is not None:
        return check_shell(script, cwd, depth + 1)
    if program == "eval":
        return check_shell(" ".join(args), cwd, depth + 1)
    return (
        check_env_dump(program, args)
        or check_secret_print(program, args)
        or check_secret_store(program, args)
        or check_file_args(program, args)
    )


def check_shell(command: str, cwd: Path, depth: int = 0) -> str | None:
    """Return why a shell command reads a secret, or None when it does not."""
    if depth > 3:
        return None
    text, shell_bodies = split_heredocs(command)
    for body in shell_bodies:
        if reason := check_shell(body, cwd, depth + 1):
            return reason
    try:
        simple_commands = split_simple_commands(mask_single_quoted(text), keep_expansions=True)
    except ValueError:
        # Unbalanced quotes: the shell would reject the command too. Fall back
        # to a coarse scan of the words.
        words = re.split(r"[\s;|&()<>`'\"]+", text)
        kinds = (secret_file(w.removeprefix("$")) for w in words)
        return next((f"the command names {k}" for k in kinds if k), None)
    variables: dict[str, str] = {}
    for index, argv in enumerate(simple_commands):
        argv = [expand_variables(word, variables) for word in argv]
        record_assignments([unmask(word) for word in argv], variables)
        if SUBSTITUTION in argv and index + 1 < len(simple_commands):
            # An unquoted `cat $(echo .env)`: the substitution's command follows.
            argv = [w for w in argv if w != SUBSTITUTION] + simple_commands[index + 1]
        if reason := check_argv(argv, cwd, depth):
            return reason
    return None


def check_tool_call(tool: str, tool_input: object, cwd: Path) -> str | None:
    """Return why a tool call reads a secret, or None when it may run."""
    if not isinstance(tool_input, dict):
        return None
    command = tool_input.get("command")
    if tool == "apply_patch":
        # The body is file content, not shell: only the file headers name paths.
        # Codex documents a string; any other shape fails closed, not silently open.
        if not isinstance(command, str):
            return "the patch is not text, so its target files cannot be checked"
        kinds = (secret_file(path, is_path=True) for path in PATCH_FILE_HEADER.findall(command))
        return next((f"the patch edits {kind}" for kind in kinds if kind), None)
    if isinstance(command, list) and all(isinstance(c, str) for c in command):
        command = shlex.join(command)
    if isinstance(command, str) and (reason := check_shell(command, cwd)):
        return reason
    if tool.rsplit("__", 1)[-1].lower() in NAME_ONLY_TOOLS:
        return None
    for key in PATH_KEYS + GREP_FILTER_KEYS:
        value = tool_input.get(key)
        if isinstance(value, str) and (kind := secret_file(value, is_path=True)):
            return f"the tool `{tool}` reads {kind}"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = UsageError(
        prog="secret_read_guard.py",
        description="Block coding agents from reading credential files (pre-tool hook).",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--harness", required=True, choices=HARNESSES, help="input format")
    args = parser.parse_args(argv)
    try:
        tool, tool_input, cwd = parse_event(args.harness, json.loads(sys.stdin.read()))
    except (ValueError, TypeError) as err:
        sys.stderr.write(f"secret_read_guard: stdin is not a {args.harness} tool call: {err}\n")
        return EXIT_BAD_INPUT
    reason = check_tool_call(tool, tool_input, cwd)
    if reason is None:
        return EXIT_ALLOW
    sys.stderr.write(REASON.format(what=reason) + "\n")
    return EXIT_BLOCK


if __name__ == "__main__":
    sys.exit(main())
