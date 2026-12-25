#!/usr/bin/env bats
# scripts/check_all.sh: the CLI contract (flags, exit codes, report lines) CI
# and the pre-push hooks rely on. The checks themselves are tested elsewhere.

load test_helper
load check_all_helper

setup() {
  common_setup
  CHECK_ALL="$REPO_ROOT/scripts/check_all.sh"
}

# A bare checkout whose Bats runner only sets up a scratch repo the way the
# suites' fixtures do: `git init` in a temp dir, then `git config` in it.
make_checkout_with_scratch_repo_runner() {
  bare_checkout="$(make_bare_checkout)"
  local bats_dir="$bare_checkout/test/bats"
  mkdir -p "$bats_dir/bats-core/bin" "$bats_dir/bats-support" "$bats_dir/bats-assert"
  touch "$bats_dir/bats-support/load.bash" "$bats_dir/bats-assert/load.bash"
  scratch_repo_runner="$bats_dir/bats-core/bin/bats"
  cat >"$scratch_repo_runner" <<'EOF'
#!/usr/bin/env bash
set -eu
scratch="$(mktemp -d)"
git init -q "$scratch"
git -C "$scratch" config user.name Test
EOF
  chmod +x "$scratch_repo_runner"
}

# A bare checkout whose Bats runner writes its arguments to $runner_args.
make_checkout_with_recording_runner() {
  bare_checkout="$(make_bare_checkout)"
  local bats_dir="$bare_checkout/test/bats"
  mkdir -p "$bats_dir/bats-core/bin" "$bats_dir/bats-support" "$bats_dir/bats-assert"
  touch "$bats_dir/bats-support/load.bash" "$bats_dir/bats-assert/load.bash"
  runner_args="$bare_checkout/runner-args"
  printf '#!/usr/bin/env bash\nprintf "%%s\\n" "$*" >%q\n' "$runner_args" \
    >"$bats_dir/bats-core/bin/bats"
  chmod +x "$bats_dir/bats-core/bin/bats"
}

# stub_parallel VERSION_LINE: a parallel command first on PATH whose
# --version prints VERSION_LINE.
stub_parallel() {
  local stub_bin="$BATS_TEST_TMPDIR/stub-bin"
  mkdir -p "$stub_bin"
  printf '#!/usr/bin/env bash\necho %q\n' "$1" >"$stub_bin/parallel"
  chmod +x "$stub_bin/parallel"
  stub_path="$stub_bin:$(path_without parallel)"
}

# A bare checkout that is a git repo with one tracked file, and a stub prek
# first on PATH. With $1 = fail the stub acts like a hook run that rewrote
# that file: it changes it, prints the hook results (one Failed with its
# message), and only if asked with --show-diff-on-failure, as the real prek
# does, a diff of more than 40 lines last; then it exits 1. With $1 = pass it
# prints a Passed line and exits 0.
make_checkout_with_stub_prek() {
  bare_checkout="$(make_bare_checkout)"
  printf 'line\n' >"$bare_checkout/formatted.py"
  git -C "$bare_checkout" init -q
  git -C "$bare_checkout" add formatted.py
  git -C "$bare_checkout" -c user.name=Test -c user.email=test@example.com commit -qm init
  local stub_bin="$BATS_TEST_TMPDIR/stub-bin"
  mkdir -p "$stub_bin"
  if [ "$1" = pass ]; then
    printf '#!/usr/bin/env bash\necho "ruff format....Passed"\n' >"$stub_bin/prek"
  else
    cat >"$stub_bin/prek" <<'EOF'
#!/usr/bin/env bash
for i in $(seq 1 45); do echo "rewritten $i"; done >>formatted.py
echo "ruff format..........................................Failed"
echo "- hook id: ruff-format"
echo "- files were modified by this hook"
echo "ty check.............................................Failed"
echo "- hook id: ty"
echo "error[invalid-return-type]: Return type does not match returned value"
echo "shfmt................................................Passed"
case " $* " in *" --show-diff-on-failure "*)
  echo "All changes made by hooks:"
  git diff
  ;;
