# Optional callers

Callers a target may add after the stages of the
[factory onboarding](factory-onboarding.md): Retro, the PR issue-link check,
the caller check, the hand-applied follow-up, the review retry and the release. The onboarding check does not require them. Their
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
    uses: fabiandistler/agents/.github/workflows/factory-retro.yml@<SHA> # agents main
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
    uses: fabiandistler/agents/.github/workflows/factory-pr-issue-links.yml@<SHA> # agents main
```

## Caller check

`.github/workflows/caller-check.yml` fails a pull request in which a caller
does not fit the factory workflow it pins, with one line for each missing
permission and each missing or undeclared input or secret. GitHub refuses the
whole run of such a caller, and most callers do not start on the pull request
that bumps their pin. Model-free, no secret. Do not make it a required check:
a pull request without a workflow change never starts it and would wait for it.

```yaml
name: caller-check
on:
  pull_request:
    paths: [".github/workflows/**"]
permissions: {}
jobs:
  caller-check:
    permissions:
      contents: read
    uses: fabiandistler/agents/.github/workflows/factory-caller-check.yml@<SHA> # agents main
```

## Hand-applied follow-up

`.github/workflows/hand-part-follow-up.yml` files one `ready-for-human` issue
for each top-level `##` section ending in "to add by hand" of a merged
implementer pull request, and links it from the original issue. An implementer
run cannot write `.github/workflows/`, `.claude/` or
`.pre-commit-config.yaml`, so its brief asks for that YAML in such a section.
The called job filters on a merged pull request by the Claude GitHub App from
an `agent/issue-` head. A bot merge does not start it
([after a bot merge](pr-review-auto-merge.md#after-a-bot-merge)). Model-free, no
secret.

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
    uses: fabiandistler/agents/.github/workflows/factory-hand-part-follow-up.yml@<SHA> # agents main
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
    uses: fabiandistler/agents/.github/workflows/factory-review-retry.yml@<SHA> # agents main
    with:
      dry_run: ${{ github.event_name == 'workflow_dispatch' && inputs.dry_run }}
```

## Release

`.github/workflows/release.yml`: after a pull request made with the
`release-pr` skill merges, the run tags the merge commit and publishes the
GitHub release once the push's other runs on that commit are green; any
other push ends idle ([ADR-0034](../adr/0034-release-on-merge.md)).
Model-free, no secret: with only the job's `GITHUB_TOKEN`, its tag push and
release start no other workflow. Add it only where all of these hold:

- The repository is versioned at the root: `DESCRIPTION`, a static version
  in `pyproject.toml`, or `VERSION`.
- It is not an R package bound for CRAN, whose tag follows CRAN acceptance.
- No tag- or release-triggered workflow must start, such as a PyPI publish.

Write the default branch for `main`. To opt out, delete the caller: the
skill's `tag` step is manual again. In a private repository the wait for the
checks, up to 60 minutes per release, draws runner minutes.

```yaml
name: release
on:
  push:
    branches: [main]
permissions: {}
jobs:
  release:
    permissions:
      contents: write
      actions: read
    uses: fabiandistler/agents/.github/workflows/factory-release.yml@<SHA> # agents main
```
