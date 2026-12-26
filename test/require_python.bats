#!/usr/bin/env bats
# scripts/require_python.sh: which interpreter the checks use when PYTHON is
# unset, and the exit-4 line check_all.sh prints when none qualifies. Hosts
# whose python3 is 3.9 (RHEL 9) stopped every commit and push hook before
# check_all.sh looked for a newer python3.X.

load test_helper
load check_all_helper

setup() {
  common_setup
  REQUIRE_PYTHON="$REPO_ROOT/scripts/require_python.sh"
  stub_bin="$BATS_TEST_TMPDIR/stub-bin"
  mkdir "$stub_bin"
}

# stub_python NAME old|new: a fake interpreter on $stub_bin that answers the
# version probe as an interpreter older or newer than 3.11 would.
stub_python() {
  local status=1
  [ "$2" = new ] && status=0
  printf '#!/bin/sh\nexit %s\n' "$status" >"$stub_bin/$1"
  chmod +x "$stub_bin/$1"
}

# resolve_with_path PATH [VAR=VALUE...]: run resolve_python with only PATH,
# so no interpreter of the host is found.
# --norc, here and below: with a socket as standard input, as in the shell of
# some agents, a Bash without SHLVL reads bashrc files even for -c, and they may
# put the host's interpreters back on PATH.
resolve_with_path() {
  local path="$1"
  shift
  run env -i PATH="$path" "$@" "$BASH" --norc -c '. "$1"; resolve_python' _ "$REQUIRE_PYTHON"
}

@test "python3 of 3.11 or newer is used even when a versioned name exists" {
  stub_python python3 new
  stub_python python3.12 new
  resolve_with_path "$stub_bin"
  assert_success
  assert_output python3
}

@test "an old python3 falls through to the newest versioned name" {
  stub_python python3 old
  stub_python python3.13 old
  stub_python python3.12 new
  stub_python python3.11 new
  resolve_with_path "$stub_bin"
  assert_success
  assert_output python3.12
}

@test "with no supported name on PATH the interpreter uv finds is used" {
  stub_python python3 old
  stub_python uv-python new
  printf '#!/bin/sh\n[ "$*" = "python find >=3.11" ] && echo %q\n' "$stub_bin/uv-python" >"$stub_bin/uv"
  chmod +x "$stub_bin/uv"
  resolve_with_path "$stub_bin"
  assert_success
  assert_output "$stub_bin/uv-python"
}

@test "with nothing found it prints python3 and require_python names what it tried" {
  stub_python python3 old
  run env -i PATH="$stub_bin" "$BASH" --norc -c \
    '. "$1"; py="$(resolve_python)"; echo "$py"; require_python hook "$py"' _ "$REQUIRE_PYTHON"
  assert_failure 1
  assert_line python3
  assert_line "hook: no Python 3.11 or newer found (tried python3 python3.14 python3.13 python3.12 python3.11 on PATH and \`uv python find '>=3.11'\`); install one, or set PYTHON to its path, e.g. PYTHON=/usr/bin/python3.12"
}

@test "a set PYTHON wins unchecked, and require_python rejects it by name" {
  stub_python python3.12 new
  stub_python old-python old
  run env -i PATH="$stub_bin" PYTHON=old-python "$BASH" --norc -c \
    '. "$1"; py="$(resolve_python)"; echo "$py"; require_python hook "$py"' _ "$REQUIRE_PYTHON"
  assert_failure 1
  assert_line old-python
  assert_line 'hook: PYTHON=old-python is missing or older than 3.11 (needs tomllib); set PYTHON to a Python 3.11 or newer interpreter, e.g. PYTHON=python3.12'
}

@test "check_all.sh runs its checks with a found python3.X when python3 is old" {
  bare_checkout="$(make_bare_checkout)"
  printf 'import sys\nprint("prefix=" + sys.prefix)\n' >"$bare_checkout/scripts/check_instructions.py"
  for name in python3 python3.13 python3.12 python3.11; do stub_python "$name" old; done
  # exec, not a symlink: a symlink to a venv's python starts its base interpreter.
  printf '#!/bin/sh\nexec %q "$@"\n' "$(command -v "$PYTHON")" >"$stub_bin/python3.14"
  chmod +x "$stub_bin/python3.14"
  run env -u PYTHON PATH="$stub_bin:$PATH" \
    "$bare_checkout/scripts/check_all.sh" --only instructions --output "$bare_checkout/full.log"
  assert_success
  grep -qxF "prefix=$("$PYTHON" -c 'import sys; print(sys.prefix)')" "$bare_checkout/full.log"
}

@test "check_all.sh exits 4 with the fix when no 3.11+ is found" {
  for name in python3 python3.14 python3.13 python3.12 python3.11; do stub_python "$name" old; done
  run env -u PYTHON PATH="$stub_bin:$(path_without uv)" \
    "$(make_bare_checkout)/scripts/check_all.sh" --only instructions
  assert_failure 4
  assert_output --partial 'check_all.sh: no Python 3.11 or newer found'
  assert_output --partial 'set PYTHON to its path'
}
