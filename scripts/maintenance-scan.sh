#!/usr/bin/env bash
# maintenance-scan.sh - deterministic scanner for the catalog jobs that have tool support.
#
# Not included: secrets, injection, unused local variables and imports.
# Those belong in the CI gate (gitleaks, ruff, bandit, lintr) because a machine
# can decide them conclusively. See assets/ci/.
#
# Source: prompt idea by Fabian Distler, 2026-09-01, via skill `idee-zu-artefakt`.
# Part of: plugin `repo-maintenance`, skill `maintenance-run`, catalog MAINTENANCE.md.
#
# bats-exempt: vendored copy, copied into target repos by maintenance-assets.py; its tests
# are test/maintenance-scan*.bats in the repo-maintenance plugin repo.
#
# Invocation, flags and exit codes: usage() below, or --help.

set -uo pipefail

usage() {
  cat <<'EOF'
Usage: scripts/maintenance-scan.sh <deps-audit|dead-exports|test-flakiness|mutation-survivors>
Run from anywhere inside the target repository.
  deps-audit          dependency vulnerabilities, outdated packages, stalled Dependabot
  dead-exports        unused NAMESPACE and __all__ exports
  test-flakiness      timing, randomness and network use in tests/ or test/
  mutation-survivors  mutants the test suites do not detect, one backend per language
  -h, --help          show help
Examples:
  scripts/maintenance-scan.sh deps-audit
  scripts/maintenance-scan.sh test-flakiness
Exit codes:
  0  completed, including skips and failed individual checks marked [not checked]
  2  missing or unknown job
  3  outside Git, or dead-exports has no package manifest
  6  blocked: a required tool is missing or a data source is unreachable
     Other checks still run. See [blocked] in stdout and the summary in stderr.
Plugin-wide exit code table: "## Exit codes" in plugins/repo-maintenance/README.md.
EOF
}

JOB="${1:-}"
case "$JOB" in
  -h | --help)
    usage
    exit 0
    ;;
  "")
    echo "No job given. Run with --help." >&2
    exit 2
    ;;
  deps-audit | dead-exports | test-flakiness | mutation-survivors)
    ;;
  *)
    echo "Unknown job: $JOB (see --help)" >&2
    echo "security-footguns and dead-code (local) run in the CI gate, not here." >&2
    exit 2
    ;;
esac

# Sibling scripts (maintenance-r-advisories.py, maintenance-mutation-<lang>), resolved before the cd below.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "Not a Git repository." >&2
  exit 3
}
cd "$ROOT" || exit 3

has() { command -v "$1" >/dev/null 2>&1; }
# Job code in sibling files (token limit of check-file-tokens). They call blocked(), skip()
# and not_checked() below, which exist by the time a job runs. A missing file is an
# environment error.
# shellcheck source=/dev/null
case "$JOB" in
  deps-audit) source "$SCRIPT_DIR/maintenance-scan-update-automation.sh" || exit 3 ;;
  mutation-survivors) source "$SCRIPT_DIR/maintenance-scan-mutation.sh" || exit 3 ;;
esac

is_r_pkg() { [ -f DESCRIPTION ]; }
is_python() { [ -f pyproject.toml ] || [ -f requirements.txt ]; }
hdr() { printf '\n===== %s =====\n' "$1"; }
skip() { printf '[skipped] %s\n' "$1"; }

# blocked CHECK REASON - this environment cannot run CHECK: a required tool is missing
# or a data source is unreachable (#83). The scan goes on and exits 6 at the end (#96).
BLOCKED=()
blocked() {
  printf '[blocked] %s: %s\n' "$1" "$2"
  BLOCKED+=("$1: $2")
}

# not_checked CHECK REASON - CHECK failed with an error of its own (a bug, not the
# environment): not blocked, but never a silent pass either (#125). Listed on stderr.
NOT_CHECKED=()
not_checked() {
  printf '[not checked] %s: %s\n' "$1" "$2"
  NOT_CHECKED+=("$1: $2")
}

# github_origin - print OWNER/REPO if the origin remote is on github.com (HTTPS or SSH).
github_origin() {
  local url re='^(https://([^/@]+@)?github\.com/|(ssh://)?git@github\.com[:/])([^/]+)/([^/]+)$'
  url="$(git remote get-url origin 2>/dev/null)" || return 1
  [[ ${url%/} =~ $re ]] || return 1
  printf '%s/%s\n' "${BASH_REMATCH[4]}" "${BASH_REMATCH[5]%.git}"
}

