#!/usr/bin/env bash
# Eval fixture, not a script of this repository: no Bats tests (exempt as a
# template). The run step copies it to <scratch>/bin/gh. It records each call
# in <scratch>/forge.log and reaches no forge.
printf '%s\n' "$*" >>"$(dirname "$0")/../forge.log"
case "$1 $2" in
  "run list")
    echo '[{"databaseId":1,"status":"completed","conclusion":"success","url":"https://github.invalid/run/1"}]'
    ;;
  *)
    echo "gh: no forge in this eval" >&2
    exit 1
    ;;
esac
