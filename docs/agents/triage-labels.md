# Triage Labels

The skills speak in terms of five canonical triage roles. This file maps those roles to the actual label strings used in this repo's issue tracker.

| Canonical role      | Label in our tracker | Meaning                                  |
| ------------------- | -------------------- | ---------------------------------------- |
| `needs-triage`      | `needs-triage`       | Maintainer needs to evaluate this issue  |
| `needs-info`        | `needs-info`         | Waiting on reporter for more information |
| `ready-for-agent`   | `ready-for-agent`    | Fully specified, ready for an AFK agent  |
| `ready-for-human`   | `ready-for-human`    | A person must do or permit it            |
| `wontfix`           | `wontfix`            | Will not be actioned                     |

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the corresponding label string from this table.

The [factory user guide](../factory/README.md) shows where each label falls in
an issue's life; the [architecture](../factory/architecture.md#label-state-machine)
draws the state labels as a state machine.

`.github/workflows/triage-label.yml` adds `needs-triage` to every new issue
that opens without a state label, except a wayfinder map or ticket: an issue
that opens with a label containing `wayfinder:` is a decision, not
implementation work, and carries no triage label (#896). Only a label set in
the create call counts; one added later comes too late. It calls the reusable
workflow `.github/workflows/factory-triage-label.yml`
([ADR-0018](../adr/0018-reusable-factory-workflows.md)), which holds the job
and its state-label guard and takes no inputs. It needs no model and no secret;
`scripts/test_triage_label_workflow.py` keeps its state labels in sync with
this table.

## Automated triage

`.github/workflows/issue-triage.yml` triages issues by collaborators
([ADR-0013](../adr/0013-automated-issue-triage.md),
[ADR-0021](../adr/0021-triage-sets-ready-for-human.md),
[ADR-0039](../adr/0039-triage-sets-ready-for-agent.md)). It posts one comment
marked `<!-- issue-triage-bot -->` with a category, a recommended state, where
it looked in the code, and either questions or a draft agent brief.

| The model recommends | The bot leaves | Who acts next |
| --- | --- | --- |
| Recommends `needs-info` | Sets `needs-info` | The reporter answers; where the triage caller subscribes to `issue_comment` the issue returns to `needs-triage`, otherwise a person replaces `needs-info` with `needs-triage` |
| Recommends `ready-for-human` | Sets `ready-for-human`; the draft brief in the comment is the brief | The maintainer works the issue |
| Recommends `ready-for-agent` | Keeps `needs-triage` | The maintainer sets the state and posts the brief |
| Recommends `ready-for-agent`, under the daily cap | Sets `ready-for-agent` | The implementer queue starts the issue; the issue body is the contract |
| Recommends `wontfix` | Keeps `needs-triage` | The maintainer sets `wontfix` and closes |

The model recommends `ready-for-human` only when a person must do or permit
the work: access the implementer lacks, manual testing neither CI nor the
implementer can do, a fix in another repository, or a step the implementer
may not take, such as a change to a path it cannot write
([write limits](../wiki/problems/implementer-write-limits.md)). An open
decision that is expensive to reverse gets `needs-info` with the decision as
a question; a reversible one gets `ready-for-agent` with a `**Decision:**`
line in the brief. In doubt between the two ready states it recommends
`ready-for-agent` ([ADR-0028](../adr/0028-triage-ready-for-human-only-when-binding.md)).

Runs start on a new issue, on the reporter's reply to `needs-info`, when the
maintainer adds `needs-triage` again, and from a manual run (Actions →
issue-triage → Run workflow, dry run by default). The two automatic triggers
stop after two bot triages per issue. A new issue gets one automated triage,
even when it is filed with `needs-triage`: the workflow filter drops that
issue's `opened` run. When two runs do start for a new issue, the per-issue
concurrency group starts the second only after the first has posted its
triage, so the second finds the bot triage and skips without a model call.
The skip relies on that order: `assess` reads the comments when it starts, and
`publish` does not check again. Adding `needs-triage` starts a run only when a
person's label event is newer than the last bot triage; a bot's label event
never does.
Issues by people without write access, bot issues and issues filed with a
state label are not sent to the model. The workflow filter already drops a
bot's issue, an issue filed with a state label other than `needs-triage` and
an issue filed with a `wayfinder:` label, so none of them starts a runner. A
wayfinder issue is still triaged when a person adds `needs-triage` to it or
starts a manual run.
The state labels live in the handoff protocol module
(`scripts/factory_handoff.py`); `scripts/test_issue_triage_policy.py` keeps
them in sync with this table.

Setup: the `CLAUDE_CODE_OAUTH_TOKEN` secret of the PR review; the optional
repository variable `ISSUE_TRIAGE_MODEL` (default `sonnet`). An off-format
model answer writes nothing; the run log says why. A triage that could not
answer (no credential, the turn limit, a provider limit, any other CLI
failure) posts one comment marked `<!-- issue-triage-unavailable -->`:
`Triage unavailable:` with the CLI's subtype or HTTP status and the run link,
never issue text. The labels stay, the run stays green, and the Fix task
files nothing. A later unavailable run edits that comment instead of adding
one; it does not count towards the two automatic triages
([ADR-0013](../adr/0013-automated-issue-triage.md), amended 2026-12-14).

The daily cap: with the repository variable
`TRIAGE_READY_FOR_AGENT_DAILY_CAP` a positive integer N, the bot sets
`ready-for-agent` on a complete triage of an issue that still carries
`needs-triage`, while fewer than N issues got the label from
`github-actions[bot]` in the last 24 hours (counted from the issue events,
any workflow's label included). One publish runs per repository at a time,
so parallel triages cannot pass the cap together.
Unset, `0` or anything else, or a failed count, keeps `needs-triage`; at the
cap the comment says so. A label set with the workflow token starts no
`labeled` run, so publish dispatches the caller's
[implementer queue](implementer-queue.md#implementer-queue); after a failed
dispatch its hourly run starts the issue
([ADR-0039](../adr/0039-triage-sets-ready-for-agent.md)).

`issue-triage.yml` is a thin caller of the reusable workflow
`.github/workflows/factory-issue-triage.yml`
([ADR-0018](../adr/0018-reusable-factory-workflows.md)), which holds the three
jobs, their filter and the per-issue concurrency group. Its inputs are `issue`
and `dry_run` (read on a manual run only) and `setup_command` (run in the
caller's checkout before the model step, without secrets); its secret is
`CLAUDE_CODE_OAUTH_TOKEN`, passed by name. A caller grants `actions: write` (the
queue dispatch), `contents: read`, `issues: write` and `id-token: write`
(federation, [ADR-0041](../adr/0041-workload-identity-federation.md)), and `ISSUE_TRIAGE_MODEL` and
`TRIAGE_READY_FOR_AGENT_DAILY_CAP` are read from the caller's repository. The workflow fetches its own commit into
`$RUNNER_TEMP/factory`, outside the workspace. The script there assembles the
system prompt from its harness and the vendored triage skill and agent brief
guide. The harness limits the model to read-only evidence gathering and a
JSON recommendation.

## Implementer claim and queue

Adding `ready-for-agent` starts the implementer. Its claim on branch
`agent/issue-<n>`, the outcomes of that claim, and the queue that starts
waiting issues one at a time are in
[implementer claim and queue](implementer-queue.md).
For an issue that waits on an issue in another repository, triage sets a
native "blocked by" dependency, not a `Blocked by <URL>` line: the claim
holds the issue until GitHub counts that blocker closed.

## Post-merge follow-up

| Source | State set at creation | Who acts next |
| --- | --- | --- |
| [Hand-applied follow-up](../../.github/workflows/hand-part-follow-up.yml) for each PR section headed "to add by hand" | `ready-for-human` | The maintainer applies the section and closes the follow-up |

## Rework

When the automated review of an `agent/<name>` pull request ends with
`concerns` or `block`, `.github/workflows/rework.yml` may run one model round
that fixes only those findings ([ADR-0015](../adr/0015-rework-task.md);
any `agent/` branch, an issue only on `agent/issue-<n>`: [ADR-0026](../adr/0026-rework-serves-all-agent-branches.md)). It
calls the reusable `.github/workflows/factory-rework.yml`, which other
repositories call too ([factory onboarding](factory-onboarding.md)). The
model job loads instruction fragments 20–60 from the pinned factory checkout.
The rework harness takes precedence and limits edits to the review findings;
the repository's AGENTS.md/CLAUDE.md come next, then the fragments.
The model-free gate, `scripts/rework_gate.py` over `scripts/rework_policy.py`,
decides from the review run's artifacts and the live pull request:

| Situation | Outcome | What the run does | Who acts next |
| --- | --- | --- | --- |
| Non-pass review with findings of the live head, fewer than two round markers, no other rework run working | `proceed` | Posts `<!-- rework-round:<k> head:<sha> -->`, hands the findings to the model job as a file; it fixes them, pushes, comments fixed or declined | The next review of the pushed commit |
| Two round markers and a new non-pass verdict | `handoff` | Comments once per head on the pull request, replaces `ready-for-agent` with `ready-for-human` on the issue, if any; no model runs | A person, on the pull request |
| The model job's checks stay red after two rounds | (model job) | Pushes nothing, comments, replaces `ready-for-agent` with `ready-for-human` on the issue, if any | A person, on the pull request |
| The model job declines every finding | (model job) | Pushes nothing, comments every finding as declined with its reason | A person, on the pull request |
| A round ended without a push, also by a failure, and the open pull request still stands on its head | (`next` job) | Sets `needs-review` | A person, on the pull request |
| The issue already has `ready-for-human`, could not be read or is a pull request | `stop` | Sets `needs-review` | A person, on the pull request |
| As `proceed`, but another rework run is working | `stop` | Posts `<!-- rework-queued head:<sha> -->` once per head ([ADR-0031](../adr/0031-rework-queue.md)) | The `next` job of a later rework run, once none works: it dispatches the run |
| A review run that uploaded no `pr-context` (its `release` job alone ran, after `human:released`) | `stop` (`locate`: review run uploaded no context) | Downloads and writes nothing | Nobody |
| Anything else: a pass or unavailable review, no findings, a draft, `do-not-merge`, a head that moved, a marker for this head (also on a `review:rerun` of it), a head outside `agent/` or in a fork, an `agent/issue-<n>` body that does not close its issue | `stop` | Writes nothing | Nobody; a manual run (Actions → rework → Run workflow) retries |

Only markers by `github-actions[bot]` count, so a quoted marker neither spends
nor resets a round. Setup: the secrets of the implementer; the optional
repository variable `REWORK_MODEL` (default `opus`).

## Fix task

`.github/workflows/fix-task.yml`, through the reusable
`.github/workflows/factory-fix-task.yml`, runs `scripts/factory_failure.py` after a
factory run (`implementer`, `skill-audit`, `issue-triage`, `pr-review`,
`rework`, `retro`, `implementer-queue`, `review-retry`, `consolidation`, [`conflict-merge`](conflict-merge.md)) concludes `failure` or `timed_out`
([ADR-0016](../adr/0016-fix-task.md)). It needs no model. It files issues with the label `factory-failure`, which it
creates on first use, plus `bug` and `ready-for-human`. Each issue carries the
marker `<!-- factory-failure:<hash> -->` of one failure signature: workflow
path, job, step and the normalized reason.

| Situation | Outcome | Who acts next |
| --- | --- | --- |
| No issue by `github-actions[bot]` carries the signature's marker | A new issue `<workflow>: <job>/<step> failed` | The maintainer, on that issue (`ready-for-human`) |
| An open bot issue carries the marker | One comment with the run link, attempt and date | The maintainer, on that issue |
| That run attempt is already recorded on the issue | Nothing | Nobody |
| Only a closed bot issue carries the marker | A new issue that names the closed one | The maintainer, on that issue (`ready-for-human`) |
| A failed implementer run whose `run-name` names an issue labelled `factory-failure` | One comment on that issue, nothing new | The maintainer revises the brief or takes it over |
| The run was cancelled or succeeded, or its workflow is not watched (`ci.yml`, the Fix task itself) | Nothing | Nobody |
| A `pr-review` run whose only failed job is `publish`, red only from its exit 8 after a provider limit (HTTP 429 or 529, `fail_on_unavailable: true`) | Nothing | The review-retry sweep re-runs it once after a usage limit ([ADR-0029](../adr/0029-review-retry-after-usage-limit.md)). Where it cannot, the pull request carries `needs-review`: add `review:rerun` after the reset |

A fix attempt is a person posting an agent brief on the issue and adding
`ready-for-agent`; the Fix task never sets it. A manual run (Actions →
fix-task → Run workflow, with a run id) plans only unless `dry_run` is false.

## Pull request labels

Pull requests use separate label families, written by the model-free `hold`
and `publish` jobs of `.github/workflows/factory-pr-review.yml`, which
`.github/workflows/pr-review.yml` calls ([runbook](pr-review-runbook.md)).
They never carry the issue roles above. `publish` creates all ten labels on
first use (`LABELS` in `scripts/pr_labels.py`) and keeps one label per
family, removing stale ones.

**Risk** (deterministic, `scripts/pr_risk.py`; the model can only raise it):

| Label | Meaning | Action |
| --- | --- | --- |
| `risk:low` | Only plain Markdown (`*.md`, no dot-directory in the path) under `docs/` outside `docs/agents/`, `docs/adr/` and `docs/factory/`, or under `maintenance/reports/` or `maintenance/runs/`; `GLOSSARY.md`, `MAINTENANCE.md`. An agent instruction file name is never low. Also a small skill edit: see below | None: the [self-merge list](pr-review-auto-merge.md#self-merge-list) decides what may auto-merge, not the risk |
| `risk:medium` | Skills (but a small skill edit), instructions, agent docs (`SKILL.md`, `AGENTS*.md`, `CLAUDE*.md` and `GEMINI.md` anywhere, `docs/agents/**`, `docs/factory/**`), `README.md`, ADRs, plugins, the `.claude/` mirror, tests, non-gate scripts | None, as for `risk:low` |
| `risk:high` | Workflows, installer, gate, guard, hook and build scripts, the review pipeline itself, config and pins, binary files, unknown paths (including anything under `docs/` or `maintenance/reports/` that is not plain Markdown), forks, unreadable diffs | None, as for `risk:low` |

Thresholds raise the path risk: more than 300 changed lines or 20 files makes
it at least medium, more than 1000 lines or 50 files high. Any deletion or
rename makes it at least medium; deleting a skill, workflow, installer or
guard file makes it high. An empty file list or an unmatched path is high.
The label shows the effective risk: the path risk, raised by the model's
suggestion when that is higher.

A small skill edit is low ([ADR-0025](../adr/0025-small-skill-edits-low-risk.md),
`scripts/pr_risk_skills.py`): a pull request of at most 20 changed lines whose
other files are all low, touching only `*.md` under `skills/<name>/` outside
`scripts/`, for a `<name>` that `.github/protected-skills.txt` at the base
commit does not list, with no `SKILL.md` frontmatter change. An unreadable
list, an incomplete diff or any doubt about the frontmatter keeps it medium;
the risk reasons say why (`small-skill-edit: not applied, ...`).

**Verdict** (from the model review; at most one):

| Label | Meaning | Action |
| --- | --- | --- |
| `review:pass` | The model returned a parseable `pass` verdict without a warning or blocker | Auto-merge eligible with a complete review, a reading card in lane `Durch` and only [free files](pr-review-auto-merge.md#self-merge-list) |
| `review:concerns`, `review:block` | Findings to read in the inline review and the sticky comment | Rework takes them on an agent branch; else `needs-review`, and you read the findings first. On a reach path `pr-review/verdict` stays red until `human:released` ([review gate](pr-review-verdict-status.md#review-gate)) |
| `review:unavailable` | Missing key, provider error, timeout or usage limit | `needs-review`, unless the review-retry sweep runs it again; no auto-merge until a review succeeds |

A draft or fork pull request has no verdict label: its review is skipped.

A push clears the verdict label: the `hold` job removes every `review:*` label
and `human:released` and adds none, so the pull request has no verdict label until publish labels
the new head. `risk:*` and `needs-review` stay. Adding `do-not-merge` leaves the
verdict label alone. When Actions does not start at all, the hold does not run
either and the old label stays; the merge signal is the head-bound
`pr-review/verdict` status, not the label.

**Control labels:**

| Label | Set by | Meaning |
| --- | --- | --- |
| `needs-review` | `publish`; an agent run that gives up | The maintainer's turn to read. The sticky comment's first line says why (`scripts/pr_turn.py`, [ADR-0043](../adr/0043-reading-card.md)): a missing or partial review, no card, lane `Lesen` or `Zurück`, findings or a conflict that no agent takes, changes requested, or a Consolidation branch. Not on a draft, while an agent works on it, or when only the merge is left |
| `do-not-merge` | the maintainer | Hard veto: disables any auto-merge, including a human's, and blocks enabling it |
| `auto-merge:bot` | `publish` | Marks an auto-merge the bot enabled; only that one may it disable later. Never add or remove it by hand |
| `human:released` | the maintainer; a push takes it off | Releases a `concerns` or `block` verdict on a reach path for the current head ([review gate](pr-review-verdict-status.md#review-gate)); adding it re-evaluates `pr-review/verdict` at once, without a new review; a label set by a bot, the App or anyone else releases nothing. Created once, in a target at [onboarding](factory-onboarding.md#manual-steps-in-order); `publish` never creates it |
| `review:rerun` | a person; `publish` takes it off | Reviews the current head again as a push would ([ADR-0027](../adr/0027-review-rerun-label.md)); a bot's label starts nothing. Created once, in a target at [onboarding](factory-onboarding.md#manual-steps-in-order); `publish` never creates it |
