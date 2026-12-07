#!/usr/bin/env python3
"""Block coding agents from merging pull requests: a model-free pre-tool hook.

Agents act under the owner's GitHub account, so branch rules and required
approvals do not stop them from merging their own PRs. This script runs in
each harness's pre-tool-call hook (Claude Code and Codex CLI `PreToolUse`, the
opencode plugin `scripts/opencode/pr-merge-guard.js`), reads the pending tool call as JSON on
stdin and blocks it when it would merge a PR or turn on auto-merge. The block
reason tells the agent to hand the merge to the human.

Blocked: `gh pr merge`; `gh api` (or curl) writes to `repos/<o>/<r>/pulls/<n>/merge`
or `repos/<o>/<r>/merges`; the GraphQL mutations `mergePullRequest`,
`enablePullRequestAutoMerge` and `enqueuePullRequest`; and MCP tools named
`merge_pull_request` or `enable_pr_auto_merge`. GitHub has no REST endpoint for
auto-merge. It also blocks adding the label `human:released`, which only the
maintainer may add: `gh pr|issue edit --add-label`, `gh pr create --label`,
`gh api` or curl label writes on an issue or pull request, and tool calls with a
`labels` argument; `scripts/release_label_guard.py` holds those checks and their
gap. Everything else passes, including `gh pr view` and a local `git merge`.

The hook entry the harness configs carry (matcher and command) is defined in
`scripts/merge_guard_hook.py` and re-exported here, so `install.sh` and
`scripts/build_project_claude.py` write the same entry. Stdlib-only.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path
from typing import NoReturn

import release_label_guard as release

# The hook entry lives in merge_guard_hook.py; install.sh and
# build_project_claude.py read it from here.
from merge_guard_hook import (  # noqa: F401 -- re-exported for the config writers.
    CODEX_HOOK_MATCHER,
    HOOK_ID,
    HOOK_MATCHER,
    HOOK_STATUS,
    claude_hook_entry,
    codex_hook_toml,
    is_guard_entry,
    with_claude_hook,
    without_claude_hook,
)

EXIT_ALLOW = 0
EXIT_BLOCK = 2  # Claude Code and Codex both block a PreToolUse call on exit 2
EXIT_BAD_INPUT = 3
EXIT_USAGE = 4
HARNESSES = ("claude", "codex", "opencode")

HELP_EPILOG = """\
Input (stdin): claude, codex: the PreToolUse event, {"tool_name", "tool_input", "cwd"}.
  opencode: {"tool", "args", "cwd"}, as sent by scripts/opencode/pr-merge-guard.js.
Exit: 0 allowed, 2 blocked (reason on stderr), 3 stdin is not a tool call,
  4 usage error. Every exit but 2 lets the tool call run.
Examples:
  echo '{"tool_name":"Bash","tool_input":{"command":"gh pr merge 7"}}' \\
    | python3 scripts/pr_merge_guard.py --harness claude
  echo '{"tool":"github_merge_pull_request","args":{}}' \\
    | python3 scripts/pr_merge_guard.py --harness opencode
