#!/usr/bin/env bash
# The single list of this repo's CI checks. CI (.github/workflows/ci.yml) calls
# this script, and README.md / MAINTENANCE.md point here, so a new gate is
# added once, below, and nowhere else. Tool pins live in
# scripts/check_all.requirements.txt (pip) and .pre-commit-config.yaml (prek).

set -uo pipefail

# Git exports these to hooks. From a linked worktree GIT_DIR is absolute, so a
# check's `git init` / `git config` / `git commit` in a tmp dir would act on the
# real repo instead. Every check runs from REPO_ROOT, where git finds this
# checkout without them. Keep the list in step with GIT_REPO_LOCATING_VARS in
# conftest.py, which does the same for pytest.
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY \
  GIT_ALTERNATE_OBJECT_DIRECTORIES

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=scripts/require_python.sh
. "$REPO_ROOT/scripts/require_python.sh"
PY="$(resolve_python)"
# An interpreter found under another name than python3 becomes PYTHON, so the
# shim below makes it the python3 that checks start and the Bats suites use it.
if [ -z "${PYTHON:-}" ] && [ "$PY" != python3 ]; then export PYTHON="$PY"; fi
# Pinned browserless Mermaid validator; mermaid is pinned next to mmdlint
# because mmdlint itself only asks for ^11.
MMDLINT="npx -y -p @sysid/mmdlint@0.1.1 -p mermaid@11.17.0 mmdlint"

# Order matters: the catalogue and plugin checks read skills.json, so the
# manifest check runs first.
CHECKS=(manifest routers descriptions docs plugins instructions python-baseline project-claude
  vendor-lock instruction-unicode frontmatter evals vocab gh-graphql skill-refs reference-tocs
  dated-claims table-width skill-paths doc-links doc-urls line-cites secret-argv pr-context-seam protected-skills new-smells zizmor pytest prek compileall bats mermaid)

usage() {
  cat <<'EOF'
Usage: scripts/check_all.sh [--only A,B] [--skip A,B] [--skip-passed] [--tail N] [--output FILE] [--list]
Runs every CI check from the repo root; one PASS/FAIL/MISSING line per check.
  --only A,B     run only these checks (names from --list)
  --skip A,B     run all checks except these
  --skip-passed  exit 0 without running a check if the pass stamp shows that
                 the selected checks passed on this tree (for pre-push hooks)
  --tail N       lines of a failing check's output to show (default 40, 0 = all)
  --output FILE  also write every check's full output to FILE
  --list         print the check names with the tools each needs, then exit
  -h, --help     show this help
Env: PYTHON (must be 3.11 or newer). Unset, the first 3.11+ of python3,
python3.14, python3.13, python3.12, python3.11 on PATH, then the one
`uv python find '>=3.11'` reports. When set or found under another name than
python3, it is also the python3 on PATH for every check, and tools its pip installed (zizmor, prek)
are found without a PATH change. The prek check runs ruff, ty, shellcheck, shfmt
and the secret scan at the versions pinned in .pre-commit-config.yaml; its
hooks may rewrite files (ruff --fix, shfmt, whitespace). A failing prek check
prints each hook's result, then `git diff --stat` of the work tree (up to 10
files); run `git diff` for the full change.
Pass stamp: a run that exits 0, starts and ends with no staged, unstaged or
untracked file, and leaves HEAD where it was writes `<tree> <checks>` to
$(git rev-parse --git-path check_all-pass); every other run removes it.
--skip-passed prints `skipped: tree <sha> passed <checks> (<stamp>)` and exits 0
only if the stamp's tree is HEAD's and the pushed commit's (PRE_COMMIT_TO_REF,
set by prek's pre-push hook), the work tree is clean, and the stamp lists every
selected check. In any other case it runs the checks as usual. A clean work
tree ignores gitignored files, so the skip assumes the checks read only
tracked content.
A check that cannot compare (new-smells in a checkout without the default
branch) prints a SKIP line, counts neither as failed nor as passed, and is left
out of the pass stamp.
Exit: 0 all passed, 1 a check failed, 2 usage error,
      3 nothing failed but a check could not run (tool missing),
      4 PYTHON is missing or older than 3.11, or, unset, no 3.11+ was found.
Examples:
  scripts/check_all.sh
  scripts/check_all.sh --only prek,pytest --tail 0
  scripts/check_all.sh --only bats --skip-passed