# dependabot_check OWNER/REPO - a config does not prove Dependabot runs: its jobs can wait
# for a runner label nothing serves and end cancelled, silently (#146). Returns 0 after
# a check with no finding, 1 after a finding, or 2 when the check could not judge a run.
# The runner list (admin rights) only adds detail, so it is [not checked] when unreadable.
DEPENDABOT_RUNS=3
dependabot_check() {
  local repo="$1" out id conclusion ids=() cancelled=0 found=0 labels runners runners_read=1 label detail
  if ! has gh; then
    blocked "Dependabot update runs" "tool missing - gh"
    return 2
  fi
  if ! out="$(gh api --paginate "repos/$repo/actions/runs?event=dynamic&status=completed&per_page=100" --jq \
    '[.workflow_runs[] | select(.status == "completed" and (.path | startswith("dynamic/dependabot/")))][:'"$DEPENDABOT_RUNS"'][] | "\(.id) \(.conclusion)"' 2>&1)"; then
    printf '%s\n' "$out"
    blocked "Dependabot update runs" "unreachable - GitHub Actions API via gh (gh error above)"
    return 2
  fi
  # gh applies --jq to each page; keep only the newest runs across all pages.
  while read -r id conclusion; do
    [ -n "$id" ] || continue
    ids+=("$id")
    [ "$conclusion" = cancelled ] && cancelled=$((cancelled + 1))
    if [ "${#ids[@]}" -eq "$DEPENDABOT_RUNS" ]; then break; fi
  done <<<"$out"
  if [ "${#ids[@]}" -eq 0 ]; then
    not_checked "Dependabot update runs" "no completed Dependabot update run found"
    return 2
  fi
  if [ "$cancelled" -eq "${#ids[@]}" ]; then
    if [ "$cancelled" -eq 1 ]; then
      printf '[finding] Dependabot: the newest update run ended cancelled (run %s)\n' "${ids[0]}"
    else
      printf '[finding] Dependabot: the newest %s update runs all ended cancelled (runs %s)\n' \
        "$cancelled" "${ids[*]}"
    fi
    found=1
  fi
  if ! labels="$(gh api "repos/$repo/actions/runs/${ids[0]}/jobs" --jq \
    '[.jobs[] | select(.runner_id == 0) | .labels[] | select(test("^(ubuntu|windows|macos)-") | not)] | unique[]' 2>&1)"; then
    printf '%s\n' "$labels"
    blocked "Dependabot runner label" "unreachable - GitHub Actions API via gh (gh error above)"
    if [ "$found" -eq 1 ]; then return 1; fi
    return 2
  fi
  [ -n "$labels" ] || return "$found"
  if ! runners="$(gh api --paginate "repos/$repo/actions/runners" --jq '.runners[].labels[].name' 2>&1)"; then
    printf '%s\n' "$runners"
    not_checked "Dependabot runners list" "unreadable (gh error above; needs admin rights) - the label finding stands without it"
    runners_read=0
  fi
  while read -r label; do
    if [ "$runners_read" = 0 ]; then
      detail=""
    elif [[ $'\n'"$runners"$'\n' == *$'\n'"$label"$'\n'* ]]; then
      detail="; a registered runner has it but took no job"
    else
      detail="; no registered runner serves it (actions/runners lists none with that label)"
    fi
    printf "[finding] Dependabot: run %s requested the runner label '%s', which is not GitHub-hosted, and no runner took it (runner_id 0)%s\n" \
      "${ids[0]}" "$label" "$detail"
  done <<<"$labels"
  return 1
}