"""

REASON = (
    "Blocked by pr_merge_guard: {what}. Merging pull requests and enabling "
    "auto-merge are reserved for the human owner. Stop here, report the PR and "
    "its CI status, and ask the user to review and merge it. Do not retry or "
    "work around this check."
)

MERGE_MCP_TOOL = re.compile(r"(?:^|_)(merge_pull_request|enable_pr_auto_merge)$")
MERGE_MUTATION = re.compile(r"\b(mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest)\b")
PR_MERGE_PATH = re.compile(r"(?:^|/)repos/[^/\s]+/[^/\s]+/pulls/[^/\s]+/merge/?$")
BRANCH_MERGE_PATH = re.compile(r"(?:^|/)repos/[^/\s]+/[^/\s]+/merges/?$")
SEPARATORS = {";", "&", "&&", "|", "||", "|&", "\n", "(", ")", "`", "$", ";;"}
# Words that may precede the real command in a simple command.
PREFIX_WORDS = {"!", "{", "}", "then", "do", "else", "elif", "if", "while", "until"}
WRAPPERS = {
    "sudo",
    "env",
    "command",
    "exec",
    "time",
    "nohup",
    "nice",
    "xargs",
    "builtin",
    "timeout",
}
# Wrapper flags that take a value (`sudo -u root`, `xargs -I {}`, `nice -n 5`).
WRAPPER_VALUE_FLAGS = {"-u", "-g", "-C", "-I", "-n", "-P", "-L", "-s", "-E", "-d", "-k"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
# A shell with options only (`bash`, `bash -s`, `bash -euo pipefail`) runs its stdin.
SHELL_READS_STDIN = re.compile(
    r"^\s*(?:sudo\s+)?(?:\S*/)?(?:ba|z|da|k)?sh"
    r"(?:\s+(?:[-+][A-Za-z]*[oO]\s+[a-z_]+|[-+][A-Za-z]+|--[a-z-]+))*\s*$"
)
PIPED_TO_SHELL = re.compile(r"\|\s*(?:sudo\s+)?(?:\S*/)?(?:ba|z|da|k)?sh\b")
GH_VALUE_FLAGS = {"-R", "--repo", "--hostname"}
GH_API_VALUE_FLAGS = {
    "-X", "--method", "-H", "--header", "-f", "--raw-field", "-F", "--field",
    "--input", "-q", "--jq", "-t", "--template", "--hostname", "--cache", "-p", "--preview",
}  # fmt: skip
GH_API_BODY_FLAGS = {"-f", "--raw-field", "-F", "--field", "--input"}
CURL_DATA_FLAGS = {"-d", "--data", "--data-raw", "--data-binary", "--data-urlencode", "--json"}


class UsageError(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        sys.stderr.write(f"{Path(self.prog).stem}: {message}\n")
        sys.exit(EXIT_USAGE)


# Characters after which a `#` starts a word, and so a comment.
WORD_BREAKS = set(" \t\r\n;&|()<>`")
# Shell long options that take a value (`bash --rcfile file -c ...`).
SHELL_VALUE_OPTIONS = {"--rcfile", "--init-file"}


def strip_comments_and_continuations(command: str) -> str:
    """Shell text without comments and backslash-newline pairs, as bash reads it.

    A `#` starts a comment only at the start of a word (`${#x}`, `$#` and a URL
    fragment are not comments), runs to the end of the line and keeps the
    newline that separates commands. A backslash-newline joins two lines
    outside single quotes. Quotes are tracked so that neither rule applies
    inside a quoted string; an unbalanced quote is left for the lexer to reject.
    """
    out: list[str] = []
    quote = ""
    i = 0
    while i < len(command):
        char = command[i]
        if quote == "'":
            out.append(char)
            quote = "" if char == "'" else quote
        elif char == "\\" and i + 1 < len(command):
            if command[i + 1] != "\n":
                out.append(command[i : i + 2])
            i += 2
            continue
        elif quote == '"':
            out.append(char)
            quote = "" if char == '"' else quote
        elif char in "'\"":
            out.append(char)
            quote = char
        # An escape pair (`\ `, `\;`) is one entry and never ends a word.
        elif char == "#" and (not out or out[-1] in WORD_BREAKS):
            end = command.find("\n", i)
            i = len(command) if end < 0 else end
            continue
        else:
            out.append(char)
        i += 1
    return "".join(out)


def shell_script(args: list[str]) -> str | None:
    """The script a shell runs from `-c`, also in combined flags (`-lc`, `-euc`).

    Returns None when the shell reads a file or stdin instead.
    """
    takes_script = False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            i += 1
            break
        if arg in SHELL_VALUE_OPTIONS:
            i += 2
        elif arg.startswith("--"):
            i += 1
        elif len(arg) > 1 and arg[0] in "-+" and arg[1:].isalpha():
            takes_script = takes_script or (arg[0] == "-" and "c" in arg)
            # `-o pipefail`, `-O extglob`: the option name follows.
            i += 1 + sum(arg[1:].count(f) for f in "oO")
        else:
            break
    return args[i] if takes_script and i < len(args) else None


# Stands in for a command substitution in a word list built with keep_expansions.
SUBSTITUTION = "$(...)"


def split_simple_commands(command: str, keep_expansions: bool = False) -> list[list[str]]:
    """Tokenize shell text and split it at control operators and substitutions.

    By default a leading `$` is dropped from each word. With keep_expansions,
    words keep it and a command substitution leaves SUBSTITUTION in the command
    it cuts, so a caller can tell which words the shell would expand.
    """
    lexer = shlex.shlex(
        strip_comments_and_continuations(command),
        posix=True,
        punctuation_chars="();<>|&\n`",
    )
    lexer.whitespace = " \t\r"
    lexer.commenters = ""
    lexer.whitespace_split = True
    commands: list[list[str]] = [[]]
    in_backticks = False
    for word in lexer:
        if word in SEPARATORS or (word and set(word) <= set("();|&\n`")):
            opens_backticks = "`" in word and not in_backticks
            if keep_expansions and (word == "$" or opens_backticks):
                commands[-1].append(SUBSTITUTION)
            in_backticks ^= word.count("`") % 2 == 1
            commands.append([])
        else:
            commands[-1].append(word if keep_expansions else word.removeprefix("$"))
    return [argv for argv in commands if argv]


def strip_prefixes(argv: list[str]) -> list[str]:
    """Drop variable assignments, shell keywords and wrappers before the command."""
    i = 0
    while i < len(argv):
        word = argv[i]
        if word in PREFIX_WORDS or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", word):
            i += 1
        elif Path(word).name in WRAPPERS:
            i += 1
            while i < len(argv) and argv[i].startswith("-"):
                i += 2 if argv[i] in WRAPPER_VALUE_FLAGS else 1
            if Path(word).name == "timeout":
                i += 1  # the duration
        else:
            break
    return argv[i:]


def positionals(args: list[str], value_flags: set[str]) -> list[str]:
    found, skip = [], False
    for arg in args:
        if skip:
            skip = False
        elif arg in value_flags:
            skip = True
        elif not arg.startswith("-"):
            found.append(arg)
    return found


def flag_values(args: list[str], names: set[str]) -> list[str]:
    """Values of `--flag value`, `--flag=value` and `-Xvalue` occurrences."""
    values = []
    for i, arg in enumerate(args):
        for name in names:
            if arg == name and i + 1 < len(args):
                values.append(args[i + 1])
            elif name.startswith("--") and arg.startswith(name + "="):
                values.append(arg[len(name) + 1 :])
            elif len(name) == 2 and arg.startswith(name) and len(arg) > 2:
                values.append(arg[2:])
    return values


def read_side_file(value: str, cwd: Path) -> str:
    """Contents of an `@file` (or `--input file`) argument, if it is readable."""
    path = Path(value.removeprefix("@"))
    try:
        return (cwd / path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def release_texts(args: list[str], raw: str, cwd: Path, files: list[str]) -> list[str]:
    """The arguments and every body file a labels write sends (`-`: stdin, the raw text)."""
    return [" ".join(args)] + [raw if f in {"-", "@-"} else read_side_file(f, cwd) for f in files]


def gh_api_write(method: str, endpoint: str, args: list[str], raw: str, cwd: Path) -> str | None:
    """Why a REST write merges or adds `human:released`, or None."""
    if method in {"GET", "HEAD"}:
        return None
    if PR_MERGE_PATH.search(endpoint):
        return "`gh api` merges a pull request (pulls/<n>/merge)"
    if BRANCH_MERGE_PATH.search(endpoint):
        return "`gh api` merges a branch (repos/<o>/<r>/merges)"
    if not release.labels_write(method, endpoint):
        return None
    fields = flag_values(args, {"-f", "-F", "--field", "--raw-field"})
    files = [v.split("=", 1)[1] for v in fields if "=@" in v] + flag_values(args, {"--input"})
    return release.check_texts(release_texts(args, raw, cwd, files), "`gh api`")


def check_gh_api(args: list[str], raw: str, cwd: Path) -> str | None:
    endpoints = positionals(args, GH_API_VALUE_FLAGS)
    if not endpoints:
        return None
    endpoint = endpoints[0].split("?", 1)[0].rstrip("/")
    methods = [m.upper() for m in flag_values(args, {"-X", "--method"})]
    sends_body = any(a in GH_API_BODY_FLAGS or a.startswith("--field=") for a in args)
    method = methods[-1] if methods else ("POST" if sends_body else "GET")
    if reason := gh_api_write(method, endpoint, args, raw, cwd):
        return reason
    if endpoint == "graphql":
        # The query may come from a file, a heredoc or a variable, so scan the
        # whole command text plus any file the call reads.
        texts = [raw]
        for value in flag_values(args, {"-f", "-F", "--field", "--raw-field"}):
            if "=@" in value:
                texts.append(read_side_file(value.split("=@", 1)[1], cwd))
        texts += [read_side_file(v, cwd) for v in flag_values(args, {"--input"}) if v != "-"]
        for text in texts:
            if match := MERGE_MUTATION.search(text):
                return f"`gh api graphql` runs the `{match.group(1)}` mutation"
    return None


def check_curl(args: list[str], raw: str, cwd: Path) -> str | None:
    methods = [m.upper() for m in flag_values(args, {"-X", "--request"})]
    sends_body = any(a in CURL_DATA_FLAGS or a.split("=", 1)[0] in CURL_DATA_FLAGS for a in args)
    method = methods[-1] if methods else ("POST" if sends_body else "GET")
    for arg in args:
        path = re.sub(r"^https?://[^/]+", "", arg).split("?", 1)[0].rstrip("/")
        if method != "GET" and (PR_MERGE_PATH.search(path) or BRANCH_MERGE_PATH.search(path)):
            return "`curl` calls a GitHub merge endpoint"
        if release.labels_write(method, path):
            files = [v for v in flag_values(args, CURL_DATA_FLAGS) if v.startswith("@")]
            if reason := release.check_texts(release_texts(args, raw, cwd, files), "`curl`"):
                return reason
        if path.endswith("/graphql") and (match := MERGE_MUTATION.search(raw)):
            return f"`curl` runs the `{match.group(1)}` GraphQL mutation"
    return None


def check_argv(argv: list[str], raw: str, cwd: Path, depth: int) -> str | None:
    argv = strip_prefixes(argv)
    if not argv:
        return None
    program, args = Path(argv[0]).name, argv[1:]
    if program in SHELLS and (script := shell_script(args)) is not None:
        return check_shell(script, cwd, depth + 1)
    if program == "eval":
        return check_shell(" ".join(args), cwd, depth + 1)
    if program == "gh":
        words = positionals(args, GH_VALUE_FLAGS)
        if words[:2] == ["pr", "merge"]:
            return "`gh pr merge` merges a pull request or enables auto-merge"
        if reason := release.check_gh(words, args, flag_values):
            return reason
        if words[:1] == ["api"]:
            return check_gh_api(args[args.index("api") + 1 :], raw, cwd)
    if program == "curl":
        return check_curl(args, raw, cwd)
    return None


def split_heredocs(command: str) -> tuple[str, list[str]]:
    """Command text without heredoc bodies, plus the bodies a shell would run.

    A heredoc body is data for the command that reads it (a Python script, a
    commit message), not shell code, so it is not parsed as commands. Only a
    body fed to a shell (`bash <<EOF`) is returned for checking.
    """
    lines = command.split("\n")
    kept: list[str] = []
    shell_bodies: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        kept.append(line)
        i += 1
        for match in HEREDOC.finditer(line):
            end, body = match.group(2), []
            while i < len(lines) and lines[i].strip() != end:
                body.append(lines[i])
                i += 1
            i += 1  # the terminator line
            if SHELL_READS_STDIN.match(line[: match.start()]) or PIPED_TO_SHELL.search(
                line[match.end() :]
            ):
                shell_bodies.append("\n".join(body))
    return "\n".join(kept), shell_bodies


def check_shell(command: str, cwd: Path, depth: int = 0) -> str | None:
    """Return why a shell command merges a PR, or None when it does not."""
    if depth > 3:
        return None
    text, shell_bodies = split_heredocs(command)
    for body in shell_bodies:
        if reason := check_shell(body, cwd, depth + 1):
            return reason
    try:
        simple_commands = split_simple_commands(text)
    except ValueError:
        # Unbalanced quotes: the shell would reject the command too. Fall back
        # to a coarse scan of the text.
        if re.search(r"\bgh\b[^\n;|&]*\bpr\s+merge\b", text):
            return "`gh pr merge` merges a pull request or enables auto-merge"
        if reason := release.check_fallback(text):
            return reason
        if "graphql" in command and (match := MERGE_MUTATION.search(command)):
            return f"a GraphQL call runs the `{match.group(1)}` mutation"
        return None
    for argv in simple_commands:
        # The full text, heredoc bodies included: a GraphQL query often comes
        # in through one.
        if reason := check_argv(argv, command, cwd, depth):
            return reason
    return None


def check_tool_call(tool: str, tool_input: object, cwd: Path) -> str | None:
    """Return why a tool call merges a PR, or None when it may run."""
    if MERGE_MCP_TOOL.search(tool):
        return f"the tool `{tool}` merges a pull request or enables auto-merge"
    if isinstance(tool_input, dict):
        if reason := release.check_tool_input(tool, tool_input):
            return reason
        command = tool_input.get("command")
        if isinstance(command, list) and all(isinstance(c, str) for c in command):
            command = shlex.join(command)
        if isinstance(command, str):
            return check_shell(command, cwd)
    return None


def parse_event(harness: str, event: object) -> tuple[str, object, Path]:
    if not isinstance(event, dict):
        raise TypeError("stdin JSON is not an object")
    name_key, input_key = ("tool", "args") if harness == "opencode" else ("tool_name", "tool_input")
    tool = event.get(name_key)
    if not isinstance(tool, str):
        raise TypeError(f"field {name_key!r} is missing or not a string")
    cwd = event.get("cwd")
    return tool, event.get(input_key), Path(cwd if isinstance(cwd, str) else ".")


def main(argv: list[str] | None = None) -> int:
    parser = UsageError(
        prog="pr_merge_guard.py",
        description="Block coding agents from merging pull requests (pre-tool hook).",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--harness", required=True, choices=HARNESSES, help="input format")
    args = parser.parse_args(argv)
    try:
        tool, tool_input, cwd = parse_event(args.harness, json.loads(sys.stdin.read()))
    except (ValueError, TypeError) as err:
        sys.stderr.write(f"pr_merge_guard: stdin is not a {args.harness} tool call: {err}\n")
        return EXIT_BAD_INPUT
    reason = check_tool_call(tool, tool_input, cwd)
    if reason is None:
        return EXIT_ALLOW
    template = release.RELEASE_REASON if isinstance(reason, release.ReleaseReason) else REASON
    sys.stderr.write(template.format(what=reason) + "\n")
    return EXIT_BLOCK


if __name__ == "__main__":
    sys.exit(main())