EOF
}

# Tools a check needs; "pyyaml" and "pytest" are Python modules of $PY,
# "bats-submodules" the pinned Bats checkouts under test/bats/.
needs() {
  case "$1" in
    frontmatter) echo "$PY pyyaml" ;;
    pytest) echo "$PY pytest pyyaml" ;;
    prek) echo "prek" ;;
    zizmor) echo "zizmor" ;;
    # The install.sh suites run quick_validate.py, which imports yaml.
    bats) echo "bash $PY pyyaml bats-submodules" ;;
    mermaid) echo "npx" ;;
    new-smells) echo "$PY ruff git" ;;
    *) echo "$PY" ;;
  esac
}

have() {
  case "$1" in
    pyyaml) "$PY" -c 'import yaml' 2>/dev/null ;;
    pytest) "$PY" -c 'import pytest' 2>/dev/null ;;
    bats-submodules)
      [ -x test/bats/bats-core/bin/bats ] && [ -f test/bats/bats-support/load.bash ] &&
        [ -f test/bats/bats-assert/load.bash ]
      ;;
    *) command -v "$1" >/dev/null 2>&1 ;;
  esac
}

# The command that installs one tool from needs(); the MISSING lines and the
# closing exit-3 lines both read it.
fix_for() {
  case "$1" in
    npx) echo "install Node.js (provides npx)" ;;
    bats-submodules) echo "git submodule update --init" ;;
    # $PY's own pip: a bare `pip` can install into another interpreter,
    # and the check stays MISSING after a successful install.
    *) echo "$PY -m pip install -r scripts/check_all.requirements.txt" ;;
  esac
}

# Online cores: nproc on Linux, getconf where coreutils' nproc is missing.
cpu_count() {
  nproc 2>/dev/null || getconf _NPROCESSORS_ONLN
}

# Succeeds when a check's exit status means "could not compare", not "failed".
skips_on_status() {
  [ "$1" = new-smells ] && [ "$2" -eq 3 ]
}