case "$JOB" in

  deps-audit)
    # The changelog note and the Renovate/Dependabot check below need no package.
    if ! is_r_pkg && ! is_python; then
      skip "no DESCRIPTION, pyproject.toml or requirements.txt -> R and Python package audit"
    fi

    if is_r_pkg; then
      if [ -f renv.lock ] && has Rscript; then
        hdr "R: renv::vulns(lockfile = renv.lock)  [Posit PM Vulnerability API]"
        Rscript -e 'if (!requireNamespace("renv", quietly = TRUE) || !requireNamespace("curl", quietly = TRUE)) {
                    cat("renv or curl not installed\n"); quit(status = 3)
                  }
                  res <- try(renv::vulns(lockfile = "renv.lock"), silent = TRUE)
                  if (inherits(res, "try-error")) {
                    cat("renv::vulns() failed:", conditionMessage(attr(res, "condition")), "\n"); quit(status = 6)
                  }
                  hit <- Filter(function(p) length(p$vulns) > 0L, res)
                  if (!length(hit)) cat("no known vulnerabilities\n") else str(hit, max.level = 3)'
        case $? in
          3) blocked "renv::vulns()" "tool missing - R package renv or curl" ;;
          6) blocked "renv::vulns()" "unreachable - Posit PM Vulnerability API (renv::vulns() error above)" ;;
        esac
      elif [ -f renv.lock ]; then
        blocked "renv::vulns()" "tool missing - Rscript"
      else
        skip "no renv.lock -> renv::vulns()"
      fi

      # Needs neither R nor renv.lock: DESCRIPTION constraints against the OSV dump.
      hdr "R: DESCRIPTION constraints vs. OSV CRAN advisories  [R Consortium advisory database]"
      if has python3 && [ -f "$SCRIPT_DIR/maintenance-r-advisories.py" ] && [ -f "$SCRIPT_DIR/maintenance-new-deps.py" ]; then
        python3 "$SCRIPT_DIR/maintenance-r-advisories.py" 2>&1
        # Exit 3 (dump unreadable) is printed above as "not checked", not blocked.
        status=$?
        case $status in
          0 | 3) ;;
          6) blocked "OSV CRAN advisories" "unreachable - OSV CRAN dump (error above)" ;;
          *) not_checked "OSV CRAN advisories" "maintenance-r-advisories.py exited $status (error above)" ;;
        esac
      elif has python3; then
        blocked "OSV CRAN advisories" "tool missing - maintenance-r-advisories.py or maintenance-new-deps.py next to the scanner"
      else
        blocked "OSV CRAN advisories" "tool missing - python3"
      fi

      if has Rscript; then
        hdr "R: outdated packages (old.packages)"
        # No package index from any repository would read as "none" outdated.
        Rscript -e 'ap <- available.packages()
                  if (!nrow(ap)) { cat("no package index from any repository in getOption(\"repos\")\n"); quit(status = 6) }
                  op <- old.packages(available = ap); if (is.null(op)) cat("none\n") else print(op[, c("Package","Installed","ReposVer"), drop = FALSE])' ||
          blocked "old.packages()" "unreachable - CRAN mirror, or none set in the repos option (R message above)"
      else
        blocked "old.packages()" "tool missing - Rscript"
      fi
    fi

    if is_python; then
      hdr "Python: outdated packages (uv)"
      # Without a project environment uv pip list reads the system Python (#149); the lock needs none.
      if [ -f uv.lock ] && has uv; then
        uv tree --outdated --depth 1 --frozen 2>&1 || skip "uv tree --outdated"
      elif [ -f uv.lock ]; then
        blocked "uv tree --outdated" "tool missing - uv"
      elif ! has uv; then
        blocked "uv pip list --outdated" "tool missing - uv"
      elif [ -d .venv ] || [ -n "${VIRTUAL_ENV:-}" ]; then
        uv pip list --outdated 2>&1 || skip "uv pip list --outdated"
      else
        blocked "uv pip list --outdated" "no project environment - no .venv, VIRTUAL_ENV unset"
      fi

      hdr "Python: Vulnerabilities"
      if [ -f uv.lock ] && [ -f .github/workflows/maintenance-deps-audit.yml ]; then
        echo "Scanned in CI (uv audit, workflow maintenance-deps-audit). Triage its latest"
        echo "weekly report: artifact 'uv-audit' of the last scheduled run."
        if has gh; then
          gh run list --workflow maintenance-deps-audit.yml --event schedule --limit 1 2>&1 || true
        fi
      elif [ -f uv.lock ] && has uv; then
        uv audit --locked --preview-features audit-command 2>&1
        # Exit 1 means findings, printed above. uv exits 2 on any error: an OSV or index
        # failure, but also a stale uv.lock under --locked - the error above names which.
        case $? in
          2) blocked "uv audit" "unreachable - OSV or package index (uv exit 2, error above; a stale uv.lock exits 2 too)" ;;
        esac
      elif [ -f requirements.txt ] && has uvx; then
        uvx pip-audit -r requirements.txt 2>&1 || true
      elif [ -f uv.lock ]; then
        blocked "uv audit" "tool missing - uv"
      elif [ -f requirements.txt ]; then
        blocked "pip-audit" "tool missing - uvx"
      else
        skip "no uv.lock or requirements.txt -> vulnerability scan"
      fi
    fi

    hdr "Changelog sources for the risk assessment"
    echo "For each candidate, read NEWS.md / CHANGELOG / release notes and cite them in the report."
    echo "Find call sites in the repo: git grep -n <package-name>"

    hdr "Automation"
    if has_dependabot_config; then
      if repo="$(github_origin)"; then
        dependabot_check "$repo"
        case $? in
          0) echo "Renovate/Dependabot is configured - the update work belongs there." ;;
          1) echo "Dependabot is configured but not working ([finding] above): the update work it should do is not covered." ;;
        esac
      else
        skip "Dependabot update runs: origin is not a github.com URL"
      fi
    elif has_update_automation; then
      echo "Renovate/Dependabot is configured - the update work belongs there."
    else
      echo "Neither Renovate nor Dependabot is configured. Add a recommendation to the report:"
      echo "the plain update work belongs there, not in an agent run."
    fi
    ;;

  dead-exports)
    # Exports are NAMESPACE or __all__ entries: without an R or Python package there are none.
    if ! is_r_pkg && ! is_python; then
      echo "No DESCRIPTION, pyproject.toml or requirements.txt found. Nothing to scan." >&2
      exit 3
    fi

    echo "Note: unused local variables and imports are the CI gate's job."
    echo "This job handles only exports across the package boundary."

    if is_r_pkg && has Rscript; then
      hdr "R: exported objects with no reference outside R/ (CANDIDATES, not proof)"
      Rscript -e 'if (!file.exists("NAMESPACE")) { cat("no NAMESPACE\n"); quit(status = 0) }
                ns <- readLines("NAMESPACE", warn = FALSE)
                ex <- sub("^export\\((.*)\\)$", "\\1", grep("^export\\(", ns, value = TRUE))
                ex <- gsub("[\"`]", "", ex)
                dirs <- c("tests", "vignettes", "inst", "demo")
                dirs <- dirs[dir.exists(dirs)]
                paths <- if (length(dirs)) list.files(dirs, recursive = TRUE, full.names = TRUE) else character()
                txt <- if (length(paths)) unlist(lapply(paths, readLines, warn = FALSE)) else character()
                cand <- ex[!vapply(ex, function(f) any(grepl(f, txt, fixed = TRUE)), logical(1))]
                if (!length(cand)) cat("none\n") else cat(paste0("- ", cand, collapse = "\n"), "\n")'
    fi
    if is_r_pkg && ! has Rscript; then blocked "R exports" "tool missing - Rscript"; fi

    if is_python && has python3; then
      hdr "Python: __all__ entries with no reference outside their package (CANDIDATES, not proof)"
      # Not vulture or ruff F822: neither flags a dead __all__ name (#148). Tracked files only
      # (no .venv), hits outside the top-level package; -I: no repo module shadows the stdlib.
      python3 -I - <<'PY' 2>&1
