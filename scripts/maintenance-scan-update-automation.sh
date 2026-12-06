#!/usr/bin/env bash
# maintenance-scan-update-automation.sh - has_dependabot_config and has_update_automation,
# sourced by maintenance-scan.sh for deps-audit. They live in a file of their own to keep the
# scanner under the token limit of the check-file-tokens hook.
#
# bats-exempt: sourced library, not run on its own; its tests are
# test/maintenance-scan-deps-audit.bats in the repo-maintenance plugin repo.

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
