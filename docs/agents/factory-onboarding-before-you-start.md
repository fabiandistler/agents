# Factory onboarding: before you start

What every target of the [factory onboarding](factory-onboarding.md) depends on,
before it adds the [caller templates](factory-onboarding.md#caller-templates).

- **agents stays public.** Every factory job except the triage label fetches
  the factory scripts with an anonymous `git fetch` of
  `job.workflow_repository` at `job.workflow_sha` into `$RUNNER_TEMP/factory`,
  without a credential. Every caller therefore depends on
  `fabiandistler/agents` staying public: made private, every caller's "Fetch
  the factory scripts" step fails.
- **Fixed names.** The Rework and Fix tasks find the other tasks' runs by
  file path and workflow name, so the callers keep the names of the
  templates below: `.github/workflows/pr-review.yml` named `pr-review`,
  `implementer.yml` named `implementer`, `implementer-queue.yml` named
  `implementer-queue`, `issue-triage.yml` named `issue-triage`, `rework.yml`
  named `rework`. Rework serves every same-repository `agent/` branch and
  reads an issue only from `agent/issue-<n>`, the implementer's default
  `branch_prefix`; a prefix outside `agent/` gets no Rework.
- **Default-branch rule.** Merge each caller to the target's default branch
  before its first run. Issue events run the default branch's file anyway
  (`pull_request_target` the base branch's), and the implementer's App token
  exchange checks the calling file, with identical content, against the
  default branch. A caller changed on a branch, a pin bump in an open pull
  request included, gets no App token until it is merged. A
  `401 … Workflow validation failed` from the exchange points here first.
- **Brakes without rulesets.** A private target on GitHub Free has no
  rulesets, so no check can be required
  ([private repos have no rulesets](../wiki/problems/private-repos-no-rulesets.md)).
  The default-branch push guard
  ([#789](https://github.com/fabiandistler/agents/issues/789),
  `scripts/default_branch_push_guard.py`) stops agent pushes to the default
  branch, and the maintainer merges only on green. A public target can require
  its checks with a ruleset and needs an event policy for
  `pull_request_target` ([event policy](pr-review-event-policy.md); ADR-0018,
  "Brakes in target repositories").
