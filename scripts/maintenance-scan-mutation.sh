#!/usr/bin/env bash
# maintenance-scan-mutation.sh - the mutation-survivors job (#236), sourced by
# maintenance-scan.sh, whose blocked(), not_checked(), skip() and SCRIPT_DIR it uses.
#
# bats-exempt: sourced library; its tests are test/maintenance-scan-mutation.bats.
#
# The scanner takes no flags (#187): it computes the scope from git and hands each language
# its files. Its one environment input is MAINTENANCE_NO_FETCH=1 (#393): in a shallow clone
# it then does not run `git fetch --unshallow origin` and blocks the job at once. A backend is an executable maintenance-mutation-<lang> (r, python, bash) next to
# the scanner, called from the repo root as `maintenance-mutation-<lang> BUDGET FILE...`:
# BUDGET is the number of mutants it may plan (its share of the cap), FILE... are source
# files, highest churn first. It runs the unmutated suite itself, mutates temporary copies
# and prints records on stdout (stderr passes through):
#
#   count NAME N            once each: planned, filtered, assertion, crash, timeout,
#                           tool-error, survived (planned = filtered + the five that ran)
#   filtered REASON N       per reason; the N add up to `count filtered`
#   finding FILE LINE MUTATOR CHANGE REPRODUCE
#                           tab-separated, one survivor of the full suite; REPRODUCE may be empty
#   deferred FILE           a FILE it could not fit into BUDGET (whole files only)
#   deferred-red FILE       a FILE whose own tests are red, where the backend runs them per
#                           file: deferred too, and printed as no coverage
#
# Exit 0 = ran. 6 = the tool is not installable ([blocked]); 10 = the baseline suite is red
# or missing ([skipped]), for a backend that runs it per file: for every FILE with tests (a
# red FILE among green ones is `deferred-red`); 11 = a sanity check of its own failed, such
# as the canary ([not checked]). For 6, 10 and 11 the first stdout line is the reason. 127, the
# shell's "command not found" (such as no python3 for the shebang, #311), is [blocked] too. 2 =
# bad arguments, with the usage line on stderr; like any other status, it is [not
# checked]. This file checks the counts, K > 0 and the budget, and sorts the findings.
#
# The R backend treats a timeout as a failed run (#344): muttest's timeout is one budget for
# the whole call, so once a mutant times out no kill count is trusted. It exits 11 ([not
# checked]) and always reports `count timeout 0`; the Python and Bash backends count each
# timed-out mutant and the rest of the run stands.
#
# Scope, in this order: the `- mutation-survivors: <path>` bullets under `## Backlog` in
# MAINTENANCE.md (a stale one prints `[mutation] backlog entry gone: <file>`), the sources
# changed since the last run, the sources of the changed tests (`[mutation] not mapped:
# <test>` for a test with none). The scanner only reads the Backlog. The run writes it: after
# a run it keeps exactly the `[mutation] deferred: <file>` lines as bullets. These cover
# files that did not fit in the budget, files whose own tests were red and files with no
# usable backend result, so they come back even if they never change again.
MUTATION_BUDGET=300
MUTATION_FIRST_RUN_DAYS=30
MUTATION_PRIORITY=()
MUTATION_FINDINGS=()
MUTATION_DEFERRED=()
MUTATION_PLANNED=0

# mutation_survivors - the job: scope, one backend per language within its share of the
# budget, then the sorted findings. Languages run in the order of their first file. Each gets
# what is left of the cap divided by the languages still to run (#303), so the first cannot
# take it all; what one does not plan goes to those after it. A language whose share is 0
# is not run and prints `[mutation] deferred (budget): <lang>, <n> files`.
mutation_survivors() {
  local since budget share remaining path lang languages=() files=()
  if ! mutation_full_history; then
    mutation_read_backlog
    MUTATION_DEFERRED=("${MUTATION_PRIORITY[@]+"${MUTATION_PRIORITY[@]}"}")
    mutation_report
    return 0
  fi
  since="$(mutation_since)"
  mutation_scope "$since"
  if [ "${#MUTATION_PRIORITY[@]}" -eq 0 ]; then
    echo "[mutation] nothing in scope: no source file changed since $since"
    return 0
  fi
  budget="$MUTATION_BUDGET"
  for path in "${MUTATION_PRIORITY[@]}"; do
    lang="$(mutation_language "$path")"
    case " ${languages[*]-} " in *" $lang "*) ;; *) languages+=("$lang") ;; esac
  done
  remaining="${#languages[@]}"
  for lang in "${languages[@]}"; do
    files=()
    for path in "${MUTATION_PRIORITY[@]}"; do
      [ "$(mutation_language "$path")" = "$lang" ] && files+=("$path")
    done
    share=$((budget / remaining))
    remaining=$((remaining - 1))
    MUTATION_PLANNED=0 # stays 0 unless the backend ran and passed the checks
    if [ "$share" -eq 0 ]; then
      echo "[mutation] deferred (budget): $lang, ${#files[@]} files"
      MUTATION_DEFERRED+=("${files[@]}")
    elif mutation_run_backend "$lang" "$share" "${files[@]}"; then
      budget=$((budget - MUTATION_PLANNED))
    else
      MUTATION_DEFERRED+=("${files[@]}")
    fi
  done
  mutation_report
}

