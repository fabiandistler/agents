# ADR-0041: The factory's model calls switch to workload identity federation by a repository variable

## Status

Accepted (2026-12-15). The maintainer asked for it on 2026-12-15: $100 of
API credit should pay for the factory's model runs, and once it is used up
the factory goes back to the subscription. So this is a switch, not a
removal. The same day the maintainer required that going back happen by
itself, with no manual step: every task falls back, and the variable only
forces the subscription. It amends
[ADR-0036](0036-api-key-before-subscription-token.md)'s rejected option
"move the `claude-code-action` tasks to the key too" and the credential of
[ADR-0012](0012-pr-review-on-claude-subscription.md),
[ADR-0013](0013-automated-issue-triage.md) and
[ADR-0014](0014-agent-runs-in-github-actions.md); nothing else.

## Context

Every model task ran on the subscription token `CLAUDE_CODE_OAUTH_TOKEN`:
the implementer, Rework, Retro, Consolidation and the skill audit through
`claude-code-action`, the PR review and the triage through the pinned CLI
(`scripts/pr_review_claude.py`), which tries an optional API key first
(ADR-0036).

Workload identity federation lets a GitHub Actions job pay with API credit
without a stored key: the job's GitHub OIDC token is exchanged for a
short-lived API token under a federation rule of the Claude Console
organization. A manual run in fabiandistler/home succeeded on 2026-12-15
(audience `https://api.anthropic.com`, exchange at `/v1/oauth/token`).

Read at the pinned `claude-code-action` SHA (v1.0.295):

- `action.yml` has the inputs `anthropic_federation_rule_id`,
  `anthropic_organization_id`, `anthropic_service_account_id`,
  `anthropic_workspace_id` and `anthropic_oidc_audience` and passes them to
  Claude Code as the `ANTHROPIC_*` variables of the same names.
- `base-action/src/workload-identity.ts` uses federation only when the rule
  and the organization are set and neither `anthropic_api_key` nor
  `claude_code_oauth_token` is: "The API key/OAuth token takes precedence,
  so federation will not be used." It then writes the OIDC token to a file
  that Claude Code reads (`ANTHROPIC_IDENTITY_TOKEN_FILE`).

The pinned CLI, `@anthropic-ai/claude-code@2.1.321`, reads
`ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`,
`ANTHROPIC_SERVICE_ACCOUNT_ID`, `ANTHROPIC_WORKSPACE_ID` and
`ANTHROPIC_IDENTITY_TOKEN` or `ANTHROPIC_IDENTITY_TOKEN_FILE` from its
environment (strings of its linux-x64 binary, read 2026-12-15). The exchange
refuses an OIDC token it has seen (`jti_reused`), so each CLI process needs
its own.

## Decision

- **The switch is the caller's repository variable
  `ANTHROPIC_FEDERATION_RULE_ID`.** With `ANTHROPIC_ORGANIZATION_ID`,
  `ANTHROPIC_SERVICE_ACCOUNT_ID` and `ANTHROPIC_WORKSPACE_ID` it is read
  from `vars`, never hard-coded: the values are not secret, but each
  repository may use its own rule. Unset or empty, every task runs exactly
  as before.
- **A probe step chooses the credential of each `claude-code-action` task.**
  Right before the model step, on the same condition,
  `scripts/agent_run_credential.py` runs without a model. With the switch
  empty it chooses the subscription. Otherwise it fetches a fresh OIDC token,
  exchanges it at `/v1/oauth/token` as the action will, and asks
  `claude-haiku-5-5`, the cheapest current model, for one output token at
  `/v1/messages`: the cheapest call that the API refuses once the credit is
  used up. Only a successful call chooses API credit, and the probe then
  prints the federation settings as step outputs. Any failure (no OIDC
  token, a refused exchange, a refused call, a network error) chooses the
  subscription and prints nothing; the log names the reason and at most an
  HTTP status, never a token or a response body. The model step's
  federation inputs are those outputs and its token input is
  `${{ !steps.credential.outputs.federation_rule_id &&
  secrets.CLAUDE_CODE_OAUTH_TOKEN || '' }}`, so it gets one credential,
  never both. A model run never starts twice and never stops half-way to
  retry: there is no fallback inside a run.
