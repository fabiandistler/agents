# ADR-0016: A model-free Fix task files each failed factory run as one deduplicated issue

## Status

Accepted (2026-11-14) for #783; proposed 2026-11-13. The scripts, tests and
docs landed first; the workflow `.github/workflows/fix-task.yml` was added by
hand afterwards, because the implementer cannot write workflow files.

Amended 2026-11-14: the Fix task also watches `rework`
([ADR-0015](0015-rework-task.md)) and `retro`
([ADR-0017](0017-retro-task.md)), which went live with it but were missing
from its list, so the first failed Rework run (43613599819) was not filed.
A called `factory-*.yml` workflow needs no entry
([ADR-0018](0018-reusable-factory-workflows.md)): it runs inside its caller's
run, which carries the caller's name and path.

Amended 2026-11-15 (#858): an implementer run the queue dispatches with
`GITHUB_TOKEN` starts no `workflow_run` workflow, so the Fix task does not
file it when it fails. Runs a person or a label starts are filed as before.

Amended 2026-11-15 (#863), closing the gap above: after a run the queue
dispatched whose implement job did not succeed, the implementer's model-free
`follow-up` job dispatches the caller's Fix task with the run's id and
`dry_run: false`. That job runs inside the run it reports, so
`factory_failure.py` re-reads a run that has not completed every 10 seconds,
for up to 180 seconds, and fails past that. What is filed is still decided by
the policy here alone (conclusion `failure` or `timed_out`).

Amended 2026-11-20: the Fix task also watches `implementer-queue` (#801),
which was missing from its list, so four failed queue runs on 2026-11-18 and
2026-11-19 (44387046433, 44475342609, 44477947672, 44480055480) were not
filed. Only the first was started through `workflow_run`. The other three
were dispatched by the implementer's `follow-up` job with `GITHUB_TOKEN`, and
such a run starts no `workflow_run` workflow (#858). That job dispatches the
Fix task only for the implementer run it reports, so a failed queue run it
dispatched is filed only by a manual run with the queue run's id.

Amended 2026-11-20 (#909), closing the gap above: the reusable queue workflow
has a model-free `report-failure` job, as the implementer has its `follow-up`
job. In a queue run started by a `workflow_dispatch` whose triggering actor is
`github-actions[bot]`, it runs after a failed `start-next` job and dispatches
the caller's Fix task (input `fix_task_workflow`) with the run's id and
`dry_run: false`. Every other queue run reaches the Fix task through
`workflow_run` and skips the job, so none is filed twice. The job checks
`github.triggering_actor`, not `github.actor`, which a person's re-run keeps:
whether such a re-run starts `workflow_run` was not observed as of 2026-11-20,
and if it does, `github.actor` would file it twice. If it does not, that
attempt is filed by a manual run. The job's dispatch runs in the group
`fix-task-dispatch`, as the `follow-up` job's does (see Consequences).

Amended 2026-12-06: the Fix task also watches `consolidation` (ADR-0030),
the weekly Consolidation task; `WATCHED_WORKFLOWS` names it too.

Amended 2026-12-05: a `pr-review` run red only because the provider was at
its limit files nothing. With `fail_on_unavailable: true`, `publish` exits 8
after it has published `review:unavailable`, so every usage-limit window
(HTTP 429) filed or commented on an issue for a run in which nothing broke
(repo-maintenance#254, dotfiles#137). `pr_review.py` now records the CLI's
`api_error_status` as `provider_status` in the review artifact; for 429 or
529, `publish` prints one `::error::REVIEW UNAVAILABLE: provider limit (HTTP
<n>)` line before its exit 8. The Fix task skips the run only when it is a
`pr-review` run with one failed job whose error annotations are that line and
GitHub's `Process completed with exit code 8.`, and nothing else; any other
error, a second failed job or exit 8 without the line is filed as before. It
reads the annotation, not the log, through the same check-run annotations the
signature uses, so it needs no new permission. The pull request's
`review:unavailable` and `needs-review` are the human signal. Since
[ADR-0029](0029-review-retry-after-usage-limit.md), a repository with the
review-retry sweep re-runs such a review once after the limit's reset.

Amended 2026-12-13: a new issue carries `ready-for-human` instead of
`needs-triage`. The issue triage skips issues opened by a bot (the `assess`
filter and `scripts/issue_triage_policy.py`), and issues written with
`GITHUB_TOKEN` start no workflow, so `needs-triage` promised a triage that
never ran and the issues sat in the triage queue. `ready-for-human` says what
the table in `docs/agents/triage-labels.md` already said: the maintainer acts
next. A fix attempt is unchanged: a brief and `ready-for-agent`.

## Context

The factory workflows fail in two ways. The agent runs (`implementer`,
`skill-audit`) write `RUN FAILED: <reason>` to their step summary and
`scripts/agent_run_report.py` exits 1. The model-free pipelines
(`issue-triage`, `pr-review`) only turn red. Nothing records a failure as an
issue, so a recurring failure is noticed only by reading run pages, and the
step summary is not readable through the REST API.

## Decision

`.github/workflows/fix-task.yml` runs `scripts/factory_failure.py` in one
model-free job. Amended 2026-11-14 (#846): the job lives in the reusable
`.github/workflows/factory-fix-task.yml` (ADR-0018); each repository's caller
names its own caller workflows in its `workflow_run` list.

**Trigger.** `workflow_run`, type `completed`, for `implementer`,
`skill-audit`, `issue-triage`, `pr-review`, `rework`, `retro`,
`implementer-queue`, `review-retry` (ADR-0029) and `consolidation` (ADR-0030,
amended 2026-12-06), and `workflow_dispatch` with a run id, which plans only unless `dry_run` is false.
It acts on conclusion `failure` or `timed_out` only. Excluded: `cancelled` (a
person or a newer run stopped it, nothing broke), `ci.yml` (a red check on a
pull request is the author's to fix, and it reports itself there), and the Fix
task itself, which does not watch its own runs: a run failing for a lasting
cause would start the next one. `factory_failure_policy.WATCHED_WORKFLOWS`
repeats the list, so a dispatch for any other run plans nothing.

**Readable reason.** `agent_run_report.py` also prints one `::error::` line
with the failed summary's first line (or the no-summary line), capped at 300
characters. GitHub turns it into a check-run annotation, which the REST API
serves.

**Signature.** The workflow path, the job name and the step name of the first
failed step, and a normalized reason: the first annotation starting with
`RUN FAILED`, otherwise the job's first error annotation. URLs, `#<n>`, hex
SHAs and digits become placeholders, whitespace collapses, and the reason is
capped at 200 characters. A 16-hex SHA-256 prefix of the four fields is the
marker `<!-- factory-failure:<hash> -->`.

**Dedupe.** Among issues labelled `factory-failure` and opened by
`github-actions[bot]` with the marker:

- an open one gets one comment (run link, attempt, date), unless that run id
  and attempt is already recorded by the bot in its body or a comment;
- with none, a new issue `<workflow>: <job>/<step> failed` with the labels
  `factory-failure`, `bug` and `ready-for-human` (`needs-triage` until the
  2026-12-13 amendment): the marker, the run link, job,
  step and the reason in a fenced block with `@` neutralized. No log text;
- with only a closed one, a new issue that names it.

The script reads everything again right before its one write, with no other
call in between. It creates the `factory-failure` label on first use, before
that re-read; a 422 "already exists" counts as done.

**Fix-related runs.** An implementer run whose `run-name` is
`implementer: issue #<n>` works on issue `<n>`. When that issue carries
`factory-failure`, the failure is a failed fix attempt: it is commented there
and nothing new is filed.

**Model-free.** The job holds `GITHUB_TOKEN` with `issues: write`,
`actions: read` and `checks: read`, no model token and no App token: the
publisher pattern of ADR-0013, with no subscription use.

**Fix attempts are human-started.** The Fix task never adds `ready-for-agent`.
A fix is a person posting an agent brief on the failure issue and adding the
label, which starts an ordinary implementer run. Issues and comments made with
`GITHUB_TOKEN` start no workflow, so the Fix task cannot chain into a fix, a
failed fix cannot file and start another, and every fix passes the PR review
and a human merge.

## Considered options

- **A model reads the logs and writes the issue.** Rejected: logs of a public
  repository can carry secrets and untrusted text, and a model would spend
  the subscription on every red run. The signature needs no judgment.
- **One issue per run.** Rejected: a recurring failure would file one issue
  per run and bury the signal.
- **The Fix task starts a fix run itself.** Rejected: fixes would chain
  without a human, and the App token would be needed to start one.

## Consequences

- The failure issue starts in `ready-for-human` (`needs-triage` before the
  2026-12-13 amendment). The issue-triage workflow does not run on it: an
  issue opened by `GITHUB_TOKEN` starts no workflow, and the triage skips
  issues a bot opened.
- The concurrency group is one per watched workflow name with
  `cancel-in-progress: false`. GitHub keeps one pending run per group, so a
  third failure of the same workflow arriving while one runs and one waits
  replaces the waiting one; that run is lost, not misfiled. A manual dispatch
  for its run id files it.
- A manual run with `dry_run: false` runs in the group `fix-task-dispatch`,
  not in the group of the run it names, so it can overlap the `workflow_run`
  run for the same failure. The re-read before the write narrows that window
  but does not close it, so both may comment or file. Dispatch a run only when
  its own Fix task run was lost or failed.
- A step whose only error annotation is GitHub's generic "Process completed
  with exit code `<n>`." gets one signature for every such failure, so
  unrelated failures of that step share an issue. The agent runs avoid this
  with their `RUN FAILED` line; the signature fields stay as decided above.
- Only the first failed job is read for annotations and the signature, as the
  brief of #783 decides. A later failed job with another cause in the same
  run is filed under the first job's signature; it surfaces once the first
  job is fixed.
- A job or step rename gives a new signature and a new issue.
- An implementer run started before the `run-name` handover lands has the
  issue title as its display title and is filed by signature only.