# mutation_language FILE - r, python or bash for a source file, nothing for any other file.
mutation_language() {
  case "$1" in
    *.R | *.r) echo r ;;
    *.py) echo python ;;
    *.sh | *.bash) echo bash ;;
  esac
}

# is_test_file FILE - in a test directory, or named like a test of the three languages.
is_test_file() {
  local base="${1##*/}"
  [[ /$1 == */test/* || /$1 == */tests/* || $base == test_* || $base == test-* || $base == *_test.py || $base == *.bats ]]
}

# mutation_full_history - the scope counts commits, so it needs the whole history (#393): a
# shallow clone undercounts them, and its boundary commit lists every file as added. Fetch
# the rest from origin, unless MAINTENANCE_NO_FETCH=1 (the read-only ad-hoc job-runner);
# if that fails or is off, the job is [blocked] and runs no backend. The caller then defers
# the Backlog files as they are, and the run record's output names `shallow clone`, so
# mutation_since keeps the window.
mutation_full_history() {
  [ "$(git rev-parse --is-shallow-repository 2>/dev/null)" = true ] || return 0
  if [ "${MAINTENANCE_NO_FETCH:-}" = 1 ]; then
    blocked mutation-survivors "shallow clone, fetch off (MAINTENANCE_NO_FETCH=1): churn not counted"
    return 1
  fi
  git fetch --quiet --unshallow origin >&2 && return 0
  blocked mutation-survivors "shallow clone, git fetch --unshallow origin failed: churn not counted"
  return 1
}

# mutation_since - the date of the newest run record of the job, else 30 days ago. A record
# whose output names `shallow clone` counted no churn (#393), so it does not move the window.
mutation_since() {
  local record date=""
  for record in maintenance/runs/????-??-??-mutation-survivors.md; do
    [ -f "$record" ] || continue
    grep -q '^- output: .*shallow clone' "$record" && continue
    date="${record#maintenance/runs/}" && date="${date%%-mutation-survivors.md}"
  done
  printf '%s\n' "${date:-$MUTATION_FIRST_RUN_DAYS days ago}"
}

# mutation_is_source FILE - a regular file of one of the three languages that is no test.
mutation_is_source() {
  [ -f "$1" ] && [ ! -L "$1" ] && [ -n "$(mutation_language "$1")" ] && ! is_test_file "$1"
}

# mutation_scope SINCE - set MUTATION_PRIORITY to the files to mutate, each once, in this
# order: the Backlog files, the source files changed since SINCE (the most committed first),
# then the sources that the changed tests map to. Test files and symlinks are no sources.
mutation_scope() {
  local path tests=()
  MUTATION_PRIORITY=()
  mutation_read_backlog
  while IFS= read -r path; do
    [ -f "$path" ] && [ ! -L "$path" ] || continue
    if mutation_is_source "$path"; then
      mutation_enqueue "$path"
    elif mutation_is_test "$path"; then
      tests+=("$path")
    fi
  done < <(git -c core.quotepath=off log --since="$1" --no-merges --diff-filter=AMR --name-only --pretty=format: |
    grep . | LC_ALL=C sort | uniq -c | LC_ALL=C sort -k1,1nr -k2 | sed 's/^ *[0-9]* //')
  mutation_map_tests "${tests[@]+"${tests[@]}"}"
}

# mutation_enqueue FILE - append FILE to MUTATION_PRIORITY unless it is already there.
mutation_enqueue() {
  local queued
  for queued in "${MUTATION_PRIORITY[@]+"${MUTATION_PRIORITY[@]}"}"; do
    [ "$queued" = "$1" ] && return 0
  done
  MUTATION_PRIORITY+=("$1")
}

# mutation_read_backlog - enqueue the `- mutation-survivors: <path>` bullets under
# `## Backlog` in MAINTENANCE.md, in file order. The scanner only reads the Backlog; the run
# writes it (the files of the `deferred` lines). An entry that is no source file any more
# (deleted, renamed, now a symlink or a test) is reported and dropped.
mutation_read_backlog() {
  local line path in_backlog=0
  [ -f MAINTENANCE.md ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    case ${line%$'\r'} in
      "## Backlog" | "## Backlog "*) in_backlog=1 ;;
      "## "*) in_backlog=0 ;;
      "- mutation-survivors: "*)
        [ "$in_backlog" -eq 1 ] || continue
        path="${line#- mutation-survivors: }"
        path="${path%"${path##*[![:space:]]}"}"
        if mutation_is_source "$path"; then
          mutation_enqueue "$path"
        else
          echo "[mutation] backlog entry gone: $path"
        fi
        ;;
    esac
  done <MAINTENANCE.md
}

# mutation_is_test FILE - a test whose source it names: *.bats, test_*.py, *_test.py and
# test_*.R or test-*.R. Helpers in a test directory (conftest.py, test_helper.bash) are not.
mutation_is_test() {
  local base="${1##*/}"
  [[ $base == *.bats || $base == test_*.py || $base == *_test.py || $base == test[_-]*.[Rr] ]]
}

# mutation_map_tests TEST... - enqueue the sources a changed test belongs to: those whose
# file stem is a prefix of the test's stem after it lost `test_` or `test-`
# (`maintenance-scan-dependabot.bats` -> `maintenance-scan.sh`). Print `[mutation] not mapped:
# TEST` for a test that matches no source; every tracked source is a candidate.
mutation_map_tests() {
  local test_file stem source_stem path sources=() hits=() mapped
  [ "$#" -gt 0 ] || return 0
  while IFS= read -r path; do
    if mutation_is_source "$path"; then sources+=("$path"); fi
  done < <(git -c core.quotepath=off ls-files)
  for test_file in "$@"; do
    stem="${test_file##*/}"
    stem="${stem%.*}"
    stem="${stem#test[_-]}"
    mapped=0
    for path in "${sources[@]+"${sources[@]}"}"; do
      source_stem="${path##*/}"
      source_stem="${source_stem%.*}"
      if [ -n "$source_stem" ] && [[ $stem == "$source_stem"* ]]; then
        hits+=("$path")
        mapped=1
      fi
    done
    [ "$mapped" -eq 1 ] || echo "[mutation] not mapped: $test_file"
  done
  while IFS= read -r path; do
    [ -z "$path" ] || mutation_enqueue "$path"
  done < <(printf '%s\n' "${hits[@]+"${hits[@]}"}" | LC_ALL=C sort -u)
}

# mutation_run_backend LANG BUDGET FILE... - run the backend of LANG and mark its outcome. On
# success print its summary line and add its counts, findings and deferrals to the run's.
mutation_run_backend() {
  local lang="$1" budget="$2" backend out status started="$SECONDS" reason
  shift 2
  backend="$SCRIPT_DIR/maintenance-mutation-$lang"
  if [ ! -x "$backend" ]; then
    blocked "$lang" "tool missing - maintenance-mutation-$lang next to the scanner"
    return 1
  fi
  out="$("$backend" "$budget" "$@")"
  status=$?
  reason="${out%%$'\n'*}"
  case $status in
    0)
      mutation_read_records "$lang" "$budget" "$out" "$((SECONDS - started))"
      return $?
      ;;
    6) blocked "$lang" "${reason:-backend blocked}" ;;
    127) blocked "$lang" "tool missing - a command maintenance-mutation-$lang needs (exit 127, error on stderr)" ;;
    10) skip "$lang: ${reason:-baseline suite red or missing}" ;;
    11) not_checked "$lang" "${reason:-backend sanity check failed}" ;;
    *) not_checked "$lang" "backend exited $status" ;;
  esac
  return 1
}