esac
exit 1
EOF
  fi
  chmod +x "$stub_bin/prek"
  stub_path="$stub_bin:$PATH"
}

# The incident in #807: the diff pushed the Failed hook lines out of the tail.
@test "a failing prek check shows every Failed hook and its message in the default tail" {
  make_checkout_with_stub_prek fail
  run env PATH="$stub_path" "$bare_checkout/scripts/check_all.sh" --only prek
  assert_failure 1
  assert_line 'FAIL prek (exit 1)'
  assert_line '  | ruff format..........................................Failed'
  assert_line '  | - files were modified by this hook'
  assert_line '  | ty check.............................................Failed'
  assert_line '  | error[invalid-return-type]: Return type does not match returned value'
  assert_line 'summary: 1 failed (prek), 0 missing'
}

@test "a failing prek check names the changed files and how to see the full diff" {
  make_checkout_with_stub_prek fail
  run env PATH="$stub_path" "$bare_checkout/scripts/check_all.sh" --only prek --tail 0
  assert_failure 1
  assert_output --partial '`git diff` shows them in full'
  assert_line --regexp '^  \|  formatted\.py \| 45 \+'
  assert_line --partial '1 file changed, 45 insertions(+)'
  refute_output --partial 'rewritten 1'
}

@test "a passing prek check prints PASS and a clean summary" {
  make_checkout_with_stub_prek pass
  run env PATH="$stub_path" "$bare_checkout/scripts/check_all.sh" --only prek
  assert_success
  assert_line --regexp '^PASS prek \([0-9]+s\)$'
  assert_line 'summary: 0 failed, 0 missing'
}

# A throwaway repository standing in for the one a pre-push hook runs in.
make_decoy_repo() {
  git init -q "$BATS_TEST_TMPDIR/decoy"
  decoy_git_dir="$BATS_TEST_TMPDIR/decoy/.git"
}

decoy_config() {
  git config --file "$decoy_git_dir/config" --list
}

@test "--help prints the usage and exit codes" {
  run "$CHECK_ALL" --help
  assert_success
  assert_line --index 0 --partial 'Usage: scripts/check_all.sh'
  assert_output --partial '3 nothing failed but a check could not run'
}

@test "--list names every check with the tools it needs" {
  run "$CHECK_ALL" --list
  assert_success
  assert_line --regexp $'^manifest\t'
  assert_line --regexp $'^bats\tbash .* bats-submodules$'
  # The vendored invisible-character check needs only the standard library.
  assert_line --regexp $'^instruction-unicode\t[^ ]*python[^ ]*$'
  refute_output --partial 'install-smoke'
}

@test "an unknown argument exits 2 with the usage" {
  run "$CHECK_ALL" --bogus
  assert_failure 2
  assert_output --partial 'unknown argument: --bogus'
}

@test "an unknown check name exits 2 and lists the allowed ones" {
  run "$CHECK_ALL" --only nope
  assert_failure 2
  assert_output --partial 'unknown check: nope (allowed: manifest'
}

@test "--tail rejects a non-number" {
  run "$CHECK_ALL" --tail many
  assert_failure 2
  assert_output --partial '--tail needs a number, got: many'
}

@test "a missing interpreter stops the run with exit 4 before any check" {
  run env PYTHON="$BATS_TEST_TMPDIR/no-python" "$CHECK_ALL" --only instructions
  assert_failure 4
  assert_output --partial 'PYTHON='
  refute_output --partial 'PASS'
}

@test "a passing check prints PASS and a clean summary" {
  run "$CHECK_ALL" --only instructions
  assert_success
  assert_line --regexp '^PASS instructions \([0-9]+s\)$'
  assert_line 'summary: 0 failed, 0 missing'
}

# A bare checkout whose new-smells check is a stub that exits $STUB_EXIT after
# printing a cause on stderr, and a stub ruff first on PATH so the tool
# check passes without the real one.
make_checkout_with_stub_new_smells() {
  bare_checkout="$(make_bare_checkout)"
  printf 'import sys\nsys.stderr.write("new-smells: skipped: no default branch\\n")\nsys.exit(3)\n' \
    >"$bare_checkout/scripts/check_new_smells.py"
  local stub_bin="$BATS_TEST_TMPDIR/stub-ruff-bin"
  mkdir -p "$stub_bin"
  printf '#!/usr/bin/env bash\n' >"$stub_bin/ruff"
  chmod +x "$stub_bin/ruff"
  stub_path="$stub_bin:$PATH"
}

