# Software factory architecture

For a developer, usually an agent session, about to change a factory task:
how the tasks, their gates and the reusable workflows fit together, and which
brake each part holds. Day-to-day use is in the [user guide](README.md), the
checklist for a change in [changing a task](changing-a-task.md); the
vocabulary (task, run, trigger, brake) is the
[software-factory skill's](../../.claude/skills/software-factory/SKILL.md).
Scripts are under `scripts/` and workflows under `.github/workflows/`.

## Context and goals

Agents act under the maintainer's GitHub account, and agents that merged their
own pull requests produced red-CI merges and reverts (#557, ADR-0011). Yet a
clear issue should not wait for an interactive session. The factory runs
agents unattended in GitHub Actions and bounds every model by model-free code:
a model writes only where a gate, a guard or a human merge stands after it.

Goals: one issue becomes one reviewed pull request; one copy of each task
serves several repositories (ADR-0018). Constraints: one Claude subscription,
shared with interactive use; a personal account, so no organization rulesets
or required workflows; private targets on GitHub Free have no rulesets. Out of
scope: merging (the human), and starting a fix without a person.

## System context

```mermaid
---
title: System Context diagram — software factory
---
flowchart TB
    maintainer["Maintainer<br/>[Person]<br/>Writes issues, adds ready-for-agent, merges"]
    subgraph repos ["Repositories the factory works on"]
        agents["fabiandistler/agents<br/>[Software System, public]<br/>Hosts the factory and calls it with ./"]
        dotfiles["fabiandistler/dotfiles<br/>[Software System, private]<br/>Thin callers"]
        rm["fabiandistler/repo-maintenance<br/>[Software System, private]<br/>Thin callers"]
    end
    factory["Software factory<br/>[Software System]<br/>factory-*.yml, agents-only workflows, scripts/"]
    actions["GitHub Actions<br/>[External]<br/>Runners, OIDC tokens, GITHUB_TOKEN"]
    app["Claude GitHub App<br/>[External]<br/>Installation token per repository"]
    claude["Claude subscription<br/>[External]<br/>Model calls"]
    maintainer -- "Issues, labels, merges [web, gh api]" --> repos
    repos -- "Issue, PR and clock events start runs [workflow_call]" --> factory
    factory -- "Runs on; reads its OIDC token from" --> actions
    factory -- "Trades the OIDC token for a write token [HTTPS]" --> app
    factory -- "Prompts with CLAUDE_CODE_OAUTH_TOKEN, ANTHROPIC_API_KEY or federation [Claude Code CLI]" --> claude
    factory -- "Comments, labels, pushes, PRs, statuses [REST]" --> repos
    classDef person fill:#08427b,color:#fff
    classDef system fill:#1168bd,color:#fff
    classDef external fill:#999999,color:#fff
    class maintainer person
    class factory system
    class agents,dotfiles,rm,actions,app,claude external
```

Key: dark blue a person, blue the system in scope, grey external; arrows
point from the initiator.

Text equivalent: the maintainer works in three repositories, whose issue,
pull request and schedule events start the factory's runs on Actions
runners. A run that pushes has `claude-code-action` trade the job's OIDC
token for a Claude GitHub App installation token for the calling
repository. Every model call uses
the maintainer's Claude subscription through `CLAUDE_CODE_OAUTH_TOKEN`; the
review and the triage first try an optional `ANTHROPIC_API_KEY`, so a Max
plan's monthly API credits pay for them
([ADR-0036](../adr/0036-api-key-before-subscription-token.md)). With the
caller's `ANTHROPIC_FEDERATION_RULE_ID` set, the review and the triage try
API credit through the job's OIDC token before the key; the
`claude-code-action` runs always use the subscription, which the credit
does not cover ([ADR-0041](../adr/0041-workload-identity-federation.md)). Runs
write back with that App token or with the job's `GITHUB_TOKEN`.

## Containers

```mermaid
---
title: Container diagram — software factory
---
flowchart LR
    callers["Caller workflows<br/>[YAML in each repository]<br/>triage-label, issue-triage,<br/>pr-review, implementer,<br/>rework, fix-task, retro,<br/>review-retry, consolidation,<br/>conflict-merge, task-allowlist"]
    subgraph factory ["Software factory, in fabiandistler/agents"]
        tl["factory-triage-label.yml<br/>[reusable]<br/>model-free"]
        it["factory-issue-triage.yml<br/>[reusable]<br/>assess, triage, publish"]
        prr["factory-pr-review.yml<br/>[reusable]<br/>hold, assess, review, publish, release"]
        im["factory-implementer.yml<br/>[reusable]<br/>claim, build, open PR"]
        rw["factory-rework.yml<br/>[reusable]<br/>gate, model round"]
        fx["factory-fix-task.yml<br/>[reusable]<br/>model-free"]
        rt["factory-retro.yml<br/>[reusable]<br/>gate, model"]
        rr["factory-review-retry.yml<br/>[reusable]<br/>model-free"]
        cs["factory-consolidation.yml<br/>[reusable]<br/>gate, model"]
        cm["factory-conflict-merge.yml<br/>[reusable]<br/>gate, fix, push, handoff"]
        ta["factory-task-allowlist.yml<br/>[reusable]<br/>model-free"]
        sa["skill-audit.yml<br/>[agents only]<br/>model"]
        scripts[("scripts/<br/>[Python, stdlib]<br/>gates, policies, guards")]
    end
    callers -- "uses: …@SHA" --> tl & it & prr & im & rw & fx & rt & rr & cs & cm & ta
    tl & it & prr & im & rw & fx & rt & rr & cs & cm & ta -- "anonymous fetch at job.workflow_sha" --> scripts
    prr -- "completed run [workflow_run]" --> rw & rr
    rr -- "dispatches pr-review" --> callers
    sa -- "runs from the checkout" --> scripts
    fx -. "watches failed runs of" .-> callers
    classDef system fill:#1168bd,color:#fff
    classDef external fill:#999999,color:#fff
    class tl,it,prr,im,rw,fx,rt,rr,cs,cm,ta,sa,scripts system
    class callers external
```

Key: blue boxes are the factory's containers, grey the callers; a dashed
arrow is a watch, not a call.

Text equivalent: the **callers** (the
[caller templates](../agents/factory-onboarding.md#caller-templates) and the
[optional callers](../agents/factory-onboarding-optional.md)) hold the
triggers, `permissions: {}`, the scope cap and any secret by name; agents calls
with `./`, a target pins a SHA. Among the reusable workflows they call are
**`factory-triage-label.yml`** (adds
`needs-triage`, no model), **`factory-issue-triage.yml`** (`assess` reads
issues, `triage` holds the model token and no GitHub token, `publish` writes
issues), **`factory-pr-review.yml`** (`hold`, `assess`, `review` with the
model and no write scope, `publish` with write scopes and no model token,
`release`, model-free, which only sets the verdict status) and
**`factory-implementer.yml`** (one model step with the App token, then a
model-free `follow-up` job). **`rework.yml`,
`fix-task.yml` and `retro.yml`** call the reusable `factory-rework.yml`, `factory-fix-task.yml` and
`factory-retro.yml` (Retro since 2026-11-28); **`review-retry.yml`** calls
`factory-review-retry.yml`, which dispatches `pr-review.yml`;
**`consolidation.yml`** calls `factory-consolidation.yml` (a model-free gate,
then one model job that opens an `agent/consolidation-<date>` pull request
for a human merge; ADR-0030); **`conflict-merge.yml`** calls
`factory-conflict-merge.yml`, which merges main into a conflicted bot
PR; only its `push` job holds the App token (ADR-0040);
**`task-allowlist.yml`** calls the model-free
`factory-task-allowlist.yml` on every pull request, which fails an
`agent/retro-*` or `agent/consolidation-*` diff outside its editable paths,
and a Consolidation diff over more than one instruction file or skill
(in agents it fetches the checker at the pull request's base commit, not at
`job.workflow_sha`, so the pull request cannot edit its own judge; while
that base has no checker yet, the check passes with a notice);
**`release.yml`** calls the model-free `factory-release.yml` on each push to
the default branch, whose `release_publish.py` from the `release-pr` skill
tags and releases a release PR's merge (ADR-0034; Fix does not watch it);
**`skill-audit.yml`** runs in agents only and
reads `scripts/` from its own checkout; Fix watches its repository's runs by
workflow name (in agents ten, `fix-task.yml`, trigger `workflow_run`). **`scripts/`** holds the
model-free logic: the claim,
`pr_risk.py`, `pr_publish.py`, the gates and the two guards.
`implementer_queue.py` (#847) dispatches the next waiting issue from
`implementer-queue.yml`, which calls the reusable
`factory-implementer-queue.yml`; after a run it dispatched, the `follow-up`
job's `implementer_follow_up.py` starts the queue and the Fix task (#863),
because such a run starts no `workflow_run`. A queue run that job dispatched
starts none either, so the queue's `report-failure` job runs the same script
to start the Fix task when that run's starter fails (#909). The diagram omits
them and the release workflow.

## Dynamic view: claim to verdict

```mermaid
sequenceDiagram
    title Dynamic view — implementer claim to PR review publish
    actor M as Maintainer
    participant GH as GitHub API
    participant I as implement job
    participant C as implementer_claim.py
    participant R as pr-review jobs
    M->>GH: 1. add ready-for-agent
    GH->>I: 2. issues.labeled, sender not a bot
    I->>I: 3. fetch scripts at job.workflow_sha, render guards
    I->>GH: 4. OIDC token for App token (claude-code-action)
    I->>C: 5. first write: claim once
    C->>GH: 6. pr-exists? no-contract? blocked?
    C->>GH: 7. at-capacity? (working runs, job token)
    C->>GH: 8. create refs/heads/agent/issue-n at the default branch head
    C-->>I: 9. outcome JSON: build only if claimed or reclaimed
    I->>GH: 10. checks green: push, open ready-for-review PR
    GH->>R: 11. pull_request_target (hold on a push)
    R->>R: 12. assess: context, path risk (artifacts)
    R->>R: 13. review: claude -p, read-only base tree (artifact)
    R->>GH: 14. publish: fetch, plan, fetch again, re-plan
    R->>GH: 15. labels, inline review, sticky comment, reviewer, auto-merge, verdict status last
```

Text equivalent: a person's label starts the implement job
(`factory-implementer.yml`, job `implement`, `if:`). It fetches the
scripts at the workflow's
own commit, renders both guards, runs the model-free pre-check
(`implementer_precheck.py`), which ends the run on a claim stop that needs no
write, and otherwise starts `claude-code-action`, which
trades the OIDC token for the App token. The model's first write is
`implementer_claim.py`, which stops with `pr-exists`,
`no-contract`, `blocked` or `at-capacity`, in that order, before any branch
exists (`implementer_claim.claim_branch`). Otherwise it creates the branch at
the head of the repository's default branch. An existing branch (422)
without commits of its own is fast-forwarded to that head (`reclaimed`),
unless a person posted a session claim in the last 24 hours
(`held-by-session`); one with commits goes to a person (`needs-human`). The
model builds, runs the caller's `check_command` and opens a ready-for-review
pull request. `assess` fetches context and classifies risk. `review` asks the
model, with access to the base checkout (ADR-0023). `publish` refetches and
aborts on a moved head or closed PR. Otherwise it writes labels, inline
findings, the sticky verdict, reviewer and auto-merge changes, then sets
`pr-review/verdict` (`pr_plan.plan_publish`). A failed write turns the job red
and withholds the merge signals, except as
[listed](../agents/pr-review-verdict-status.md#guarantees).

## The brakes and why

The implementer holds a token that pushes and opens pull requests, and it
reads issue text anyone can write. Without brakes, a prompt injection in an
issue would become a merged change. Each brake stops one path:

| Brake | What it stops | Where |
| --- | --- | --- |
| Trigger filter | A bot, or the run itself, starting a run from a label | `factory-implementer.yml`, job `implement`, `if:`; any `workflow_dispatch` passes, and the action admits only people and `allowed_bots: github-actions`, the queue's dispatch (#858) |
| Claim outcomes | Building from an outsider's text, on open blockers, beside another run, over a branch with work, or over a session's fresh claim | `implementer_claim.claim_branch`, `implementer_intake.assess`; `agent_run_capacity.MAX_WORKING_RUNS` |
| Merge guard | An agent merging or enabling auto-merge | `pr_merge_guard.py`, loaded by `agent_run_settings.json` and `.claude/settings.json` |
| Push guard | An agent pushing to the default branch | `default_branch_push_guard.py`, loaded by `agent_run_settings.json` in the model step of the implementer, Rework, Retro and Consolidation |
| Prompt hard limits | Labels, branches and files outside the task | the `prompt:` of each model step |
| App token | Writes to `.github/workflows/` | the App's permissions (ADR-0014) |
| Headless Claude Code | Writes to `.claude/` and `.pre-commit-config.yaml` | observed, cause inferred ([wiki](../wiki/problems/implementer-write-limits.md)) |
| Credential split | A model holding a write token in the review or the triage | separate jobs joined by artifacts |
| Risk labels | Auto-merge of anything but low-risk docs, small edits to unprotected skills and, under `PR_AUTO_MERGE=medium`, the medium tier | `pr_risk.PATH_RULES`, `pr_risk_skills.small_skill_edits`, `pr_auto_merge.MEDIUM_TIER_LABELS`; the model may only raise the risk |
| Verdict status | A merge before the head's review is published | `pr_verdict_status.CONTEXT`; green unless the review gate holds it |
| Ruleset | A merge on red checks, a push to `main` | ruleset `default`, agents only |
| Rework cap | Endless fix rounds | `rework_policy.MAX_REWORK_ROUNDS` |
| Human merge | Everything above failing at once | the maintainer |

Why the App token at all: pushes and pull requests made with `GITHUB_TOKEN`
start no workflow, so CI, the required checks and the review would never run
(ADR-0014). Since 2026-12-06 the ruleset requires six checks,
`pr-review/verdict` and the task allowlist check `allowlist / allowlist`
(ADR-0030) among them
([runbook setup step 6](../agents/pr-review-runbook.md#setup)), and a pull
request for `main`; that is what keeps `skill-audit.yml` off `main`, since
it loads the merge guard from `.claude/settings.json` but no push guard.

## Label state machine

```mermaid
---
title: Issue state labels
---
stateDiagram-v2
    state "needs-triage" as triage
    state "needs-info" as info
    state "ready-for-agent" as agent
    state "ready-for-human" as human
    state "no state label" as none
    [*] --> triage: triage-label
    [*] --> human: Fix task
    triage --> info: triage bot or maintainer
    info --> triage: reporter answers
    triage --> agent: maintainer, with a brief; triage bot under a daily cap
    triage --> human: triage bot or maintainer
    triage --> wontfix: maintainer, closes
    agent --> none: no-contract
    agent --> agent: blocked, at-capacity (waits)
    none --> agent: a person adds it again
    agent --> human: needs-human, red stop rule, Rework handoff
    agent --> info: implementer cannot read the contract
    agent --> [*]: closing pull request merged
```

Text equivalent: an issue holds at most one of the five state labels
(`factory_handoff.STATE_LABELS`); the handoff protocol module owns
them, and every task imports them from there. The triage label task starts it
in `needs-triage`; the Fix task starts its own issues in `ready-for-human`,
because the triage skips issues a bot opened. The triage bot may
move it to `needs-info`, and the reporter's answer moves it back (in a
target, a person re-adds `needs-triage`), or to `ready-for-human`. From
`needs-triage`, the maintainer sets `ready-for-agent` or `wontfix`; the triage
bot sets `ready-for-agent` only under the caller's daily cap. From
`ready-for-agent`, `no-contract` comments and removes the label, leaving no
state until a person adds it again; `blocked` and `at-capacity` keep it, so
the issue waits in the queue (#847; only the claim comments, #1475), or
remove it without one; `pr-exists` and `held-by-session` change nothing;
`needs-human`, the implementer's red stop rule, the Rework handoff and the
Rework model's red checks set `ready-for-human`. Pull requests carry separate
families, written only by `hold` and `publish`
([labels](../agents/triage-labels.md#pull-request-labels)).

## Data flow

A runner keeps nothing, so every fact one run hands the next lives on GitHub:
artifacts, marker comments by `github-actions[bot]`, labels, a status and run
names. Each carrier, its writer and its readers, and where data is lost:
[data flow](data-flow.md).

On a re-review, the runner uses the bot's previous findings and the lines that
the PR changed since then to cap new warnings outside those lines at info.
Blockers can still determine the verdict anywhere in the review.
See [previous review](../agents/pr-review-previous-review.md).

## Cross-repo specifics

A target calls the reusable workflows through callers pinned to one agents
SHA, fetches the factory scripts anonymously (so agents stays public), and
runs them in its own `github` and `vars` context. The pins, the fetch, the
private targets without rulesets, capacity and the dated evidence from the
targets are on their own page: [cross-repo specifics](cross-repo.md).

## Trade-offs and limits

Each decision, with its rejected options, is an ADR:
App write token in the model step instead of a model/publisher split
([0014](../adr/0014-agent-runs-in-github-actions.md)); the review on the
subscription through the CLI ([0012](../adr/0012-pr-review-on-claude-subscription.md));
a triage bot that sets `needs-info` and `ready-for-human`
([0013](../adr/0013-automated-issue-triage.md),
[0021](../adr/0021-triage-sets-ready-for-human.md)), the latter only when a
person must act ([0028](../adr/0028-triage-ready-for-human-only-when-binding.md)),
and `ready-for-agent` under a daily cap ([0039](../adr/0039-triage-sets-ready-for-agent.md));
auto-merge for gated low-risk pull requests ([0011](../adr/0011-pr-review-merge-exception.md),
[0025](../adr/0025-small-skill-edits-low-risk.md)) and a policy-free medium
tier ([0038](../adr/0038-medium-auto-merge-tier.md));
Rework on `workflow_run`, two rounds ([0015](../adr/0015-rework-task.md)); a
model-free Fix task that never starts a fix ([0016](../adr/0016-fix-task.md));
Retro on a daily clock ([0017](../adr/0017-retro-task.md));
reusable workflows over copies ([0018](../adr/0018-reusable-factory-workflows.md));
the review reading a base checkout ([0023](../adr/0023-pr-review-reads-the-base-tree.md));
Rework for every `agent/` branch ([0026](../adr/0026-rework-serves-all-agent-branches.md))
and a queue behind its lock ([0031](../adr/0031-rework-queue.md)); a person's
`review:rerun` ([0027](../adr/0027-review-rerun-label.md)); a retry after the
usage limit ([0029](../adr/0029-review-retry-after-usage-limit.md));
Consolidation, always merged by hand ([0030](../adr/0030-consolidation-task.md));
the maintainer's release of `concerns` or `block` on a reach path
([0032](../adr/0032-reach-concerns-human-release.md)); a release on the merge
of a release PR ([0034](../adr/0034-release-on-merge.md)).

Known weaknesses, as of 2026-12-07: a failed run leaves
`ready-for-agent`, and the queue skips it, so nothing retries it, except
one retry 5 hours after a usage-limit failure
([0035](../adr/0035-implementer-retry-after-usage-limit.md)). Still open (ADR-0018): whether Dependabot bumps the callers' agents pins
(question 5), and how an event policy targets a caller, which matters only
if a target goes public (question 2).

## How to change a task safely

The checklist is its own page: [changing a task](changing-a-task.md).

## Keeping this page current

The required checks, target status and ADR statuses are dated because they
change by hand. No check reads this prose's facts (the `mermaid` check parses
the diagrams only, `line-cites` bans line numbers): re-read it
when a `factory-*.yml`, a caller, `implementer_claim.py`, `pr_plan.py` or a
guard changes. The `check-file-tokens` hook stops a file over 20000 bytes;
split a section off before this page gets there.
