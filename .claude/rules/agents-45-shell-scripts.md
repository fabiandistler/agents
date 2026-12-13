---
managed-by: fabiandistler/agents build_project_claude.py
---

## Shell scripts

- A committed, executable Bash script ships with Bats tests (bats-core, with bats-assert and bats-support). Templates, hooks and vendored copies whose tests live upstream are exempt; an exempt script says so in a comment that names the exemption, and a vendored copy's comment names the upstream tests (path or URL).
- Make the script sourceable before testing it: end with `if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "$@"; fi`, so a Bats test can `source` it without running `main`. Stub external commands with scripts in a fixture directory put first on `PATH`; a unit test never reaches the network or the real `$HOME`.
- Write a new script in Python, not Bash, when it would pass ~50 lines, transform data beyond one `jq` call, retry, need functions that return values, or pass user input into a command. Bash stays for thin CLI wrappers, CI glue and entrypoints. In Python, run commands as `subprocess.run([...], check=True)` with an argument list, never `shell=True`.
- When a change would push an existing Bash script past that line, keep it in Bash and propose the port in the PR body (script, size, reason). Port only when an issue asks for it.
- A path that `rm`, `mv`, `cp`, `>` or `git clean` acts on and that is built from a variable uses `${var:?}`, so an empty variable stops the script instead of hitting `/` or `$HOME` (SC2115).
- A `cd` before a destructive command is `cd -- "$dir" || exit 1`; `set -e` does not cover it inside functions called as conditions (BashFAQ/105).
