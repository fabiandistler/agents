# Factory workflow inputs

Every `workflow_call` input and secret of the factory's reusable workflows,
with its default and an example value, for the
[caller templates](factory-onboarding.md#caller-templates) of the
[onboarding runbook](factory-onboarding.md). The examples come from the first
targets (fabiandistler/dotfiles#61 and fabiandistler/repo-maintenance#153).

`factory-implementer.yml`:

| Name | Default | Example |
| --- | --- | --- |
| `issue` | `""` | `${{ inputs.issue }}` |
| `check_command` | required | `scripts/maintenance-baseline.sh` |
| `setup_command` | `""` | `pip install -r requirements-dev.txt` |
| `submodules` | `false` | `true` (dotfiles) |
| `python_version` | `"3.12"` | `"3.12"` (dotfiles) |
| `model` | `opus` | `opus` |
| `branch_prefix` | `agent/issue-` | `agent/issue-` |
| `queue_workflow` | `""` | `implementer-queue.yml`, the queue caller; empty: `blocked` and `at-capacity` issues lose `ready-for-agent` |
| `fix_task_workflow` | `""` | `fix-task.yml` (agents; only with a queue caller) |
| secret `CLAUDE_CODE_OAUTH_TOKEN` | required | `${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}` |

`factory-implementer-queue.yml` takes no secret:

| Name | Default | Example |
| --- | --- | --- |
| `workflow_file` | `implementer.yml` | `implementer.yml` |
| `branch_prefix` | `agent/issue-` | the implementer caller's value |
| `python_version` | `"3.12"` | `"3.12"` |
| `dry_run` | `false` | `${{ github.event_name == 'workflow_dispatch' && inputs.dry_run }}` |
| `fix_task_workflow` | `""` | `fix-task.yml`, the implementer caller's value |

`factory-pr-review.yml`; the effect of each input is in the
[input table](pr-review-reusable-workflow.md):

| Name | Default | Example |
| --- | --- | --- |
| `pr` | `""` | `${{ inputs.pr \|\| '' }}` |
| `dry_run` | `true` | `${{ inputs.dry_run != false }}` |
| `skip_head_prefixes` | `""` | `maintenance/` (repo-maintenance) |
| `standards_path` | `""` | `instructions/review-standards.md` (repo-maintenance) |
| `fail_on_unavailable` | `false` | `true` (dotfiles) |
| `quiet_logs` | `false` | `true` (dotfiles) |
| `setup_command` | `""` | `scripts/install-runner-standards.sh` (dotfiles) |
| secret `CLAUDE_CODE_OAUTH_TOKEN` | required | `${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}` |
| secret `ANTHROPIC_API_KEY` | `""`, tried before the token ([ADR-0036](../adr/0036-api-key-before-subscription-token.md)) | `${{ secrets.ANTHROPIC_API_KEY }}` |

`factory-issue-triage.yml`:

| Name | Default | Example |
| --- | --- | --- |
| `issue` | `""` | `${{ inputs.issue }}` |
| `dry_run` | `true` | `${{ github.event_name != 'workflow_dispatch' \|\| inputs.dry_run }}` |
| `setup_command` | `""` | `pip install -r requirements-dev.txt` |
| secret `CLAUDE_CODE_OAUTH_TOKEN` | required | `${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}` |
| secret `ANTHROPIC_API_KEY` | `""`, tried before the token ([ADR-0036](../adr/0036-api-key-before-subscription-token.md)) | `${{ secrets.ANTHROPIC_API_KEY }}` |

`factory-rework.yml`:

| Name | Default | Example |
| --- | --- | --- |
| `pr` | `""` | `${{ inputs.pr }}` |
| `check_command` | required | the implementer caller's value |
| `setup_command` | `""` | the implementer caller's value |
| `submodules` | `false` | `true` (dotfiles) |
| `python_version` | `"3.12"` | `"3.12"` |
| `model` | `opus` | `${{ vars.REWORK_MODEL \|\| 'opus' }}` |
| secret `CLAUDE_CODE_OAUTH_TOKEN` | required | `${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}` |

`factory-retro.yml`; the repository variables `RETRO_EVERY` (pending merges per
retro, empty means 10) and `RETRO_MODEL` (empty means `opus`) are the
caller's:

| Name | Default | Example |
| --- | --- | --- |
| `check_command` | required | `scripts/maintenance-baseline.sh` |
| `editable_paths` | required | one path per line, a trailing `/` for a directory: `AGENTS.md`, `docs/agents/` |
| `setup_command` | `""` | the implementer caller's value |
| `submodules` | `false` | `true` |
| `python_version` | `"3.12"` | `"3.12"` |
| secret `CLAUDE_CODE_OAUTH_TOKEN` | required | `${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}` |

`factory-consolidation.yml` runs only in agents for now (ADR-0030), so it
has no caller template and its examples are agents' `consolidation.yml`. The
repository variable `CONSOLIDATION_MODEL` (empty means `opus`) is the
caller's:

| Name | Default | Example |
| --- | --- | --- |
| `check_command` | required | `scripts/check_all.sh` |
| `editable_paths` | required | one candidate path per line, a trailing `/` for every Markdown file below it: `AGENTS.md`, `docs/agents/`, `skills/` |
| `setup_command` | `""` | `pip install -r scripts/check_all.requirements.txt`, then `prek install` |
| `submodules` | `false` | `true` |
| `python_version` | `"3.12"` | `"3.12"` |
| secret `CLAUDE_CODE_OAUTH_TOKEN` | required | `${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}` |

`factory-task-allowlist.yml` takes no secret and runs only in agents for now
(ADR-0030); its examples are agents' `task-allowlist.yml`:

| Name | Default | Example |
| --- | --- | --- |
| `retro_editable_paths` | required | the Retro caller's `editable_paths`: `AGENTS.md`, `docs/agents/` |
| `consolidation_editable_paths` | `""` | the Consolidation caller's `editable_paths`, each `dir/` written `dir/*.md` (`*` crosses `/`): `AGENTS.md`, `docs/agents/*.md`, `skills/*.md` |
| `python_version` | `"3.12"` | `"3.12"` |

`factory-conflict-merge.yml` runs only in agents for now
([ADR-0040](../adr/0040-conflict-merge-task.md)); its examples are agents'
`conflict-merge.yml`. A push run only plans; a scheduled run and a manual run
with `dry_run: false` fix:

| Name | Default | Example |
| --- | --- | --- |
| `pr` | `""` | `${{ inputs.pr }}`; empty plans every open pull request |
| `dry_run` | `true` | `${{ github.event_name == 'workflow_dispatch' && inputs.dry_run }}` |
| `check_command` | required | the implementer caller's value; it checks each resolution before the bundle |
| `setup_command` | `""` | the implementer caller's value |
| `submodules` | `false` | `true` |
| `python_version` | `"3.12"` | `"3.12"` |
| `model` | `opus` | `${{ vars.CONFLICT_MERGE_MODEL \|\| 'opus' }}` |
| secret `CLAUDE_CODE_OAUTH_TOKEN` | required | `${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}` |

`factory-fix-task.yml`:

| Name | Default | Example |
| --- | --- | --- |
| `run_id` | `""` | `${{ inputs.run_id }}` |
| `dry_run` | `true` | `${{ inputs.dry_run != false }}` |

`factory-review-retry.yml` takes no secret:

| Name | Default | Example |
| --- | --- | --- |
| `dry_run` | `true` | `${{ github.event_name == 'workflow_dispatch' && inputs.dry_run }}` |
| `wait_for_reset` | `true` | `false` in a private repository ([optional callers](factory-onboarding-optional.md#review-retry)) |

`factory-pr-issue-links.yml` and `factory-hand-part-follow-up.yml` take no secret:

| Name | Default | Example |
| --- | --- | --- |
| `python_version` | `"3.12"` | `"3.12"` |

`factory-triage-label.yml` and `factory-release.yml` take no input and no secret.

Optional repository variables of the caller: `PR_REVIEW_MODEL` (the PR
review's model), `ISSUE_TRIAGE_MODEL` (the triage's model) and
`TRIAGE_READY_FOR_AGENT_DAILY_CAP` (a positive integer lets the triage set
`ready-for-agent` on that many issues a day, ADR-0039; unset is off). Leave
`PR_AUTO_MERGE` unset in a target: auto-merge is this repository's alone
(ADR-0011, ADR-0018).

## Workload identity federation

Four optional repository variables of the caller let every model task (the
implementer, Rework, Retro, Consolidation, the skill audit, the PR review and
the triage) spend API credit first, through the job's GitHub OIDC token, and
go back to the subscription token by themselves once it is used up
([ADR-0041](../adr/0041-workload-identity-federation.md)). They are
identifiers from the Claude Console's federation rule, not secrets:

- `ANTHROPIC_FEDERATION_RULE_ID` (`fdrl_...`) is the switch. Set, the tasks
  use federation while it works; unset or empty, they use
  `CLAUDE_CODE_OAUTH_TOKEN` as before. Deleting it is never needed for the
  fallback; it only forces the token, for example while the rule is broken.
- `ANTHROPIC_ORGANIZATION_ID`, the organization UUID, is required with it.
- `ANTHROPIC_SERVICE_ACCOUNT_ID` (`svac_...`) names the service account.
- `ANTHROPIC_WORKSPACE_ID` (`wrkspc_...`) may stay empty when the rule
  targets one workspace.

Keep the `CLAUDE_CODE_OAUTH_TOKEN` secret: the fallback needs it. Before each
`claude-code-action` task, a model-free probe step
(`scripts/agent_run_credential.py`) exchanges an OIDC token and asks the
cheapest model for one output token on it. Only if that succeeds does the
task get federation; otherwise it gets the token, and the step log names the
reason (an HTTP status, never a body). The review and the triage fall back
to `ANTHROPIC_API_KEY`, then the token, after a failed call. Every caller job
that runs a model needs `id-token: write`
([caller templates](factory-onboarding.md#caller-templates)), and the rule's
subject condition must accept the OIDC `sub` of each event the caller runs
on; the list is in ADR-0041.