# mutation_read_records LANG BUDGET OUTPUT ELAPSED - parse and check the records of
# a backend that ran; return 1 after marking the language [not checked].
mutation_read_records() {
  local lang="$1" budget="$2" out="$3" elapsed="$4" line
  local count_planned="" count_filtered="" count_assertion="" count_crash="" count_timeout=""
  local count_tool_error="" count_survived="" reason_sum=0 reasons_text="" findings=() deferred=() red=()
  while IFS= read -r line; do
    [ -z "$line" ] || mutation_parse_record "$line" || {
      not_checked "$lang" "backend output malformed"
      return 1
    }
  done <<<"$out"
  local counts=("$count_planned" "$count_filtered" "$count_assertion" "$count_crash" "$count_timeout" "$count_tool_error" "$count_survived")
  [[ ${counts[*]} =~ ^[0-9]+(\ [0-9]+){6}$ ]] || {
    not_checked "$lang" "backend output malformed"
    return 1
  }
  if [ "$count_planned" -gt "$budget" ]; then
    not_checked "$lang" "planned exceeds the mutant budget"
    return 1
  fi
  if [ "$reason_sum" -ne "$count_filtered" ] ||
    [ "$count_planned" -ne $((count_filtered + count_assertion + count_crash + count_timeout + count_tool_error + count_survived)) ]; then
    not_checked "$lang" "counts do not reconcile"
    return 1
  fi
  if [ $((count_assertion + count_crash)) -eq 0 ]; then
    not_checked "$lang" "K = 0 (sanity check failed)"
    return 1
  fi
  printf '[mutation] %s: planned %s | assertion %s | crash %s | timeout %s | tool-error %s | survived %s | filtered %s%s | elapsed %ss\n' \
    "$lang" "$count_planned" "$count_assertion" "$count_crash" "$count_timeout" "$count_tool_error" \
    "$count_survived" "$count_filtered" "${reasons_text:+ ($reasons_text)}" "$elapsed"
  for line in "${red[@]+"${red[@]}"}"; do
    echo "[mutation] deferred (baseline suite red): $line"
  done
  MUTATION_PLANNED="$count_planned"
  MUTATION_FINDINGS+=("${findings[@]+"${findings[@]}"}")
  MUTATION_DEFERRED+=("${deferred[@]+"${deferred[@]}"}")
}

