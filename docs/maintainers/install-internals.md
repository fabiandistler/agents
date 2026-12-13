# Install internals: Claude cloud sessions

Maintainer material behind [`docs/install.md`](../install.md). It covers what
this repository commits for Claude Code cloud sessions inside it, which parts
are generated, and how to refresh them. The user install path does not need
this page.

## Cloud sessions (`.claude/` in this repo)

Claude Code cloud sessions start from a fresh clone: they never see
`~/.claude/`, and they do not install plugins a repository enables in
`.claude/settings.json`. They do load the plugins enabled on the signed-in
claude.ai account, as `<name>@synced`
([plugin loading](https://code.claude.com/docs/en/plugins/loading#plugins-synced-from-claude-ai)).
So this repo commits what a cloud session in it should have, and keeps the
synced copies of the mirrored plugins off:

| Path | Contents | Maintained by |
| --- | --- | --- |
| `.claude/skills/<name>` | symlinks to this repo's `coding` skills (routers, unrouted skills, command skills) | `scripts/build_project_claude.py` |
| `.claude/agents/*.md` | symlinks to the plugins' subagents, next to the repo's own two | `scripts/build_project_claude.py` |
| `.claude/rules/agents-*.md` | `instructions/` rendered as rules; `paths:` fragments stay path-scoped, and are left out while no tracked file matches; `SKIPPED_FRAGMENTS` in the script lists fragments that never apply here | `scripts/build_project_claude.py` |
| `.claude/skills/<name>` (real dirs) | [mattpocock/skills](https://github.com/mattpocock/skills), its released plugin set plus `chief-of-staff` and `software-factory` from `in-progress/`, pinned in `.claude/vendor/mattpocock-skills/lock.json` | `scripts/vendor_mattpocock_skills.py` |
| `.claude/settings.json` `PreToolUse` entries | the PR merge guard (`scripts/pr_merge_guard.py`) and the Python `Bash(uv init*)` context hook (`scripts/python_init_context.py`) | `scripts/build_project_claude.py` |
| `.claude/settings.json` `enabledPlugins` `<name>@synced: false` | one per plugin the file disables by marketplace id, so an account-synced copy does not list each mirrored skill a second time (#768) | `scripts/build_project_claude.py` |
| rest of `.claude/settings.json` | the `<name>@<marketplace>: false` entries, the SessionStart hook, the `PostToolUse` entry for `Edit\|Write\|MultiEdit` that runs `lint-on-edit.sh` and the `Stop` entry that runs `scripts/habit_on_stop.py` | by hand |
| `scripts/habit_on_stop.py`, `scripts/new_smells.py`, `scripts/accepted_findings.py`, `scripts/check_new_smells.py`, `.habit-hooks/config.toml`, `.habit-hooks/accepted-findings.json` | Stop hook: `new_smells.py` runs ruff's design rules (C901, PLR0913, PLR0915, BLE001) with the max-complexity, max-args and max-statements of the Python baseline block in `instructions/30-python.md` (read through `scripts/python_baseline.py`, passed to ruff as `--config`, so neither `ruff.toml` nor a user-level config shifts them) on the Python files the branch changed and drops findings the fork point already had; the hook blocks the stop with [Habit Hooks](https://github.com/habit-hooks/habit-hooks) coaching guides for the rest, shows each finding's guide once per session (later stops list only smell and location) and keeps that state outside the repository in `$XDG_STATE_HOME/habit-on-stop/<session_id>.json` (default `~/.local/state`); an unusable state location is a hook error. A checkout without the default branch (the factory's depth-1 rework checkout) gets a non-blocking hook error instead. The config only routes guides. The optional accepted-findings file lists design smells the team keeps: each entry names a rule, a file, a function (not a line, so a moved function stays accepted) and a mandatory reason, and the hook drops the matching findings before coaching; an invalid entry makes the hook exit 2 naming it. `accepted_findings.py` owns that file's format for the hook and for the `new-smells` check of `scripts/check_all.sh` (CI, pre-push, and the `new-smells` pre-commit hook, which calls the runner), which runs the same detector, fails with rule, file, line and function of each new finding and with each accepted entry that no longer matches a smell in the working tree, and prints SKIP (exit 3 of `check_new_smells.py`) in a checkout without the default branch; the CI job fetches full history for it. Tested in `scripts/test_check_new_smells.py`, `scripts/test_habit_on_stop.py`, `scripts/test_habit_on_stop_session.py` and `scripts/test_new_smells.py` | by hand |
| `.claude/hooks/session-start.sh` | SessionStart hook (cloud only): installs the pinned check tools into a venv put first on `PATH`, fetches Go via `proxy.golang.org` for the gitleaks hook (the proxy blocks `go.dev`), runs `prek install` and `prek install-hooks` | by hand |
| `.claude/hooks/lint-on-edit.sh` | PostToolUse hook: after each Edit, Write or MultiEdit of a Python file in the project, runs the pinned `ruff-check` (`--fix`) and `ruff-format` hooks through prek twice on that file and shows what the second run still reports; a missing prek is reported, never skipped (#806). Tested in `test/lint_on_edit.bats` | by hand |

## Regenerating the mirror

After changing a skill's frontmatter or an instruction fragment, the prek
commit hooks regenerate the manifest, the router member tables, and `.claude/`
(stage the result and commit again). Without the hooks, run the three
generators in this order:

```sh
python3 scripts/build_manifest.py
python3 scripts/build_routers.py
python3 scripts/build_project_claude.py
```

CI fails on drift (`--check`). The conventions behind those steps are in
[`docs/skill-conventions.md`](../skill-conventions.md); the contributor checklist is
[`docs/contributing.md`](../contributing.md).

Refresh the vendored skills with
`python3 scripts/vendor_mattpocock_skills.py` (optionally `--ref <sha>`).
Upstream skills named in the script's `EXCLUDED` set are never vendored:
`improve-codebase-architecture` is left out because this catalogue forks it
as `improve-codebase` (#492), so cloud sessions offer one such command, not two.
`ask-matt` is left out because it was deleted by hand on 2026-10-13, and a re-run
would bring it back. Pocock's `pr` is vendored again since 2026-10-20 at the
user's request; the catalogue itself still ships no PR-description skill
([`.out-of-scope/pr-description-skill.md`](../../.out-of-scope/pr-description-skill.md)).
`chief-of-staff` and `software-factory` are still in upstream's `in-progress/`
and are vendored anyway (`INCLUDED_IN_PROGRESS`): `chief-of-staff` runs the
long-lived goal sessions recorded in the [wiki](../wiki/index.md);
`software-factory` (user-invoked, vendored on request since 2026-11-10) is the
glossary for designing a software factory. Upstream may change or drop
`in-progress/` skills without notice; a re-run then stops with exit 3.

Locally the same project skills would duplicate the marketplace plugins, so
`.claude/settings.json` switches this repo's plugins (and `mattpocock-skills`)
off for sessions inside this repo only, under both their marketplace id and
their `@synced` id. The vendored `code-review` shadows
Claude Code's built-in skill of that name in this repo.
