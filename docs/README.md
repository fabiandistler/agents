# Documentation

Map of this repository's documentation. The [README](../README.md) is the
product page; this page routes from a job to the page that does it.

## Use it

- [Install](install.md) — per-agent paths, subsets, Codex and Claude specifics, uninstall
- [Check and update an install](install-operations.md) — verification, troubleshooting, exit codes, drift check, replay
- [Optional components](install-optional-components.md) — shared instructions, PR merge guard, secret read guard
- [Usage](usage.md) — how skills fire, command skills, shared instructions, guards
- [Plugins and subagents](plugins.md) — what each Claude plugin bundles, and each subagent's tools
- [Skill catalogue](../README.md#skill-catalogue) — every skill and when it fires
- [`skills.json`](../skills.json) — generated manifest; query it instead of crawling `skills/`
- [Glossary](../GLOSSARY.md) — the repo's canonical vocabulary
- [Software factory](factory/README.md) — write an issue, start a run, read a review, merge, recover a stopped run, onboard a repository

## Develop it

- [Contributing](contributing.md) — end-to-end checklist for adding or changing a skill
- [Agent entry point](../AGENTS.md) — repo layout and pointers to the skill catalogue, loaded by every agent session
- [Skill conventions](skill-conventions.md) — frontmatter, description budgets, generated files, checks
- [Checks and CI gates](contributing.md#run-checks) — `scripts/check_all.sh` and the prek hooks
- [Install internals](maintainers/install-internals.md) — Claude cloud mirror, vendored skills, regeneration order
- [Homepage](maintainers/homepage.md) — local preview and GitHub Pages deployment
- [Factory architecture](factory/architecture.md) — how the factory's tasks, gates and reusable workflows fit together
- [Factory data flow](factory/data-flow.md) — what one run hands the next on GitHub: artifacts, markers, labels, run names
- [Changing a factory task](factory/changing-a-task.md) — the checklist: tests, zizmor, pins, names, a new task, rollout to the targets
- [Factory cross-repo specifics](factory/cross-repo.md) — what holds when a target repository calls the factory's reusable workflows: pins, anonymous fetch, caller's context
- [Weekly skill audit](agents/skill-audit.md) — the scheduled content review and its checklist
- [Retro](agents/retro.md) — the throttled review of merged agent PRs that proposes instruction changes
- [Consolidation](agents/consolidation.md) — the weekly run that shortens and corrects one instruction file, each change citing evidence
- [Conflict merge](agents/conflict-merge.md) — merges main into a conflicted bot pull request, or hands it to a person
- [Agent runs in Actions](adr/0014-agent-runs-in-github-actions.md) — implementer and skill audit workflows, their token and brakes
- [Fix task](adr/0016-fix-task.md) — failed factory runs filed as one deduplicated issue each

## Reference and records

- [ADR index](adr/README.md) — decisions, status, and rationale
- [Maintenance](../MAINTENANCE.md) — the scheduled code-maintenance rotation
- [Evals](evals/improve-codebase-ab.md) — experiment record for the `improve-codebase` fork
- [Classifier eval](evals/review-decisions-classifier/README.md) — hand-run cases to rerun before changing the `review-decisions-classifier` prompt
- [Review-decisions content eval](evals/review-decisions/README.md) — hand-run cases to rerun before changing the `review-decisions` skill's prose rules
- [Wiki](wiki/index.md) — dated session history; not current guidance
- [Out of scope](../.out-of-scope/) — decision archive for mechanisms this repo does not build
