# Changing a factory task

For a developer, usually an agent session, about to change a factory
workflow, a gate or a guard. The [architecture](architecture.md) explains how
the tasks fit together and which brake each part holds; read it first. This
page is the checklist.

A change can pass its tests in agents and still break a target repository
weeks later, when that target's pin is bumped to it. A reusable workflow runs
in three repositories, and a rename or a lost scope fails only where nobody
is watching. So check each layer before you push:

1. **Tests.** Structure tests pin each workflow's scopes, triggers, pins
   and prompt inputs (`scripts/test_*_workflow.py`, `test_pr_workflow_*.py`,
   `test_agent_run_workflows.py`); guard tests are `test_pr_merge_guard.py`,
   `test_default_branch_push_guard.py` and `test_agent_run_settings.py`. Run
   `scripts/check_all.sh`, or `--only pytest,zizmor` while iterating.
2. **zizmor** audits `.github/workflows/` offline. Suppress a deliberate
   finding inline with its reason, as `# zizmor: ignore[dangerous-triggers]`
   does.
3. **Pins.** Every `uses:` names a 40-hex SHA with a `# vX.Y.Z` comment
   (`test_workflow_action_pins.py`). The Claude Code CLI is pinned exactly
   (`factory-pr-review.yml`, step *Install Claude Code*); rerun ADR-0013's
   sandbox check before a bump.
4. **Event text stays data.** Event values reach shells through `env:`, and
   prompts only as validated values and the repository name.
5. **Names are interfaces.** The claim counts runs by the called job's name,
   passed as `--job-name implement` in the prompt and listed by the jobs API
   as `<caller job> / implement`; Rework and Fix match workflow names; the
   event policy names `pr-review.yml`; Fix, Retro and the implementer queue
   read the `run-name`; a renamed job or step files a new Fix issue. The
   handoff protocol module (`factory_handoff.py`) is the one place to change a
   run name, marker, agent branch name, caller workflow file name or issue
   state label; every task imports it from there. The Conflict merge's
   names are its workflow name `conflict-merge` (Fix matches it), its caller
   `conflict-merge.yml`, its markers `conflict-merge` and
   `conflict-merge-handoff`, the artifact `conflict-merge-<pr>` and the
   outcome words in its `outcome.json`, which the `push` and `handoff` jobs
   read. The allowlist check's
   flags are names too: in agents, `factory-task-allowlist.yml` passes its
   own flags to the base commit's `check_task_allowlist.py`. Other branches
   pass before any flag but `--branch` is read, but an `agent/retro-*` or
   `agent/consolidation-*` branch fails on a flag its base does not know. So
   changing such a flag takes two steps: first the script accepts the old
   and the new form, then the workflow switches.
6. **A new task** gets `permissions: {}`, the narrowest job scopes, a
   structure test, and its workflow name in `fix-task.yml` plus its path in
   `factory_failure_policy.WATCHED_WORKFLOWS`. A model step that
   pushes uses `claude-code-action` without `github_token`, on
   `claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}` and no
   federation input: API credit does not cover the action
   ([ADR-0041](../adr/0041-workload-identity-federation.md), amendment of
   2026-12-15; `test_no_action_step_runs_on_api_credit` checks it), writes
   `RUN FAILED: <reason>` into its run summary, is followed by an
   `agent_run_report.py` step, and loads both guards as the implementer does:
   `agent_run_settings.py` renders `agent_run_settings.json` for the action's
   `settings` input (`factory-implementer.yml`, steps *Prepare the check
   command and the guards* and *Implement the issue*). The older
   agents-only tasks rely on the ruleset instead of the push guard; a new
   task should not.
7. **Roll out.** `pull_request_target` runs `main`'s pipeline, so a pull
   request that edits the review is reviewed by the old one. After the merge,
   bump each target (as of 2026-11-14 `fabiandistler/dotfiles` and
   `fabiandistler/repo-maintenance`) to the SHA of agents `main`, which now
   holds your change: all its callers (the
   [caller templates](../agents/factory-onboarding.md#caller-templates) and any
   [optional callers](../agents/factory-onboarding-optional.md)) in one pull
   request, merged there. Dependabot opens it within a week under the conditions
   in [one SHA for all callers](../agents/factory-onboarding.md#one-sha-for-all-callers);
   bump by hand when one does not hold or the change cannot wait. Then run the
   onboarding check; its `pin` line reads `OK` when the template callers pin one
   SHA on agents `main` (it does not read the optional ones):

   ```bash
   gh api repos/fabiandistler/agents/commits/main --jq .sha
   GH_TOKEN=$(gh auth token) python3 scripts/factory_onboarding_check.py --repo OWNER/NAME
   ```

8. **Interactive session needed** for `.github/workflows/`, `.claude/` and
   `.pre-commit-config.yaml`: an implementer run cannot write there. Or write
   a brief that asks the implementer for that YAML in its pull request body,
   for the maintainer to commit, as #847 left `implementer-queue.yml` and
   `factory-implementer-queue.yml`
   ([write limits](../wiki/problems/implementer-write-limits.md)).
9. **Cron lines.** A schedule whose `cron:` line the `claude` account wrote
   never fired; the same schedule ran once a squash merge made the
   maintainer the line's author (#864). So a pull request that adds or changes a `cron:` line says in
   its body that it must be merged with **Squash and merge**; a merge commit
   keeps the agent as the line's author. Changes elsewhere in the file do
   not matter: retro ran although `claude` last changed `retro.yml`.
10. **Docs.** Update the [architecture](architecture.md), this page and the
   source tables in `docs/agents/` in the same pull request.
11. **Criteria and harness.** Read [ADR-0042](../adr/0042-pinned-factory-criteria.md)
    before changing a job prompt. Keep job-specific permissions, input handling
    and output protocol in the harness, and source criteria from the pinned
    checkout. The review loads instruction fragments; before the first pin
    bump to it, a caller removes any agents fragments copied into its
    [standards file](../agents/pr-review-reusable-workflow.md#standards-file).
    The triage loads the vendored triage skill and its agent brief guide, the
    reading card the prompt of the `lesekarte` skill.
    For review severity changes, test first reviews and re-reviews through
    the shared GitHub fake, including an incomplete comparison and the
    verdict carried to publish.

`scripts/pr_*` and `.github/` are `risk:high`, so such a pull request always
waits for the maintainer.

## Keeping this page current

The test file names drift first.
`test_workflow_action_pins.py` and the structure tests fail when a pin or a
scope changes, but no check reads this page's facts (the `line-cites` check
only bans line numbers); re-read it when a check is added to
`scripts/check_all.sh` or a factory workflow gains a job.