# mutation_parse_record LINE - take one record of a backend into the variables of
# mutation_read_records, which this runs under (bash scoping is dynamic). Return 1 for a
# record that is not in the contract or repeats a count.
mutation_parse_record() {
  local line="$1" kind rest name value file row_line mutator change reproduce
  kind="${line%%[[:space:]]*}"
  rest="${line#"$kind"}"
  rest="${rest#[[:space:]]}"
  case "$kind" in
    count)
      name="${rest%% *}"
      value="${rest#* }"
      [[ $value =~ ^[0-9]+$ ]] || return 1
      case $name in planned | filtered | assertion | crash | timeout | tool-error | survived) ;; *) return 1 ;; esac
      name="count_${name//-/_}"
      [ -z "${!name}" ] || return 1
      printf -v "$name" '%s' "$value"
      ;;
    filtered)
      name="${rest%% *}"
      value="${rest#* }"
      [[ $name =~ ^[a-z][a-z-]*$ && $value =~ ^[0-9]+$ ]] || return 1
      reason_sum=$((reason_sum + value))
      reasons_text+="${reasons_text:+, }$name $value"
      ;;
    finding)
      IFS=$'\t' read -r file row_line mutator change reproduce <<<"$rest"
      [[ -n $file && $row_line =~ ^[0-9]+$ && -n $mutator && -n $change ]] || return 1
      findings+=("$lang"$'\t'"$file"$'\t'"$row_line"$'\t'"$mutator"$'\t'"$change"$'\t'"$reproduce")
      ;;
    deferred) deferred+=("$rest") ;;
    deferred-red)
      deferred+=("$rest")
      red+=("$rest")
      ;;
    *) return 1 ;;
  esac
}

# mutation_report - the sorted findings of all languages and the deferred files.
mutation_report() {
  local path
  if [ "${#MUTATION_FINDINGS[@]}" -gt 0 ]; then
    printf '%s\n' "${MUTATION_FINDINGS[@]}" | LC_ALL=C sort -t $'\t' -k2,2 -k3,3n -k4,4 |
      awk -F'\t' '{ printf "[finding] %s %s:%s %s\n          %s\n", $1, $2, $3, $4, $5
                    if ($6 != "") printf "          reproduce: %s\n", $6 }'
  fi
  for path in "${MUTATION_DEFERRED[@]+"${MUTATION_DEFERRED[@]}"}"; do
    echo "[mutation] deferred: $path"
  done
}
