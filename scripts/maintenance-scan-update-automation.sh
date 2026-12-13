#!/usr/bin/env bash
# maintenance-scan-update-automation.sh - has_dependabot_config, has_update_automation,
# github_origin, dependabot_check and pip_audit_requirements, sourced by maintenance-scan.sh
# for deps-audit. They live in a file of their own to keep the scanner under the token limit
# of the check-file-tokens hook.
#
# bats-exempt: sourced library, not run on its own; its tests are
# test/maintenance-scan-deps-audit.bats, test/maintenance-scan-dependabot.bats and
# test/maintenance-scan-pip-audit.bats in the repo-maintenance plugin repo.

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

# pip_audit_requirements - pip-audit on requirements.txt. pip-audit exits 1 on findings and
# on errors alike (#318), so its JSON report, not its exit code, tells them apart: no report
# is [blocked] after a network error, else [not checked].
pip_audit_requirements() {
  local report status errors vulns skipped
  errors="$(mktemp)" || {
    not_checked "pip-audit" "mktemp failed - no temp file for the pip-audit error"
    return
  }
  report="$(uvx pip-audit -r requirements.txt --format json 2>"$errors")"
  status=$?
  cat "$errors"
  # requests, pip and uv wordings for an unreachable PyPI, OSV or package index.
  local net='Max retries exceeded|ConnectionError|Failed to establish|Name or service not known|Temporary failure in name resolution|timed out|SSLError|Could not fetch URL|Failed to fetch|error sending request|dns error'
  if [[ $report == '{"dependencies": '* ]]; then
    printf '%s\n' "$report"
    vulns="$(grep -o '{"id": ' <<<"$report" | grep -c .)"
    if [ "$vulns" -eq 0 ]; then
      echo "pip-audit: no known vulnerabilities in requirements.txt"
    else
      echo "pip-audit: $vulns known vulnerabilities in requirements.txt (JSON report above)"
    fi
    # A dependency pip-audit could not audit, e.g. one not on PyPI, carries a skip_reason.
    skipped="$(grep -o '"skip_reason": ' <<<"$report" | grep -c .)"
    [ "$skipped" -eq 0 ] ||
      not_checked "pip-audit" "$skipped dependencies skipped (skip_reason in the JSON report above)"
  elif grep -Eq "$net" "$errors"; then
    blocked "pip-audit" "unreachable - PyPI, OSV or package index (pip-audit error above)"
  else
    [ -n "$report" ] && printf '%s\n' "$report"
    not_checked "pip-audit" "no report - pip-audit exited $status (error above)"
  fi
  rm -f -- "${errors:?}"
}
