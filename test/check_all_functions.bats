#!/usr/bin/env bats
# scripts/check_all.sh sourced, not run (#1393): setup_python with stubbed
# interpreters on PATH, and the pass stamp's write/read round trip. The CLI
# contract is in check_all.bats, --skip-passed in check_all_stamp.bats.

load test_helper

setup() {
  common_setup
  CHECK_ALL="$REPO_ROOT/scripts/check_all.sh"
  stub_bin="$BATS_TEST_TMPDIR/stub-bin"
  tools_bin="$BATS_TEST_TMPDIR/tools-bin"
  mkdir "$stub_bin" "$tools_bin"
  # Only the commands sourcing check_all.sh and setup_python start, so no
  # interpreter of the host is found.
  local tool
  for tool in dirname mkdir chmod cat; do
    ln -s "$(command -v "$tool")" "$tools_bin/$tool"
  done
  probe_log="$BATS_TEST_TMPDIR/version-probes"
  : >"$probe_log"
}

# stub_python NAME old|new: a fake interpreter on $stub_bin. It answers the
# version probe as an interpreter older or newer than 3.11 would, logging
# each probe to $probe_log, and the sysconfig query with /stub/scripts.
stub_python() {
  local status=1
  [ "$2" = new ] && status=0
  cat >"$stub_bin/$1" <<EOF
#!$BASH
case "\$*" in
  *version_info*) echo "\$0" >>"$probe_log"; exit $status ;;
  *sysconfig*) echo /stub/scripts ;;
esac
EOF
  chmod +x "$stub_bin/$1"
}

# run_setup_python CHECK... [-- VAR=VALUE...]: source check_all.sh with only
# the stubs and tools on PATH, run setup_python for CHECKs, and print PY,
# PYTHON and PATH. --norc: Bash reads bashrc files even for -c when its standard
# input is a socket, as in the shell of some agents, and they change PATH.
run_setup_python() {
  local -a checks=() env_vars=()
  while [ $# -gt 0 ] && [ "$1" != -- ]; do
    checks+=("$1")
    shift
  done
  [ $# -gt 0 ] && shift
  env_vars=("$@")
  run env -i PATH="$stub_bin:$tools_bin" "${env_vars[@]}" "$BASH" --norc -c '
    . "$1"; shim_dir="$2"; shift 2
    setup_python "$shim_dir" "$@" || exit
    echo "PY=$PY"; echo "PYTHON=${PYTHON:-}"; echo "PATH=$PATH"
  ' _ "$CHECK_ALL" "$BATS_TEST_TMPDIR/shim" "${checks[@]}"
}

@test "sourcing check_all.sh defines main and runs no check" {
  run "$BASH" -c '. "$1"; declare -F main setup_python report_missing; echo sourced' _ "$CHECK_ALL"
  assert_success
  assert_output "main
setup_python
report_missing
sourced"
}

@test "setup_python returns 4 and names PYTHON when it is too old" {
  stub_python old-python old
  run_setup_python instructions -- PYTHON=old-python
  assert_failure 4
  assert_output --partial 'check_all.sh: PYTHON=old-python is missing or older than 3.11'
  [ ! -e "$BATS_TEST_TMPDIR/shim" ]
}

@test "setup_python returns 4 and names what it tried when no 3.11+ is found" {
  stub_python python3 old
  run_setup_python instructions
  assert_failure 4
  assert_output --partial 'check_all.sh: no Python 3.11 or newer found'
}

@test "setup_python returns 4 when PYTHON is missing" {
  run_setup_python instructions -- PYTHON="$BATS_TEST_TMPDIR/no-python"
  assert_failure 4
  assert_output --partial "PYTHON=$BATS_TEST_TMPDIR/no-python is missing"
}

@test "setup_python makes a found python3.X the PYTHON behind a python3 shim" {
  stub_python python3 old
  stub_python python3.12 new
  run_setup_python instructions
  assert_success
  assert_line PY=python3.12
  assert_line PYTHON=python3.12
  assert_line "PATH=$BATS_TEST_TMPDIR/shim:$stub_bin:$tools_bin:/stub/scripts"
  run cat "$BATS_TEST_TMPDIR/shim/python3"
  assert_line --partial "exec $stub_bin/python3.12"
}

@test "setup_python checks a set PYTHON's version once" {
  stub_python new-python new
  run_setup_python instructions docs -- PYTHON=new-python
  assert_success
  assert_line PY=new-python
  assert_equal "$(cat "$probe_log")" "$stub_bin/new-python"
}

@test "setup_python neither checks nor shims an old python3 no check needs" {
  stub_python python3 old
  run_setup_python zizmor prek
  assert_success
  assert_line PY=python3
  assert_line PYTHON=
  assert_line "PATH=$stub_bin:$tools_bin"
  [ ! -e "$BATS_TEST_TMPDIR/shim" ]
}

# A git repo with one commit, the stamp helpers sourced into this shell, and
# stamp_path pointing into its git dir.
make_stamp_repo() {
  stamp_repo="$BATS_TEST_TMPDIR/repo"
  git init -q "$stamp_repo"
  printf 'one\n' >"$stamp_repo/tracked.txt"
  git -C "$stamp_repo" add -A
  git -C "$stamp_repo" -c user.name=Test -c user.email=test@example.com commit -qm init
  cd "$stamp_repo" || return 1
  # shellcheck source=scripts/check_all_stamp.sh
  . "$REPO_ROOT/scripts/check_all_stamp.sh"
  stamp_path="$(stamp_location)"
}

@test "stamp_write then stamp_read round-trips HEAD's tree and the checks" {
  make_stamp_repo
  stamp_reset
  stamp_write docs instructions
  stamp_tree="" stamp_checks=""
  stamp_read
  assert_equal "$stamp_tree" "$(git rev-parse 'HEAD^{tree}')"
  assert_equal "$stamp_checks" docs,instructions
}

@test "stamp_reset removes the stamp and stamp_write skips a dirty tree" {
  make_stamp_repo
  stamp_reset
  stamp_write docs
  [ -f "$stamp_path" ]
  stamp_reset
  [ ! -e "$stamp_path" ]
  printf 'two\n' >>tracked.txt
  stamp_write docs
  [ ! -e "$stamp_path" ]
  run stamp_read
  assert_failure
}