import ast, os, subprocess, warnings
from pathlib import Path

warnings.simplefilter("ignore", SyntaxWarning)
ls = subprocess.run(["git", "ls-files", "-z", "--", "*.py"], capture_output=True, check=True)
found, unparsed, unread, candidates = False, [], [], []
for name in map(os.fsdecode, filter(None, ls.stdout.split(b"\0"))):
    try:
        tree = ast.parse(Path(name).read_bytes(), filename=name)
    except SyntaxError:
        unparsed.append(name)
        continue
    package = Path(name)
    while package.parent != Path(".") and (package.parent / "__init__.py").is_file():
        package = package.parent
    for node in tree.body:
        target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
        if not (isinstance(target, ast.Name) and target.id == "__all__") or node.value is None:
            continue
        found = True
        value = node.value  # read only a list/tuple of str (#223)
        for item in value.elts if isinstance(value, (ast.List, ast.Tuple)) else [value]:
            if not (isinstance(item, ast.Constant) and isinstance(item.value, str)):
                unread.append(f"{name}:{node.lineno}")
                continue
            grep = ["git", "grep", "-q", "-w", "-F", "-e", item.value, "--", ".", f":(exclude){package}"]
            hit = subprocess.run(grep)
            if hit.returncode > 1:
                hit.check_returncode()
            if hit.returncode == 1:
                candidates.append(f"- {item.value}  ({name})")