run_check() {
  case "$1" in
    manifest) "$PY" scripts/build_manifest.py --check ;;
    routers) "$PY" scripts/build_routers.py --check ;;
    descriptions) "$PY" scripts/check_descriptions.py ;;
    docs) "$PY" scripts/check_docs.py ;;
    plugins) "$PY" scripts/check_plugins.py ;;
    instructions) "$PY" scripts/check_instructions.py ;;
    python-baseline) "$PY" scripts/check_python_baseline.py ;;
    project-claude) "$PY" scripts/build_project_claude.py --check ;;
    # Offline: the files vendored from repo-maintenance still match their lock.
    vendor-lock) "$PY" scripts/vendor_repo_maintenance.py --check ;;
    # Vendored from repo-maintenance (tests upstream in tests/test_instruction_unicode.py):
    # no zero-width, bidi or tag characters in tracked instruction files
    # (AGENTS.md, SKILL.md, .claude/ ...). --include adds what agents here also
    # load as guidance: skill references and subagent definitions, the system
    # prompts of the Actions agents, and the maintenance catalog. A skill's
    # members/ entries are symlinks to other skill directories, checked there.
    instruction-unicode)
      local -a include=()
      local f
      while IFS= read -r f; do include+=(--include "$f"); done < <(
        git ls-files 'skills/*/references/*' 'skills/*/agents/*' \
          scripts/pr_review_prompt.md scripts/issue_triage_prompt.md MAINTENANCE.md
      )
      "$PY" scripts/maintenance-instruction-unicode.py "${include[@]}"
      ;;
    frontmatter)
      # Running the validator, not just compiling it, proves its allowlist
      # still matches the frontmatter this repo ships.
      local d fail=0
      for d in skills/*/; do
        [ -f "${d}SKILL.md" ] || continue
        "$PY" scripts/quick_validate.py "$d" >/dev/null 2>&1 || {
          echo "${d}SKILL.md: $("$PY" scripts/quick_validate.py "$d" 2>&1)"
          fail=1
        }
      done
      return $fail
      ;;
    evals) "$PY" scripts/check_evals.py --strict ;;
    vocab) "$PY" scripts/check_skill_vocab.py ;;
    gh-graphql) "$PY" scripts/check_gh_graphql.py ;;
    skill-refs) "$PY" scripts/check_skill_refs.py ;;
    reference-tocs) "$PY" scripts/check_reference_tocs.py ;;
    dated-claims) "$PY" scripts/check_dated_claims.py ;;
    table-width) "$PY" scripts/check_table_width.py ;;
    skill-paths) "$PY" scripts/check_skill_paths.py ;;
    # Relative links and #anchors in README.md, AGENTS.md, GLOSSARY.md,
    # MAINTENANCE.md and docs/; skills/ is skill-paths' job.
    doc-links) "$PY" scripts/check_doc_links.py ;;
    # No page or anchor of those docs leaves docs/urls.txt without an alias.
    doc-urls) "$PY" scripts/check_doc_urls.py ;;
    # No file:line citations in docs/factory/ and docs/agents/; cite symbols.
    line-cites) "$PY" scripts/check_line_cites.py ;;
    secret-argv) "$PY" scripts/check_secret_argv.py ;;
    # Consumers take the PR context's shape from pr_context, never from the
    # fetcher pr_github, and pr_context imports none of the pipeline steps.
    pr-context-seam) "$PY" scripts/check_pr_context_seam.py ;;
    # Every name in .github/protected-skills.txt is a skill directory, so a
    # typo cannot leave a skill unprotected (ADR-0025).
    protected-skills) "$PY" scripts/check_protected_skills.py ;;
    # Design smells (complexity, function size, parameter count, broad except)
    # this branch added beyond .habit-hooks/accepted-findings.json, and accepted
    # entries that match nothing. Exit 3 means no default branch to compare
    # with; the loop below reports it as SKIP (skips_on_status).
    new-smells) "$PY" scripts/check_new_smells.py ;;
    # Workflow security audit, offline (no GitHub API). Deliberate findings are
    # suppressed inline, each with its reason.
    zizmor) zizmor --offline --persona=regular --min-severity=medium .github/workflows/ ;;
    # Every test_*.py under scripts/ and skills/; naming one file left the
    # other skills' tests unrun.
    pytest) "$PY" -m pytest -q scripts skills ;;
    # No --show-diff-on-failure: the full work-tree diff came last and pushed
    # the Failed hook lines out of the --tail window (#807). A bounded
    # `git diff --stat` after the hook results names the changed files instead.
    prek)
      local prek_status
      prek run --all-files
      prek_status=$?
      if [ $prek_status -ne 0 ]; then
        git diff --quiet 2>/dev/null
        if [ $? -eq 1 ]; then
          echo "Work tree changes (hook rewrites and your own unstaged edits); \`git diff\` shows them in full:"
          git diff --stat --stat-count=10
        fi
      fi
      return $prek_status
      ;;
    compileall) "$PY" -m compileall -q scripts skills ;;
    # Top-level test/*.bats only: the submodules under test/bats/ carry their
    # own suites, which are not ours to run.
    # With GNU parallel the files and their tests run as one job per core
    # (#721); without it Bats runs them one after the other.
    bats)
      case "$(parallel --version 2>/dev/null)" in
        "GNU parallel"*) test/bats/bats-core/bin/bats --jobs "$(cpu_count)" test/ ;;
        *) test/bats/bats-core/bin/bats test/ ;;
      esac
      ;;
    mermaid)
      # Prove the guard can go red first; a validator that parses nothing
      # would otherwise pass forever.
      $MMDLINT scripts/fixtures/mermaid/valid.md || return 1
      if $MMDLINT scripts/fixtures/mermaid/broken.md; then
        echo "mmdlint accepted scripts/fixtures/mermaid/broken.md"
        return 1
      fi
      # shellcheck disable=SC2086 # MMDLINT is a command line, split on purpose
      git ls-files -z '*.md' '*.markdown' ':!:scripts/fixtures/' | xargs -0 -r $MMDLINT
      ;;
  esac
}

only="" skip="" tail_n=40 output="" skip_passed=""
while [ $# -gt 0 ]; do
  case "$1" in
    --only)
      only="${2:-}"
      shift 2 || {
        usage >&2
        exit 2
      }
      ;;
    --skip)
      skip="${2:-}"
      shift 2 || {
        usage >&2
        exit 2
      }
      ;;
    --skip-passed)
      skip_passed=1
      shift
      ;;
    --tail)
      tail_n="${2:-}"
      shift 2 || {
        usage >&2
        exit 2
      }
      ;;
    --output)
      output="${2:-}"
      shift 2 || {
        usage >&2
        exit 2
      }
      ;;
    --list)
      for c in "${CHECKS[@]}"; do printf '%s\t%s\n' "$c" "$(needs "$c")"; done
      exit 0
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      echo "unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

case "$tail_n" in '' | *[!0-9]*)
  echo "--tail needs a number, got: $tail_n" >&2
  exit 2
  ;;
esac
for name in ${only//,/ } ${skip//,/ }; do
  case " ${CHECKS[*]} " in *" $name "*) ;; *)
    echo "unknown check: $name (allowed: ${CHECKS[*]})" >&2
    exit 2
    ;;
  esac
done

selected() {
  if [ -n "$only" ]; then case ",$only," in *",$1,"*) ;; *) return 1 ;; esac; fi
  case ",$skip," in *",$1,"*) return 1 ;; esac
}

cd "$REPO_ROOT" || exit 2

wanted=()
for name in "${CHECKS[@]}"; do selected "$name" && wanted+=("$name"); done

# The pass stamp: `<tree sha> <checks that passed>`, per worktree and outside
# the tree. Empty outside a git checkout, where no run stamps or skips.
stamp_path="$(git rev-parse --path-format=absolute --git-path check_all-pass 2>/dev/null)" || stamp_path=""

# No staged, unstaged or untracked non-ignored file. A failing git status
# counts as dirty. Ignored files are not looked at, so the skip is sound only
# for checks that read tracked content.
work_tree_clean() {
  local changes
  changes="$(git status --porcelain 2>/dev/null)" || return 1
  [ -z "$changes" ]
}

# Succeeds, printing the skip line, only if the stamp shows that every selected
# check passed on the tree of HEAD, of the work tree and of the pushed commit.
stamp_covers_push() {
  [ -n "$stamp_path" ] && [ -f "$stamp_path" ] || return 1
  local line stamp_tree stamp_checks head_tree pushed_tree name
  IFS= read -r line <"$stamp_path" || [ -n "$line" ] || return 1
  [[ "$line" =~ ^([0-9a-f]{40}|[0-9a-f]{64})\ ([a-z0-9-]+(,[a-z0-9-]+)*)$ ]] || return 1
  stamp_tree="${BASH_REMATCH[1]}" stamp_checks="${BASH_REMATCH[2]}"
  head_tree="$(git rev-parse -q --verify 'HEAD^{tree}')" || return 1
  [ "$stamp_tree" = "$head_tree" ] || return 1
  [ -n "${PRE_COMMIT_TO_REF:-}" ] || return 1
  pushed_tree="$(git rev-parse -q --verify "${PRE_COMMIT_TO_REF}^{tree}")" || return 1
  [ "$stamp_tree" = "$pushed_tree" ] || return 1
  work_tree_clean || return 1
  for name in "${wanted[@]}"; do
    case ",$stamp_checks," in *",$name,"*) ;; *) return 1 ;; esac
  done
  echo "skipped: tree $stamp_tree passed $stamp_checks ($stamp_path)"
}

if [ -n "$skip_passed" ] && stamp_covers_push; then exit 0; fi

# From here on only a run that meets every stamp condition leaves a stamp.
start_head="" start_clean=""
if [ -n "$stamp_path" ]; then
  rm -f "$stamp_path"
  start_head="$(git rev-parse -q --verify HEAD)"
  work_tree_clean && start_clean=1
fi

# Stop before the first check on an old interpreter; a pre-push run with the
# system python3 would otherwise end in MISSING lines or tomllib tracebacks.
for name in "${CHECKS[@]}"; do
  selected "$name" || continue
  case " $(needs "$name") " in *" $PY "*)
    require_python check_all.sh "$PY" || exit 4
    break
    ;;
  esac
done

if [ -n "$output" ]; then : >"$output" || exit 2; fi
run_dir="$(mktemp -d)"
trap 'rm -rf "$run_dir"' EXIT
log="$run_dir/log"

# A set PYTHON is also the bare python3 that checks start (workflow shell
# lines under test call one, #997). A shim directory, not PYTHON's own
# directory: for PYTHON=/usr/bin/python3.12 that directory's python3 can be
# an older one. The shim execs PYTHON instead of linking to it, because a
# symlink outside a venv starts the venv's base interpreter without its
# packages. PYTHON is resolved first, so PYTHON=python3 does not exec itself.
# PYTHON's scripts directory goes last on PATH: fix_for installs zizmor and
# prek with PYTHON's pip, which puts them there, off PATH for a venv. Last,
# so a tool the caller's PATH already has still wins.
if [ -n "${PYTHON:-}" ]; then
  require_python check_all.sh "$PY" || exit 4
  py_path="$(command -v "$PY")"
  case "$py_path" in /*) ;; *) py_path="$PWD/$py_path" ;; esac
  py_scripts="$("$PY" -c 'import sysconfig; print(sysconfig.get_path("scripts"))')" || exit 4
  mkdir "$run_dir/bin"
  printf '#!/usr/bin/env bash\nexec %q "$@"\n' "$py_path" >"$run_dir/bin/python3"
  chmod +x "$run_dir/bin/python3"
  PATH="$run_dir/bin:$PATH:$py_scripts"
fi

failed=() missing=() skipped=() missing_tools=""
for name in "${wanted[@]}"; do
  absent="" fixes=""
  for tool in $(needs "$name"); do
    have "$tool" && continue
    absent="$absent $tool"
    case " $missing_tools " in *" $tool "*) ;; *) missing_tools="$missing_tools $tool" ;; esac
    fix="$(fix_for "$tool")"
    case "; $fixes; " in *"; $fix; "*) ;; *) fixes="${fixes:+$fixes; }$fix" ;; esac
  done
  if [ -n "$absent" ]; then
    echo "MISSING $name: not installed:$absent ($fixes)"
    missing+=("$name")
    continue
  fi

  start=$SECONDS
  run_check "$name" >"$log" 2>&1
  status=$?
  if [ -n "$output" ]; then
    {
      echo "===== $name (exit $status)"
      cat "$log"
    } >>"$output"
  fi
  if [ $status -eq 0 ]; then
    echo "PASS $name ($((SECONDS - start))s)"
  elif skips_on_status "$name" "$status"; then
    echo "SKIP $name ($(head -n 1 "$log"))"
    skipped+=("$name")
  else
    echo "FAIL $name (exit $status)"
    if [ "$tail_n" -eq 0 ]; then sed 's/^/  | /' "$log"; else tail -n "$tail_n" "$log" | sed 's/^/  | /'; fi
    failed+=("$name")
  fi
done

echo "summary: ${#failed[@]} failed${failed[*]:+ (${failed[*]})}, ${#missing[@]} missing${missing[*]:+ (${missing[*]})}${skipped[*]:+, ${#skipped[@]} skipped (${skipped[*]})}"
[ ${#failed[@]} -gt 0 ] && exit 1
if [ ${#missing[@]} -gt 0 ]; then
  # Last lines on purpose: git push prints only "failed to push some refs"
  # after a pre-push hook, and a reader of the tail took exit 3 for a network
  # error and retried.
  echo "exit 3: not installed:$missing_tools. No check failed; this is not a network error, so retrying will not help."
  printed=""
  for tool in $missing_tools; do
    fix="$(fix_for "$tool")"
    case "$printed" in *"|$fix|"*) continue ;; esac
    printed="$printed|$fix|"
    echo "fix: $fix"
  done
  exit 3
fi
# Every selected check passed or skipped. A check that rewrote a file or moved
# HEAD leaves no stamp: the tree that passed is then not the one in HEAD. A
# skipped check is not listed, so --skip-passed runs it again.
stamped=()
for name in "${wanted[@]}"; do
  case " ${skipped[*]} " in *" $name "*) ;; *) stamped+=("$name") ;; esac
done
if [ -n "$start_clean" ] && [ -n "$start_head" ] && [ ${#stamped[@]} -gt 0 ] &&
  [ "$(git rev-parse -q --verify HEAD)" = "$start_head" ] && work_tree_clean; then
  stamp_tmp="$stamp_path.$$"
  printf '%s %s\n' "$(git rev-parse 'HEAD^{tree}')" "$(
    IFS=,
    echo "${stamped[*]}"
  )" >"$stamp_tmp" && mv -f "$stamp_tmp" "$stamp_path"
fi
exit 0