- **The review and the triage try federation first.** `run_claude` tries,
  in order, federation (when the switch is set), the API key, then the
  token, moving on only when the CLI reports a failed call, as ADR-0036 does
  for the key. Before the federation call it fetches a fresh OIDC token from
  the runner (`ACTIONS_ID_TOKEN_REQUEST_URL`, audience
  `https://api.anthropic.com`) and hands it to the CLI as
  `ANTHROPIC_IDENTITY_TOKEN`; a job without `id-token: write` gets none and
  moves on to the next credential. Each attempt sees only its own
  variables, the CLI never sees the runner's OIDC request variables, and an
  answer that echoes the OIDC token is refused.
- **`id-token: write`** is added to the review and triage jobs and their
  callers; the other model jobs already had it for the App token.

## Considered options

- **Remove the subscription token.** Rejected by the maintainer: the credit
  runs out, and going back must not take a pull request.
- **A stored API key for the action tasks.** A key does not expire and sits
  in every caller repository's secrets; federation needs no secret.
- **Pass both credentials and let the action choose.** The action lets the
  token win, so federation would never run.
- **A fallback to the token inside an action task.** Needs a second model
  step per workflow, and a second run after a partial push is not safe
  without more design. The probe decides before the first run instead.
- **Probe with token counting.** `/v1/messages/count_tokens` is free, but
  its documented errors (read 2026-12-15) name no credit balance, so it
  could pass while every billed call fails.
- **Remove the variable by hand once the credit is used up.** This
  decision's first version; the maintainer asked for no manual step.

## Consequences

- A repository opts in by setting the four variables; the federation rule
  must accept each event's OIDC `sub` (default format for repositories
  created before 2026-07-15): `repo:OWNER/NAME:ref:refs/heads/main` for
  `issues`, `issue_comment`, `schedule`, `workflow_run` and
  `workflow_dispatch` on the default branch. For `pull_request_target`
  GitHub's page names only "a pull request event" as producing
  `repo:OWNER/NAME:pull_request`; which form `pull_request_target` gets is
  not verified, so the rule should accept both. A called workflow's token
  carries the caller's repository and ref.
- When the credit runs out, every task falls back to the subscription by
  itself: an action task through its probe, the review and the triage at
  the cost of one failed call per run. Deleting
  `ANTHROPIC_FEDERATION_RULE_ID` only forces the subscription, for example
  while the federation rule is broken.
- In the review and the triage, a federation call that fails after the
  model ran (an empty answer, output that is not JSON) moves on like a
  credential error, so with all three credentials set one bad answer can
  run the request on each of them and spend each budget, as ADR-0036
  accepts for the key.
- Each action task on federation costs one probe: an exchange and one
  output token of Haiku. A run that starts on the last credit can still
  fail part-way; the next run's probe chooses the subscription. The probe
  and the action exchange tokens of the same job, so the rule treats them
  alike, and each OIDC request mints a new token (no `jti_reused`).
- The probe chooses the subscription for any refusal, so a probe request
  the API rejects for another reason (its model retired, a changed API
  version) keeps the factory on the subscription; the step log names the
  status.
- A caller pinned past this change must grant `id-token: write` to its
  triage and PR review jobs in the same pull request as the bump, or GitHub
  refuses to start the run.
- Any step in the review and triage jobs, the caller's `setup_command`
  included, can mint an OIDC token that the rule accepts. The model there
  has only Read, Grep and Glob. The review and triage jobs can now also
  mint the OIDC token the Claude GitHub App's token exchange accepts, and
  only base-commit code and the caller's `setup_command` run there.
- Whether the maintainer's credit is a Max plan's monthly grant, which the
  help article read in ADR-0036 excludes for the GitHub Action, or prepaid
  API credit is not recorded here; the Console's usage page shows what is
  charged.
