#!/usr/bin/env bats
# Every tracked file the git index marks executable starts with a shebang, and
# every tracked file that starts with a shebang is marked executable. This is
# the rule of the pre-commit-hooks checks check-executables-have-shebangs and
# check-shebang-scripts-are-executable (issue #1058), checked on the whole
# index, so CI catches files that predate a hook or skipped it. ruff's EXE
# rules cover Python files only. Skipped, as in .pre-commit-config.yaml:
# fixtures/ and bad_examples/ (global exclude) and the vendored .claude/skills/
# copies, which the vendor script rewrites as plain files.

load test_helper

setup() {
  common_setup
}

# mode_violations DIR: print one line per tracked regular file in the git
# checkout DIR whose index mode disagrees with its first two bytes.
mode_violations() {
  local dir="$1" mode path
  git -C "$dir" ls-files -s -z | while IFS= read -r -d '' entry; do
    mode="${entry%% *}"
    path="${entry#*$'\t'}"
    [[ "$mode" == 100755 || "$mode" == 100644 ]] || continue
    [[ "$path" =~ (^|/)(fixtures|bad_examples)/ || "$path" == .claude/skills/* ]] && continue
    if [[ "$(head -c 2 "$dir/$path")" == '#!' ]]; then
      [[ "$mode" == 100755 ]] || printf 'shebang but not executable: %s\n' "$path"
    else
      [[ "$mode" == 100644 ]] || printf 'executable without shebang: %s\n' "$path"
    fi
  done
}

@test "every tracked file's executable bit matches its shebang" {
  run mode_violations "$REPO_ROOT"
  assert_success
  assert_output ''
}

@test "the check reports both mismatches and skips vendored and fixture files" {
  local repo
  repo="$(mktemp -d)"
  git -C "$repo" init -q
  mkdir -p "$repo/.claude/skills/x" "$repo/test/fixtures"
  printf '#!/bin/sh\n' >"$repo/script.sh"
  printf 'text\n' >"$repo/notes.md"
  printf '#!/bin/sh\n' >"$repo/ok.sh"
  printf '#!/bin/sh\n' >"$repo/.claude/skills/x/template.sh"
  printf '#!/bin/sh\n' >"$repo/test/fixtures/bad.sh"
  git -C "$repo" add .
  git -C "$repo" update-index --chmod=+x notes.md ok.sh

  run mode_violations "$repo"
  assert_success
  assert_line 'shebang but not executable: script.sh'
  assert_line 'executable without shebang: notes.md'
  refute_output --partial ok.sh
  refute_output --partial template.sh
  refute_output --partial bad.sh
}