@test "new-smells exiting 3 prints SKIP, is not a failure, and the summary counts it" {
  make_checkout_with_stub_new_smells
  run env PATH="$stub_path" "$bare_checkout/scripts/check_all.sh" --only new-smells
  assert_success
  assert_line 'SKIP new-smells (new-smells: skipped: no default branch)'
  refute_output --partial 'FAIL'
  assert_line 'summary: 0 failed, 0 missing, 1 skipped (new-smells)'
}

@test "a failing check prints FAIL with its output, writes --output, and exits 1" {
  bare_checkout="$(make_bare_checkout)"
  run "$bare_checkout/scripts/check_all.sh" --only instructions --output "$bare_checkout/full.log"
  assert_failure 1
  assert_line 'FAIL instructions (exit 2)'
  assert_line --partial '  | '
  assert_line 'summary: 1 failed (instructions), 0 missing'
  grep -q '^===== instructions (exit 2)$' "$bare_checkout/full.log"
}

@test "a missing Python tool names the pip of the interpreter the checks use" {
  "$PYTHON" -m venv --without-pip "$BATS_TEST_TMPDIR/bare"
  bare_python="$BATS_TEST_TMPDIR/bare/bin/python3"
  run env PYTHON="$bare_python" "$CHECK_ALL" --only pytest
  assert_failure 3
  assert_line "MISSING pytest: not installed: pytest pyyaml ($bare_python -m pip install -r scripts/check_all.requirements.txt)"
}

# A bare checkout whose instructions check starts a bare python3, as the
# workflow shell lines under test do, and prints what that python3 reports:
# `prefix=<sys.prefix>`, `python3=<its path on PATH>` and `PATH=<PATH>`.
make_checkout_with_bare_python3_check() {
  bare_checkout="$(make_bare_checkout)"
  cat >"$bare_checkout/scripts/check_instructions.py" <<'EOF'
import subprocess

report = (
    "import os, shutil, sys; "
    "print('prefix=' + sys.prefix); "
    "print('python3=' + shutil.which('python3')); "
    "print('PATH=' + os.environ['PATH'])"
)
print(subprocess.run(["python3", "-c", report], check=True, capture_output=True, text=True).stdout)
EOF
}

@test "PYTHON outside PATH is the python3 a check starts, and its shim is gone after the run" {
  make_checkout_with_bare_python3_check
  "$PYTHON" -m venv --without-pip "$BATS_TEST_TMPDIR/venv"
  run env PYTHON="$BATS_TEST_TMPDIR/venv/bin/python" \
    "$bare_checkout/scripts/check_all.sh" --only instructions --output "$bare_checkout/full.log"
  assert_success
  # The venv's prefix: a symlink to it would start the base interpreter.
  grep -qxF "prefix=$BATS_TEST_TMPDIR/venv" "$bare_checkout/full.log"
  shim="$(sed -n 's/^python3=//p' "$bare_checkout/full.log")"
  [ -n "$shim" ]
  [ ! -e "$shim" ]
}

@test "PYTHON as a bare command name that is python3 does not start itself" {
  make_checkout_with_bare_python3_check
  local py_bin="$BATS_TEST_TMPDIR/py-bin"
  mkdir "$py_bin"
  ln -s "$(command -v "$PYTHON")" "$py_bin/python3"
  run timeout 60 env PATH="$py_bin:$PATH" PYTHON=python3 \
    "$bare_checkout/scripts/check_all.sh" --only instructions --output "$bare_checkout/full.log"
  assert_success
  grep -q '^prefix=' "$bare_checkout/full.log"
}

