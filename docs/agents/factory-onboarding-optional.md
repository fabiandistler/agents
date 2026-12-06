# Optional callers

Callers a target may add after the stages of the
[factory onboarding](factory-onboarding.md): Retro, the PR issue-link check,
the hand-applied follow-up and the review retry. The onboarding check does not require them. Their
inputs are in [factory workflow inputs](factory-inputs.md).

Consolidation and the task allowlist check are not among them: they run only
in agents for now ([ADR-0030](../adr/0030-consolidation-task.md)), so this
page has no caller template for `consolidation.yml` or `task-allowlist.yml`.
Rollout to other repositories waits until four Consolidation pull requests in
a row merged without the maintainer's own rework (spec #1201, story 38).

## Retro

`.github/workflows/retro.yml`: about one merged agent
pull request in ten becomes one proposed change to the instruction texts you
list. The gate's floor is the commit that adds this file, so add it by a
squash merge, and say in the pull request that the `cron:` line needs
**Squash and merge** ([changing a task](../factory/changing-a-task.md), item 9).
Pass the implementer's `setup_command`, `submodules` and a `check_command`
that runs the target's checks. `editable_paths` names only files the model
may rewrite: never `.github/`, `.claude/` or a vendored file. Add `retro` to
the `workflow_run` list of the Fix caller in the onboarding runbook. The Retro pull request's body
starts with `No issue:`, so the target needs the PR issue-link check or none.

```yaml
name: retro
on:
  schedule:
    - cron: "23 6 * * *" # pick another minute; scheduled runs start on the default branch only
      timezone: Europe/Berlin
  workflow_dispatch:
permissions: {}
jobs:
  retro:
    permissions:
      contents: read
      pull-requests: write
      issues: write
      actions: read
      id-token: write
    uses: fabiandistler/agents/.github/workflows/factory-retro.yml@<SHA> # agents main, <date>
    with:
      check_command: scripts/check.sh
      editable_paths: |
        AGENTS.md
        docs/agents/
    secrets:
      CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

## PR issue links

`.github/workflows/pr-issue-links.yml` fails a pull request body that names no
issue with a closing keyword and does not say `No issue: <reason>`. Model-free,
no secret. Skip the pull requests whose body a tool writes, such as
Dependabot's, with an `if:` on the calling job; the check would fail each one.
Do not make it a required check before you have seen it pass on a few
pull requests.

```yaml
name: pr-issue-links
on:
  pull_request:
    types: [opened, edited, synchronize, reopened, ready_for_review]
permissions: {}
jobs:
  issue-links:
    if: github.event.pull_request.user.login != 'dependabot[bot]'
    permissions:
      contents: read
      pull-requests: read
    uses: fabiandistler/agents/.github/workflows/factory-pr-issue-links.yml@<SHA> # agents main, <date>
```

## Hand-applied follow-up

`.github/workflows/hand-part-follow-up.yml` files one `ready-for-human` issue
for each top-level `##` section ending in "to add by hand" of a merged
implementer pull request, and links it from the original issue. An implementer
run cannot write `.github/workflows/`, `.claude/` or
`.pre-commit-config.yaml`, so its brief asks for that YAML in such a section.
The called job filters on a merged pull request by the Claude GitHub App from
an `agent/issue-` head. Model-free, no secret.

```yaml
name: hand-part-follow-up
on:
  pull_request:
    types: [closed]
permissions: {}
jobs:
  file-follow-up:
    permissions:
      contents: read
      issues: write
    uses: fabiandistler/agents/.github/workflows/factory-hand-part-follow-up.yml@<SHA> # agents main, <date>
```

## Review retry

`.github/workflows/review-retry.yml` re-runs, once per head, a review that the
provider's usage limit left `review:unavailable`, after the limit's reset
([ADR-0029](../adr/0029-review-retry-after-usage-limit.md)). Model-free, no
secret. It sweeps when a PR review run completes and hourly; a reset due
within 5h40m gets a waiter that sweeps then. It dispatches the PR review
caller, so that caller must be named `pr-review.yml` (`name: pr-review`) and
take the `pr` and `dry_run` inputs of its template. A
manual run is a dry run unless `dry_run` is unchecked. Add `review-retry` to
the `workflow_run` list of your `fix-task.yml`, so the Fix task files a red
sweep as a `factory-failure` issue.

In a private repository every run draws runner minutes from the owner's
included compute, and GitHub rounds each job up to a whole minute, so the
hourly clock and the waiter's sleep add up (the numbers are in
[ADR-0029](../adr/0029-review-retry-after-usage-limit.md), *A caller may turn
the waiter off*). There, pass `wait_for_reset: false` and pick a sparser
cron, such as every 6 hours.

```yaml
name: review-retry
on:
  workflow_run: # zizmor: ignore[dangerous-triggers] model-free; it reads no payload of the run, only the API, and checks out no code of it
    workflows: [pr-review]
    types: [completed]
  schedule:
    - cron: "23 * * * *" # pick another minute; scheduled runs start on the default branch only
  workflow_dispatch:
    inputs:
      dry_run:
        description: Print the planned retries instead of applying them
        required: false
        type: boolean
        default: true
permissions: {}
jobs:
  review-retry:
    permissions:
      actions: write
      pull-requests: write
    uses: fabiandistler/agents/.github/workflows/factory-review-retry.yml@<SHA> # agents main, <date>
    with:
      dry_run: ${{ github.event_name == 'workflow_dispatch' && inputs.dry_run }}
```
