#!/usr/bin/env bats
# The new-smells hook in .pre-commit-config.yaml runs the check runner's own
# new-smells check at commit time. These tests pin that it calls the runner
# (not a reimplementation) and which staged paths trigger it.

load test_helper

setup() {
  common_setup
  CONFIG="$REPO_ROOT/.pre-commit-config.yaml"
}

# Print one field of the new-smells hook, or `<missing>` for an absent field.
hook_field() {
  "$PYTHON" - "$CONFIG" "$1" <<'PY'
import sys

import yaml

config = yaml.safe_load(open(sys.argv[1]))
hooks = [h for repo in config["repos"] for h in repo["hooks"]]
(hook,) = [h for h in hooks if h["id"] == "new-smells"]
print(hook.get(sys.argv[2], "<missing>"))
PY
}

# Print each argument that the new-smells `files:` filter matches.
matching_paths() {
  "$PYTHON" - "$CONFIG" "$@" <<'PY'
import re
import sys

import yaml

config = yaml.safe_load(open(sys.argv[1]))
hooks = [h for repo in config["repos"] for h in repo["hooks"]]
(hook,) = [h for h in hooks if h["id"] == "new-smells"]
pattern = re.compile(hook["files"])
for path in sys.argv[2:]:
    if pattern.search(path):
        print(path)
PY
}

@test "the hook calls the check runner's new-smells check" {
  run hook_field entry
  assert_success
  assert_output 'bash scripts/check_all.sh --only new-smells'
}

@test "the hook runs at commit time without file arguments" {
  run hook_field stages
  assert_output '<missing>'
  run hook_field pass_filenames
  assert_output 'False'
}

@test "the runner lists new-smells, so the hook's entry names a real check" {
  run bash "$REPO_ROOT/scripts/check_all.sh" --list
  assert_success
  assert_line --regexp '^new-smells'
}

@test "a staged Python file, the accepted-findings file or ruff.toml runs the hook" {
  run matching_paths scripts/new_smells.py skills/x/scripts/tool.py \
    .habit-hooks/accepted-findings.json ruff.toml
  assert_success
  assert_output "$(printf '%s\n' scripts/new_smells.py skills/x/scripts/tool.py \
    .habit-hooks/accepted-findings.json ruff.toml)"
}

@test "a commit changing only docs or skills skips the hook" {
  run matching_paths README.md docs/contributing.md skills/x/SKILL.md \
    .habit-hooks/config.toml install.sh
  assert_success
  assert_output ''
}