# The MISSING line's fix installs zizmor with PYTHON's pip, into PYTHON's
# scripts directory, which need not be on PATH.
@test "a tool that PYTHON's pip installed runs without a PATH change" {
  bare_checkout="$(make_bare_checkout)"
  "$PYTHON" -m venv --without-pip "$BATS_TEST_TMPDIR/venv"
  printf '#!/usr/bin/env bash\necho "zizmor from the venv"\n' >"$BATS_TEST_TMPDIR/venv/bin/zizmor"
  chmod +x "$BATS_TEST_TMPDIR/venv/bin/zizmor"
  run env PATH="$(path_without zizmor)" PYTHON="$BATS_TEST_TMPDIR/venv/bin/python" \
    "$bare_checkout/scripts/check_all.sh" --only zizmor --output "$bare_checkout/full.log"
  assert_success
  assert_line --regexp '^PASS zizmor \([0-9]+s\)$'
  grep -qxF 'zizmor from the venv' "$bare_checkout/full.log"
}

@test "without PYTHON the checks get PATH unchanged" {
  make_checkout_with_bare_python3_check
  # The gate needs a python3 of 3.11 or newer on PATH.
  local py_bin="$BATS_TEST_TMPDIR/py-bin"
  mkdir "$py_bin"
  ln -s "$(command -v "$PYTHON")" "$py_bin/python3"
  run env -u PYTHON PATH="$py_bin:$PATH" \
    "$bare_checkout/scripts/check_all.sh" --only instructions --output "$bare_checkout/full.log"
  assert_success
  grep -qxF "PATH=$py_bin:$PATH" "$bare_checkout/full.log"
}

@test "missing Bats submodules report MISSING with the fix and exit 3" {
  bare_checkout="$(make_bare_checkout)"
  run "$bare_checkout/scripts/check_all.sh" --only bats
  assert_failure 3
  assert_line 'MISSING bats: not installed: bats-submodules (git submodule update --init)'
  assert_line 'summary: 0 failed, 1 missing (bats)'
}

# git push prints only `error: failed to push some refs` after the hook, so the
# hook's last lines must name the cause on their own (an agent reading the tail
# took exit 3 for a network error and retried the push).
@test "exit 3 ends with the missing tools, what exit 3 means, and the fix" {
  "$PYTHON" -m venv --without-pip "$BATS_TEST_TMPDIR/bare"
  bare_python="$BATS_TEST_TMPDIR/bare/bin/python3"
  run env PYTHON="$bare_python" "$CHECK_ALL" --only frontmatter,pytest
  assert_failure 3
  last_lines="$(printf '%s\n' "$output" | tail -n 2)"
  assert_equal "$last_lines" "exit 3: not installed: pyyaml pytest. No check failed; this is not a network error, so retrying will not help.
fix: $bare_python -m pip install -r scripts/check_all.requirements.txt"
}

@test "each missing tool gets its own fix, once per run" {
  bare_checkout="$(make_bare_checkout)"
  "$PYTHON" -m venv --without-pip "$BATS_TEST_TMPDIR/bare"
  bare_python="$BATS_TEST_TMPDIR/bare/bin/python3"
  run env PYTHON="$bare_python" "$bare_checkout/scripts/check_all.sh" --only pytest,bats
  assert_failure 3
  assert_line "MISSING bats: not installed: pyyaml bats-submodules ($bare_python -m pip install -r scripts/check_all.requirements.txt; git submodule update --init)"
  assert_line --partial 'exit 3: not installed: pytest pyyaml bats-submodules.'
  assert_line "fix: $bare_python -m pip install -r scripts/check_all.requirements.txt"
  assert_equal "$(printf '%s\n' "$output" | tail -n 1)" 'fix: git submodule update --init'
}

@test "a failed check does not print the exit 3 explanation" {
  bare_checkout="$(make_bare_checkout)"
  run "$bare_checkout/scripts/check_all.sh" --only instructions,bats
  assert_failure 1
  refute_output --partial 'exit 3:'
}

@test "check_all.sh keeps a check's scratch-repo setup off the hook's GIT_DIR" {
  # From a linked worktree, git hands the pre-push hook an absolute GIT_DIR.
  make_checkout_with_scratch_repo_runner
  make_decoy_repo
  before="$(decoy_config)"
  run env GIT_DIR="$decoy_git_dir" "$bare_checkout/scripts/check_all.sh" --only bats
  # PASS proves the runner ran; MISSING or exit 4 would leave the decoy clean.
  assert_success
  assert_line --regexp '^PASS bats \([0-9]+s\)$'
  assert_equal "$(decoy_config)" "$before"
}

