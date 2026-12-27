#!/usr/bin/env bash
# maintenance-scan-update-automation.sh - the deps-audit job, deps_audit (#380), with
# has_dependabot_config, has_update_automation, github_origin, dependabot_check,
# ci_audit_check, requirements_files and pip_audit_requirements, sourced by maintenance-scan.sh for
# deps-audit. They live in a file of their own to keep the scanner under the token limit
# of the check-file-tokens hook.
#
# bats-exempt: sourced library, not run on its own; its tests are
# test/maintenance-scan-deps-audit.bats, test/maintenance-scan-dependabot.bats,
# test/maintenance-scan-ci-audit.bats and test/maintenance-scan-pip-audit.bats in the
# repo-maintenance plugin repo.

# Both Dependabot file extensions (#102).
has_dependabot_config() { [ -f .github/dependabot.yml ] || [ -f .github/dependabot.yaml ]; }
# has_update_automation - true if Renovate or Dependabot is configured: every
# repository config location Renovate reads (docs.renovatebot.com,
# configuration-options; checked 2026-11-06), the "renovate" key in
# package.json, and Dependabot's config.
has_update_automation() {
  has_dependabot_config && return 0
  local f
  for f in renovate.json renovate.jsonc renovate.json5 \
    .github/renovate.json .github/renovate.jsonc .github/renovate.json5 \
    .gitlab/renovate.json .gitlab/renovate.jsonc .gitlab/renovate.json5 \
    .renovaterc .renovaterc.json .renovaterc.jsonc .renovaterc.json5; do
    [ -f "$f" ] && return 0
  done
  # Bash-only match: deps-audit's Automation check needs no tools (see bare_path in the tests).
  local re='"renovate"[[:space:]]*:'
  [ -f package.json ] && [[ $(<package.json) =~ $re ]]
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

# ci_audit_check OWNER/REPO - the newest completed scheduled run of the CI workflow
# maintenance-deps-audit.yml, read through REST as dependabot_check reads its runs (#443):
# the CI note alone does not show a weekly report exists. A missing gh or a failed query
# is [blocked], no such run [not checked]; else it prints the run's date and conclusion.
ci_audit_check() {
  local check="uv audit in CI" out id created conclusion url
  if ! has gh; then
    blocked "$check" "tool missing - gh"
    return
  fi
  if ! out="$(gh api "repos/$1/actions/workflows/maintenance-deps-audit.yml/runs?event=schedule&status=completed&per_page=1" \
    --jq '.workflow_runs[:1][] | "\(.id) \(.created_at) \(.conclusion) \(.html_url)"' 2>&1)"; then
    printf '%s\n' "$out"
    blocked "$check" "unreachable - GitHub Actions API via gh (gh error above)"
    return
  fi
  read -r id created conclusion url <<<"$out"
  if [ -z "$id" ]; then
    not_checked "$check" "no completed scheduled run of maintenance-deps-audit.yml found"
    return
  fi
  echo "Latest scheduled run: $id, created $created, conclusion $conclusion ($url)"
}

# requirements_files - print, one per line, the pip requirement files at any depth (#374):
# requirements*.txt and *.requirements.txt, tracked or untracked but not ignored, minus those
# in vendored, virtualenv and test-fixture directories, whose pins are not the repo's own.
# A top-level requirements.txt comes first and counts even when ignored, e.g. one that
# uv export or pip-compile writes. Returns git ls-files' status: non-zero means the files
# other than requirements.txt are unlisted, never that there are none.
requirements_files() {
  local f listed status
  # Unquoted non-ASCII names; a name git still quotes (a newline in it) fails the -f test below.
  listed="$(git -c core.quotePath=false ls-files --cached --others --exclude-standard -- \
    ':(glob)**/requirements*.txt' ':(glob)**/*.requirements.txt')"
  status=$?
  [ -f requirements.txt ] && echo requirements.txt
  while IFS= read -r f; do
    [ -f "$f" ] && [ "$f" != requirements.txt ] || continue
    case "/$f" in
      */vendor/* | */vendored/* | */third_party/* | */third-party/* | */node_modules/* | \
        */site-packages/* | */.venv/* | */venv/* | */fixtures/* | */__fixtures__/* | */testdata/*) continue ;;
    esac
    printf '%s\n' "$f"
  done <<<"$listed"
  return "$status"
}

# pip_audit_requirements FILE - pip-audit on the requirement file FILE. pip-audit exits 1 on
# findings and on errors alike (#318), so its JSON report, not its exit code, tells them
# apart: no report is [blocked] after a network error, else [not checked].
pip_audit_requirements() {
  local file="$1" check="pip-audit $1" report status errors vulns skipped
  echo "--- pip-audit -r $file ---"
  errors="$(mktemp)" || {
    not_checked "$check" "mktemp failed - no temp file for the pip-audit error"
    return
  }
  report="$(uvx pip-audit -r "$file" --format json 2>"$errors")"
  status=$?
  cat "$errors"
  # requests, pip and uv wordings for an unreachable PyPI, OSV or package index.
  local net='Max retries exceeded|ConnectionError|Failed to establish|Name or service not known|Temporary failure in name resolution|timed out|SSLError|Could not fetch URL|Failed to fetch|error sending request|dns error'
  if [[ $report == '{"dependencies": '* ]]; then
    printf '%s\n' "$report"
    vulns="$(grep -o '{"id": ' <<<"$report" | grep -c .)"
    if [ "$vulns" -eq 0 ]; then
      echo "pip-audit: no known vulnerabilities in $file"
    else
      echo "pip-audit: $vulns known vulnerabilities in $file (JSON report above)"
    fi
    # A dependency pip-audit could not audit, e.g. one not on PyPI, carries a skip_reason.
    skipped="$(grep -o '"skip_reason": ' <<<"$report" | grep -c .)"
    [ "$skipped" -eq 0 ] ||
      not_checked "$check" "$skipped dependencies skipped (skip_reason in the JSON report above)"
  elif grep -Eq "$net" "$errors"; then
    blocked "$check" "unreachable - PyPI, OSV or package index (pip-audit error above)"
  else
    [ -n "$report" ] && printf '%s\n' "$report"
    not_checked "$check" "no report - pip-audit exited $status (error above)"
  fi
  rm -f -- "${errors:?}"
}

# deps_audit - the deps-audit job: R and Python vulnerability and outdated-package checks, the
# changelog note and the Renovate/Dependabot check. maintenance-scan.sh calls it after its
# helpers (has, hdr, skip, check_status, sibling_has, is_r_pkg, is_python) are defined.
deps_audit() {
  local repo f listed reqs=()
  if ! listed="$(requirements_files)"; then
    not_checked "pip-audit" "git ls-files failed - requirement files other than requirements.txt unlisted (git error on stderr)"
  fi
  while IFS= read -r f; do [ -n "$f" ] && reqs+=("$f"); done <<<"$listed"
  # The changelog note and the Renovate/Dependabot check below need no package.
  if ! is_r_pkg && ! is_python && [ "${#reqs[@]}" -eq 0 ]; then
    skip "no DESCRIPTION, pyproject.toml or requirements*.txt -> R and Python package audit"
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
      check_status $? "renv::vulns()" \
        "3=blocked:tool missing - R package renv or curl" \
        "6=blocked:unreachable - Posit PM Vulnerability API (renv::vulns() error above)" \
        "*=not_checked:renv::vulns() exited {status} (error above)"
    elif [ -f renv.lock ]; then
      blocked "renv::vulns()" "tool missing - Rscript"
    else
      skip "no renv.lock -> renv::vulns()"
    fi

    # Needs neither R nor renv.lock: DESCRIPTION constraints against the OSV dump.
    hdr "R: DESCRIPTION constraints vs. OSV CRAN advisories  [R Consortium advisory database]"
    if has python3 && [ -f "$SCRIPT_DIR/maintenance-r-advisories.py" ] && [ -f "$SCRIPT_DIR/maintenance-new-deps.py" ]; then
      python3 "$SCRIPT_DIR/maintenance-r-advisories.py" 2>&1
      # Exit 3: the dump arrived but could not be read - not blocked, but no pass either (#381).
      check_status $? "OSV CRAN advisories" \
        "3=not_checked:OSV CRAN dump unreadable (error above)" \
        "6=blocked:unreachable - OSV CRAN dump (error above)" \
        "*=not_checked:maintenance-r-advisories.py exited {status} (error above)"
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
                  op <- old.packages(available = ap); if (is.null(op)) cat("none\n") else print(op[, c("Package","Installed","ReposVer"), drop = FALSE])'
      check_status $? "old.packages()" "*=blocked:unreachable - CRAN mirror, or none set in the repos option (R message above)"
    else
      blocked "old.packages()" "tool missing - Rscript"
    fi
  fi

  if is_python || [ "${#reqs[@]}" -gt 0 ]; then
    hdr "Python: outdated packages (uv)"
    # Without a project environment uv pip list reads the system Python (#149); the lock needs none.
    # Requirement files only below the top level pin tools, not a project with an environment.
    if ! is_python; then
      skip "no pyproject.toml or top-level requirements.txt -> outdated Python packages"
    elif [ -f uv.lock ] && has uv; then
      uv tree --outdated --depth 1 --frozen 2>&1
      check_status $? "uv tree --outdated" "*=skip"
    elif [ -f uv.lock ]; then
      blocked "uv tree --outdated" "tool missing - uv"
    elif ! has uv; then
      blocked "uv pip list --outdated" "tool missing - uv"
    elif [ -d .venv ] || [ -n "${VIRTUAL_ENV:-}" ]; then
      uv pip list --outdated 2>&1
      check_status $? "uv pip list --outdated" "*=skip"
    else
      blocked "uv pip list --outdated" "no project environment - no .venv, VIRTUAL_ENV unset"
    fi

    hdr "Python: Vulnerabilities"
    if [ -f uv.lock ] && [ -f .github/workflows/maintenance-deps-audit.yml ]; then
      echo "Scanned in CI (uv audit, workflow maintenance-deps-audit). Triage its latest"
      echo "weekly report: artifact 'uv-audit' of the last scheduled run."
      if repo="$(github_origin)"; then
        ci_audit_check "$repo"
      else
        skip "uv audit in CI: origin is not a github.com URL - no scheduled run to read"
      fi
    elif [ -f uv.lock ] && has uv; then
      uv audit --locked --preview-features audit-command 2>&1
      # Exit 1 means findings, printed above. uv exits 2 on any error: an OSV or index
      # failure, but also a stale uv.lock under --locked - the error above names which.
      check_status $? "uv audit" \
        "1=pass" \
        "2=blocked:unreachable - OSV or package index (uv exit 2, error above; a stale uv.lock exits 2 too)" \
        "*=not_checked:uv audit exited {status} (error above)"
    elif [ "${#reqs[@]}" -gt 0 ] && has uvx; then
      # The scanner checks for deps_audit (#380) first. This guard covers adapted copies
      # that kept deps_audit but omitted the pip-audit helper.
      if sibling_has "pip-audit" 318 pip_audit_requirements; then
        for f in "${reqs[@]}"; do pip_audit_requirements "$f" 2>&1; done
      fi
    elif [ -f uv.lock ]; then
      blocked "uv audit" "tool missing - uv"
    elif [ "${#reqs[@]}" -gt 0 ]; then
      blocked "pip-audit" "tool missing - uvx"
    else
      skip "no uv.lock or requirements*.txt -> vulnerability scan"
    fi
  fi

  hdr "Changelog sources for the risk assessment"
  echo "For each candidate, read NEWS.md / CHANGELOG / release notes and cite them in the report."
  echo "Find call sites in the repo: git grep -n <package-name>"

  hdr "Automation"
  if has_dependabot_config; then
    # The scanner checks for deps_audit (#380) first. This guard covers adapted copies
    # that kept deps_audit but omitted a Dependabot helper.
    if ! sibling_has "Dependabot update runs" 331 github_origin dependabot_check; then
      return 0
    elif repo="$(github_origin)"; then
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
}
