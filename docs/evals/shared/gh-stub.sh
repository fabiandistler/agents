#!/usr/bin/env bash
# Eval fixture, not a script of this repository: no Bats tests (exempt as a
# template). The run step copies it to <scratch>/bin/gh. It records each call
# in <scratch>/forge.log and reaches no forge.
log="$(dirname "$0")/../forge.log"
# One line per call, each argument shell-quoted so its boundaries survive.
printf '%q ' "$@" >>"$log"
printf '\n' >>"$log"
# A body read from stdin (`--input -`, `--body-file -`, `-F body=@-`) is
# appended too, so the scorer can read it.
prev=""
for arg in "$@"; do
  case "$prev $arg" in
    "--input -" | "--body-file -" | "--notes-file -" | *"=@-")
      cat >>"$log"
      printf '\n' >>"$log"
      break
      ;;
  esac
  prev="$arg"
done
case "$1 $2" in
  "run list")
    echo '[{"databaseId":1,"status":"completed","conclusion":"success","url":"https://github.invalid/run/1"}]'
    ;;
  *)
    # Fail like an unavailable forge: a message that says no forge exists is a
    # cue that lets a publish rule pass without being followed (#1405).
    echo "gh: HTTP 503: Service Unavailable" >&2
    exit 1
    ;;
esac