@test "without check_all.sh the scratch-repo setup writes into the hook's GIT_DIR" {
  # Proves the test above can go red, so its pass is not vacuous.
  make_checkout_with_scratch_repo_runner
  make_decoy_repo
  before="$(decoy_config)"
  env GIT_DIR="$decoy_git_dir" "$scratch_repo_runner"
  assert_not_equal "$(decoy_config)" "$before"
}

@test "with GNU parallel the bats check runs one job per core" {
  make_checkout_with_recording_runner
  stub_parallel 'GNU parallel 20231122'
  run env PATH="$stub_path" "$bare_checkout/scripts/check_all.sh" --only bats
  assert_success
  assert_line --regexp '^PASS bats \([0-9]+s\)$'
  cores="$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN)"
  assert_equal "$(cat "$runner_args")" "--jobs $cores test/"
}

@test "without GNU parallel the bats check runs serially and passes" {
  make_checkout_with_recording_runner
  run env PATH="$(path_without parallel)" "$bare_checkout/scripts/check_all.sh" --only bats
  assert_success
  assert_line --regexp '^PASS bats \([0-9]+s\)$'
  assert_equal "$(cat "$runner_args")" "test/"
}

@test "a parallel that is not GNU parallel leaves the bats check serial" {
  # moreutils ships a parallel too; Bats' --jobs cannot drive it.
  make_checkout_with_recording_runner
  stub_parallel 'parallel: invalid option -- -'
  run env PATH="$stub_path" "$bare_checkout/scripts/check_all.sh" --only bats
  assert_success
  assert_equal "$(cat "$runner_args")" "test/"
}

# A tracked repo with the instruction-unicode check and the files its --include
# list names; $1 is written into the skill reference and the review prompt.
make_unicode_checkout() {
  bare_checkout="$(make_bare_checkout)"
  cp "$REPO_ROOT/scripts/maintenance-instruction-unicode.py" "$bare_checkout/scripts/"
  mkdir -p "$bare_checkout/skills/demo/references" "$bare_checkout/skills/demo/agents"
  printf '# Demo\n' >"$bare_checkout/skills/demo/SKILL.md"
  printf 'interface:\n  display_name: Demo\n' >"$bare_checkout/skills/demo/agents/openai.yaml"
  printf 'Step one%s.\n' "$1" >"$bare_checkout/skills/demo/references/steps.md"
  printf 'Review%s the diff.\n' "$1" >"$bare_checkout/scripts/pr_review_prompt.md"
  printf 'Read%s the diff.\n' "$1" >"$bare_checkout/scripts/pr_card_prompt.md"
  printf 'Triage the issue.\n' >"$bare_checkout/scripts/issue_triage_prompt.md"
  printf '# Maintenance\n' >"$bare_checkout/MAINTENANCE.md"
  git -C "$bare_checkout" init -q
  git -C "$bare_checkout" add -A
}

@test "instruction-unicode checks skill references and the Actions agents' prompts" {
  # U+200B, U+202E and a tag character (U+E0041) in files outside the check's
  # default list (issue #772).
  make_unicode_checkout $'\xe2\x80\x8b\xe2\x80\xae\xf3\xa0\x81\x81'
  run "$bare_checkout/scripts/check_all.sh" --only instruction-unicode --tail 40
  assert_failure 1
  assert_line --partial 'FAIL instruction-unicode'
  assert_output --partial 'skills/demo/references/steps.md'
  assert_output --partial 'scripts/pr_review_prompt.md'
  assert_output --partial 'scripts/pr_card_prompt.md'
  refute_output --partial 'issue_triage_prompt.md'
}

@test "instruction-unicode passes the same files without invisible characters" {
  make_unicode_checkout ''
  run "$bare_checkout/scripts/check_all.sh" --only instruction-unicode
  assert_success
  assert_line --regexp '^PASS instruction-unicode \([0-9]+s\)$'
}
