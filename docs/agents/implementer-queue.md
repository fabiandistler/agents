# Implementer Claim and Queue

How the implementer picks up an issue labelled `ready-for-agent`: the claim
each run makes first, the queue that starts waiting issues, and the clean-up of
claims whose issue is closed. The label vocabulary is in
[triage labels](triage-labels.md).

## Implementer claim

Adding `ready-for-agent` starts `.github/workflows/implementer.yml`
([ADR-0014](../adr/0014-agent-runs-in-github-actions.md)), which calls the
reusable `.github/workflows/factory-implementer.yml`
([ADR-0018](../adr/0018-reusable-factory-workflows.md)). Its first write is
`scripts/implementer_claim.py`, run from the factory checkout under
`$RUNNER_TEMP/factory`, which decides what happens to branch `agent/issue-<n>`.
The script takes the workflow file whose runs it counts from `--workflow-file`
or, as the reusable workflow leaves it, from `GITHUB_WORKFLOW_REF`, which names
the caller's file. It matches the job by `--job-name` also as
`<caller job> / <name>` (here `implement / implement`), and names the branch
with `--branch-prefix`, which the reusable workflow passes from its
`branch_prefix` input; the defaults are `implementer.yml`, `implement` and
`agent/issue-`. `--queue-workflow` is the reusable workflow's `queue_workflow`
input, the caller's queue: empty when it has none. Only a claim that would
leave the issue waiting (`blocked`, `at-capacity`) reads it, just before its
comment: a named queue that is not an active workflow of the repository
(Actions API) then fails the claim before any write, so a renamed or disabled
queue turns the run red instead of leaving the issue waiting for nothing. The
issue keeps `ready-for-agent`, but the queue skips it while that run is its
latest (`run-failed`, [below](#implementer-queue)): once the queue is active
again, re-run the red run or dispatch the implementer for the issue. A
claim that leaves nothing waiting does not read it, because GitHub disables a
scheduled workflow, as the queue is, after 60 days without activity in a
public repository
([GitHub docs](https://docs.github.com/actions/using-workflows/disabling-and-enabling-a-workflow)).
The outcomes:

| Situation | Outcome | What the run does | Who acts next |
| --- | --- | --- | --- |
| The branch does not exist | `claimed` | Builds on the new branch | Nobody |
| The branch exists with no commits of its own, no pull request holds the issue, and a person with write access posted a [session claim](#session-claim) less than 24 hours ago | `held-by-session` | Ends without changes; the label stays, so the queue starts the issue once the claim expires | The session; a person releases the claim by deleting the branch |
| The branch exists with no commits of its own, no pull request holds the issue, and no session claim is fresh (`needs-info` exit, a crash before the first push, or an expired claim) | `reclaimed` | Fast-forwards the branch to the head of the repository's default branch, then builds on it | Nobody |
| An open or merged pull request closes the issue, or an open pull request uses the branch (the stop rule's draft) | `pr-exists` | Ends without changes | The maintainer, on that pull request |
| The branch has commits and no open pull request (a crash after pushing, or a pull request closed unmerged) | `needs-human` | Comments naming the branch, replaces `ready-for-agent` with `ready-for-human`, ends | A person: open a pull request from the branch, or rescue what is needed, delete the branch and add `ready-for-agent` again |
| The issue was opened by an account without write access, is not an audit finding a person with write access released with its body unchanged since ([ADR-0020](../adr/0020-audit-finding-issues.md)), and no owner, member or collaborator has posted a comment containing a `## Agent Brief` heading | `no-contract` | Comments, removes `ready-for-agent`, ends before any branch exists | A person with write access: post the brief, then add `ready-for-agent` again |
| A blocker in the issue body, the latest comment by a person with write access containing a `## Agent Brief` heading, or the native dependencies is not done (an issue closed as completed or a merged pull request of this repository), a "Blocked by" entry names no issue or pull request of this repository (a title, or another repository's issue or pull request), or GitHub counts an open native blocker in a repository the token cannot read | `blocked` | Comments naming the blockers (the claim only, not a pre-check stop, see below), keeps `ready-for-agent`, ends before any branch exists; without a queue, removes the label | The [queue](#implementer-queue), once every blocker is done; without one, a person adds `ready-for-agent` again then. A person rewrites an unresolvable entry as `#<n>` or removes it once it is done; a hidden native blocker clears by itself once GitHub counts it closed |
| Another implementer run started working first | `at-capacity` | Comments naming the capacity reason (the claim only, not a pre-check stop), keeps `ready-for-agent`, ends before any branch exists; without a queue, removes the label | The [queue](#implementer-queue), when no run is working; without one, a person adds `ready-for-agent` again once that run has ended |
| Any other API error | `failed` | Writes `RUN FAILED: claim (<reason>)`, so the run turns red | The maintainer reads the run; a retry is safe |

**Pre-check (#1475).** Before the model step,
`scripts/implementer_precheck.py` reads the same gates model-free with the job
token (`implementer_intake.assess`, the capacity count and the branch rule).
Where the claim's stop would keep the issue's labels, it stops the run there
and the model step is skipped: `pr-exists`, `held-by-session`, and `blocked`
or `at-capacity` when the caller names a queue. The run summary names the
outcome and the run ends green; the waiting comment is not posted, because no
step before the model step holds a token that can write. `no-contract`,
`blocked` or `at-capacity` without a queue, `needs-human` and a free branch go
on to the claim, which must write. The claim still checks every gate again as
the model's first write.

The brief is the latest comment by a person with write access that has a
`## Agent Brief` heading at the start of a line, so the AI disclaimer the triage
skill puts first does not hide it. A trusted comment counts with its brief in a
`<details>` block too; the triage bot's draft brief does not, because the bot's
association is not a trusted one and the maintainer posts the brief (ADR-0013).
A heading inside code or an HTML comment is no brief.

**Decision (2026-11-11, #770): `Blocked by <URL>`.** A line starting with
`Blocked by` followed by a GitHub URL declares a blocker, as `Blocked by #<n>`
does, with or without a colon:

- `https://github.com/<owner>/<repo>/issues/<n>` of this repository (owner and
  name in any case) is blocker `#<n>` and is checked like it.
- `https://github.com/<owner>/<repo>/pull/<n>` of this repository is blocker
  `#<n>` too (amended 2026-12-14, #1452, see below).
- An issue or pull request URL of another repository stays unresolved and
  blocks. The claim's token cannot be shown to read other repositories, so the
  blocker cannot be checked; ignoring it would let the run start on a ticket a person marked as
  waiting, which is the silent fail-open this gate exists to stop. The comment
  says so, and a person removes the line once that blocker is done.

**Decision (2026-12-14, #1452): a merged pull request is done.** A blocker
of this repository counts as done when it is an issue closed as completed or a
pull request whose issue record carries `pull_request.merged_at`, whether it is
named as `Blocked by #<n>` or by its pull request URL. A pull request closed
without merging keeps blocking, like an issue closed as not planned. This
replaces the #770 rule that a pull request never clears: that rule followed
from defining done as "closed as completed", not from a limit of the API, and
left fabiandistler/repo-maintenance#396 waiting on a pull request merged the
day before until a person removed the line. A merge alone does not start the
queue (it fires `pull_request: closed`, not `issues: closed`), so a ticket
whose last blocker is a merged pull request clears on the next queue run: when
an issue that pull request closes closes, after an implementer run, or on the
hourly fallback.

**Decision (2026-11-26, #964): a native dependency is the cross-repo wait.**
To make an issue wait for an issue in another repository, add a native
"blocked by" dependency (the issue's *Relationships*), not a `Blocked by <URL>`
line, which never clears. The claim's token is scoped to this repository, so
the dependency list leaves out an edge into a repository it cannot read, but
the issue's `issue_dependencies_summary.blocked_by` still counts it while it is
open. The gate counts the open blockers in that summary beyond the open edges
it can see as hidden blockers, which return `blocked` and clear once GitHub
counts them closed, without anyone editing the issue. Limitation: a hidden
blocker closed as not planned drops out of the count and no longer blocks; a
visible one still does. A missing or malformed summary is an API error
(`failed`), never zero.

Runs for one issue share a concurrency group, so a branch that exists at claim
time never belongs to a live run of this workflow. The group is per issue
because a global one would keep only one pending run and cancel the others.
`scripts/implementer_claim.py` creates the branch atomically, so a later run
for the same issue stops or recovers it. A job the workflow's `if` skips
neither waits in the group nor takes a runner (observed 2026-11-13: run
43503003356 ended while job 43500665465 still ran).

At most one implementer run works at a time (`MAX_WORKING_RUNS` in
`scripts/agent_run_capacity.py`).
Runs are ordered by the start of their `implement` job, then by run id; only
runs earlier in that order count, so of two simultaneous starts exactly one
stops. The check reads the Actions API, so it can lag a few seconds; a run about
to end still counts, and the ticket then waits in the queue.

An issue stopped as `no-contract` carries no state label until a person adds
`ready-for-agent` again; nothing restarts it on its own, because only a
person's brief can. The triage workflows do not act on it either; they ignore
the bot's comment, and their state check accepts an issue without a state.

## Session claim

An interactive session that starts work on an issue claims it first, so the
implementer and other sessions leave it alone (#1456):

1. Check that no branch `agent/issue-<n>` and no open pull request for the
   issue exist; if one does, the issue is taken.
2. Push the branch from the default branch:
   `git push origin origin/main:refs/heads/agent/issue-<n>`. The push fails if
   the branch exists, so of two sessions only one claims. In agents push
   `origin/main^2` instead, the head of the last merged pull request: Dependabot
   does not bump a target's pin while a branch here sits on its commit, and the
   claim stays until the issue is closed and the [clean-up](#clean-up) runs
   ([ADR-0018](../adr/0018-reusable-factory-workflows.md#open-questions),
   question 5).
3. Comment on the issue, as the person the session works for, with a line that
   starts with `Claimed by session` followed by a link to the session.

Work on a branch of your own (`claude/<name>`) and open the pull request with
`Closes #<n>`: that pull request then holds the issue (`pr-exists`), and the
empty claim branch can be deleted; in agents the [clean-up](#clean-up) does it
once the issue is closed. A session that pushes to the claim branch
itself makes it an `agent/` branch with commits: Rework may push to its pull
request, and without one the claim hands it to a person (`needs-human`).

A claim without commits and without a pull request is free 24 hours after its
comment: the claim reclaims the branch, and the queue dispatches the issue if it
still has `ready-for-agent`. To release a claim earlier, delete the branch.

The comment, not the branch, dates the claim. An empty branch's head is a
commit of the default branch, so its date is not when the session claimed. The
comment also tells a session's branch from one an implementer run left behind,
which is still reclaimed at once when no claim comment is fresh. The rule does not know who made the branch: if a person
releases a claim by deleting the branch and an implementer run then leaves the
branch empty again within the 24 hours, the old comment holds it until it
expires. Only a comment
by the repository's owner, members or collaborators counts, and a claim line
inside code does not.

## Implementer queue

`ready-for-agent` is the queue (#801). An issue stopped as `blocked` or
`at-capacity` keeps the label and waits; its comment says so and that removing
the label takes it out of the queue. That holds only where the implementer
caller names its queue in `queue_workflow`. Without one nothing would start a
waiting issue (fabiandistler/repo-maintenance#205), so the claim removes the
label and its comment says when to add it again. `scripts/implementer_queue.py`, model-free,
dispatches the implementer workflow (`inputs.issue`, on the default branch) for
one waiting issue. It runs from `.github/workflows/implementer-queue.yml`, which
calls the reusable `.github/workflows/factory-implementer-queue.yml`: after an
implementer run a person or a label started completes (unless its job was
skipped), when an issue closes, on an hourly schedule, on a push to the default
branch that changes the caller itself (its merge or a pin bump starts the queue
once, not dry, #961), after the issue triage sets `ready-for-agent`
([ADR-0039](../adr/0039-triage-sets-ready-for-agent.md)), and by hand (Actions → implementer-queue → Run workflow, a
dry run by default). The schedule is a slow
fallback, not a guarantee: GitHub starts scheduled runs late or skips slots
(observed 2026-11-15: 2 runs in about 12 slots, each 30 minutes or more late,
#864).

The starter dispatches with the job's `GITHUB_TOKEN`, so a dispatched run's
actor is `github-actions[bot]`. The implementer's `claude-code-action` step
admits it through `allowed_bots: github-actions`; without it the run fails
seconds into the model step (#858). At the pinned action SHA the action stops
unlisted bots (`validation/actor.ts`) and checks no write access on a
`workflow_dispatch` (`entrypoints/run.ts`), so this list is its only actor
gate: it admits a `GITHUB_TOKEN` dispatch from any caller workflow with
`actions: write`. A run started this way starts no
`workflow_run` workflow (observed 2026-11-15), so the reusable implementer's
model-free `follow-up` job (`scripts/implementer_follow_up.py`) starts both
follow-ups by `workflow_dispatch` (#863): after such a run it dispatches implementer-queue (`dry_run: false`)
and, unless the implement job succeeded, fix-task with the run's id. The Fix
task waits up to 180 seconds for the run to complete before it reads it. Runs a
person or a label started skip that job and reach both through `workflow_run`.

The Fix task also files a failed implementer-queue run (ADR-0016, amended
2026-11-20). A scheduled run, one started by an issue a person closed, one
after an implementer run a person or a label started, and a person's manual
run reach it through `workflow_run`. A queue run the `follow-up` job
dispatched starts no `workflow_run` either, so the reusable queue's model-free
`report-failure` job dispatches fix-task with the run's id and `dry_run: false`
when the run's `start-next` job failed (#909); the caller names its Fix task in
`fix_task_workflow`. The job skips every run that `workflow_run` reaches, so
no run is filed twice. It checks `github.triggering_actor`, which a person's
re-run of a dispatched run changes and `github.actor` keeps, so such a re-run
is left to `workflow_run`. Whether a re-run starts `workflow_run` has not been
observed (no re-run of a bot-started run as of 2026-11-20); if no fix-task run
follows a failed re-run, file it by hand (Actions → fix-task → Run workflow,
its run id, `dry_run` false).

| Situation | Outcome | What the starter does |
| --- | --- | --- |
| An implementer job is working | `busy` | Dispatches nothing and reads no issue |
| An open issue with `ready-for-agent` passes every check below | `dispatched` | Dispatches the implementer for the lowest such number, once |
| No issue waits, or every one is skipped | `empty` | Dispatches nothing |

**Order rule:** lowest issue number first. A waiting issue is skipped when its
latest implementer run (by the run name `implementer: issue #<n>`) has not
completed or ended other than success or skipped (`run-active`, `run-failed`:
a failed run waits for a person, so a failing issue is not dispatched again
and again; the Fix task files it). The exception is a run that failed on the
usage limit, whose `RUN FAILED` annotation reads `Claude API rate limit (HTTP
429)`: it waits as `usage-limit` for 5 hours after it ended, then is
dispatched again once; if that retry fails too, the issue is `run-failed`
([ADR-0035](../adr/0035-implementer-retry-after-usage-limit.md)). Reading the
annotation needs `checks: read`; a 403 reads as `run-failed`. A failed run
whose job GitHub never started, as its annotation `The job was not started
because …` says (a billing block or spending limit), is no attempt: the queue
passes over it and judges the issue by the runs before it, or dispatches it if
there are none. Such a run does not spend the usage-limit retry; a run whose
reason cannot be read counts as started. The issue is
also skipped by the claim's own checks, in the claim's order and under the
claim's outcome names: a pull request holds it (`pr-exists`), it has no
contract (`no-contract`), a blocker is not done (`blocked`; a blocker closed as
not planned still blocks), or its branch has commits ahead of the default
branch (`needs-human`: a run worked on it and ended without a pull request), or
its branch is empty under a fresh [session claim](#session-claim)
(`held-by-session`). Any other empty branch counts as absent, since the claim
reclaims it as `reclaimed`.

The starter dispatches nothing while a run works, so a dispatched run that
stops `at-capacity` and ends starts no other run: no loop of model starts. The
capacity gate stays the only arbiter of who works. A run whose job is still
queued does not count as working, so a dispatch can race a person's new label;
one of the two runs stops `at-capacity`, keeps waiting, and starts after the
other. Adding `ready-for-agent` again to a waiting issue fires no event; to
restart one by hand, dispatch `implementer.yml` with its number, or remove and
add the label.

## Clean-up

The `clean-up` job of `implementer-queue.yml` runs beside the starter, and
neither waits for the other (#1607). Its script, `scripts/factory_clean_up.py`,
closes the issues and deletes the head branches that the bot's merges leave
([after a bot merge](pr-review-auto-merge.md#after-a-bot-merge)). It also
deletes each branch `agent/issue-<n>` whose issue is closed and that has no
commits of its own. A run that stops without a change leaves one behind, and so
does a cloud session, which cannot delete a branch (403 on 2026-12-24). The
empty branch of an open issue stays: a session holds it, or the next run
reclaims it. A branch with commits stays for a person, and one that an open pull
request uses stays too.

The job is in agents only: no branch elsewhere holds a pin back, and every
caller would have to grant it write scopes. By hand it is a dry run by default,
which prints what it would close and delete. `report-failure` watches
only the starter. So when the clean-up fails in a run that a workflow
dispatched, the Fix task sees it only if it fails again in a run that starts
`workflow_run`, such as the hourly one.