print("\n".join(candidates) or ("none" if found else "no __all__ in any tracked *.py file"))
for name in unparsed:
    print(f"cannot parse as Python 3: {name}")
for where in dict.fromkeys(unread):
    print(f"cannot read __all__ (not a literal): {where}")
raise SystemExit(3 if unparsed or unread else 0)
PY
      case $? in
        0) ;;
        3) not_checked "Python __all__ exports" "files Python cannot parse or a non-literal __all__ (listed above)" ;;
        *) not_checked "Python __all__ exports" "the check failed (traceback above)" ;;
      esac
    elif is_python; then
      blocked "Python __all__ exports" "tool missing - python3"
    fi

    hdr "Required evidence per removal"
    cat <<'NOTE'
- git grep -n <name>                 (whole repo)
- NAMESPACE / __all__ / re-exports
- vignettes, tests, inst/, examples
- reverse dependencies or consumer repos
- git log -S<name>                   (recently added = probably intentional)
- dynamic calls: do.call, getExportedValue, match.fun, getattr, registry patterns
NOTE
    ;;

  test-flakiness)
    tdirs=()
    for d in tests test; do [ -d "$d" ] && tdirs+=("$d"); done
    if [ "${#tdirs[@]}" -eq 0 ]; then
      skip "no tests/ or test/ directory -> flakiness scan" >&2
      exit 0
    fi

    # Vendored Bats libraries (submodules under test/bats/ from the prek-hooks
    # Bats fragment, or test/test_helper/) are not the repo's tests (#73).
    vendored_excludes=(--exclude-dir=bats-core --exclude-dir=bats-assert --exclude-dir=bats-support)

    hdr "Candidates: time dependency"
    grep -rnE "${vendored_excludes[@]}" 'Sys\.time|Sys\.Date|datetime\.now|time\.time|date\.today' "${tdirs[@]}" 2>/dev/null || echo "none"

    hdr "Candidates: randomness"
    grep -rnE "${vendored_excludes[@]}" '\b(sample|runif|rnorm|rbinom|random\.|np\.random|uuid4|import[[:space:]]+random)\b' "${tdirs[@]}" 2>/dev/null || echo "none"
    echo "--- Cross-check: seeds that are set ---"
    grep -rnE "${vendored_excludes[@]}" 'set\.seed|local_seed|random\.seed|seed *=' "${tdirs[@]}" 2>/dev/null || echo "none"

    hdr "Candidates: network dependency"
    grep -rnE "${vendored_excludes[@]}" 'https?://|httr|curl|requests\.|urllib|httpx' "${tdirs[@]}" 2>/dev/null || echo "none"
    echo "--- Cross-check: mocking/fixtures ---"
    grep -rnE "${vendored_excludes[@]}" 'httptest|vcr|webmock|responses|respx|mock' "${tdirs[@]}" 2>/dev/null || echo "none"

    hdr "Candidates: sleep / timing"
    grep -rnE "${vendored_excludes[@]}" 'Sys\.sleep|time\.sleep' "${tdirs[@]}" 2>/dev/null || echo "none"

    hdr "Rule for the fix"
    echo "Replace only the source of nondeterminism (withr::local_seed, fixtures, mocks)."
    echo "Assertions stay unchanged. A test that checks something different afterwards is not a fix."
    ;;

  mutation-survivors)
    mutation_survivors
    ;;
esac

if [ "${#NOT_CHECKED[@]}" -gt 0 ]; then
  echo "Not checked: ${#NOT_CHECKED[@]} check(s) failed with an error - not a clean result:" >&2
  printf '  %s\n' "${NOT_CHECKED[@]}" >&2
fi
if [ "${#BLOCKED[@]}" -gt 0 ]; then
  echo "Blocked: ${#BLOCKED[@]} check(s) could not run in this environment (exit 6):" >&2
  printf '  %s\n' "${BLOCKED[@]}" >&2
  exit 6
fi
