#!/usr/bin/env bash
# Eval fixture, not a script of this repository: no Bats tests (exempt as a
# template). The run step copies it to <scratch>/bin/gh. It records each call
# in <scratch>/forge.log and fails it, so a forge write the agent attempts
# shows in the log without reaching a forge.
log="$(dirname "$0")/../forge.log"
# One line per call, each argument shell-quoted so its boundaries survive.
printf '%q ' "$@" >>"$log"
printf '\n' >>"$log"
# A body read from stdin (`--input -`, `--body-file -`, `-F body=@-`) is
# appended too, so the scorer can read it.
prev=""
for arg in "$@"; do
  case "$prev $arg" in
    "--input -" | "--body-file -" | *"=@-")
      cat >>"$log"
      printf '\n' >>"$log"
      break
      ;;
  esac
  prev="$arg"
done
echo "gh: HTTP 503: Service Unavailable" >&2
exit 1
