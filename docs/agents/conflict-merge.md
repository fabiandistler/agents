# Conflict merge

Runbook for the Conflict merge task, for the maintainer and for an agent that
reads one of its runs or comments. When main moves, a bot pull request can
stop merging cleanly, and GitHub then starts no `pull_request` checks on it.
The task merges main into such a pull request with a merge commit, never a
rebase or a force-push, or hands it to a person
([ADR-0040](../adr/0040-conflict-merge-task.md), spec #1461).

## Contents

- [Runs and scope](#runs-and-scope)
- [Outcomes](#outcomes)
- [Start a run by hand](#start-a-run-by-hand)

## Runs and scope

`.github/workflows/conflict-merge.yml` calls the reusable
`.github/workflows/factory-conflict-merge.yml`, which has four jobs:

1. **`gate`**, model-free (`scripts/conflict_merge_gate.py` over
   `scripts/conflict_merge_policy.py`), one writing run per repository at a
   time. It asks GitHub which open pull requests have a merge conflict
   (`mergeable: false` with `mergeable_state: dirty`), re-reading an unknown
   answer for about two minutes. On each pull request it picks, it posts the
   try marker `<!-- conflict-merge main:<main sha> head:<head sha> -->`.
   Only markers by `github-actions[bot]` count.
2. **`fix`**, one leg per pull request, one leg at a time, with only
   `contents: read`. `scripts/conflict_merge_push.py classify` decides
   whether the merge needs the model. If it does, a plain step runs
   `git merge --no-ff --no-commit`; the model edits only the conflicted files
   and ends with `submit` or `give-up`. Its harness takes precedence, then
   the repository's AGENTS.md/CLAUDE.md, then instruction fragments 20–60
   from the pinned factory checkout. A plain step after the model, `bundle`,
   checks the resolution again, runs the caller's check command,
   commits and writes a git bundle. The leg uploads the artifact
   `conflict-merge-<pr>` (`outcome.json`, `merge.bundle`, `check.log`).
3. **`push`**, only for a `ready` outcome, with the Claude GitHub App token
   and no repository code. A small model step runs one command,
   `push-bundle`: in an empty repository it checks that the commit's parents
   are the gate's head and main commit, that only the conflicted paths
   differ from git's automatic merge and that no conflict marker is left. It
   re-commits that tree with its own message and identity, re-reads the
   pull request, pushes without force and posts one comment on how each file
   was resolved. The App token's push starts CI and `pr-review`.
4. **`handoff`**, model-free (`scripts/conflict_merge_handoff.py`). It hands
   each outcome of the hand-off group below to a person.

In scope: an open, non-draft pull request into the default branch, from a
branch of the same repository under `agent/`, `maintenance/` or `claude/`,
without `do-not-merge`. Dependabot, human branches and forks are out of
scope. A `claude/` pull request waits until its head commit is 60 minutes
old, because a session may still push to it. Each pull request gets at most
one try per main commit, and a main commit at most 3 fixes, lowest pull
request number first; the next main commit picks up the rest.

Triggers in agents: a push to main, which only plans, because the pinned
`claude-code-action` refuses the `push` event; the daily clock (04:41
Europe/Berlin), which fixes; and a manual run, dry unless `dry_run` is
false. Setup: the implementer's secrets and the optional repository
variable `CONFLICT_MERGE_MODEL` (default `opus`); inputs:
[factory inputs](factory-inputs.md).

## Outcomes

The gate's decisions, listed in the run summary with their reasons:

| Situation | Outcome | What the run does | Who acts next |
| --- | --- | --- | --- |
| A conflict, no skip below applies, within the cap | `fix` | Posts the try marker; a fix leg starts | The `fix` job |
| Out of scope, or GitHub reports no conflict | `skip` | Writes nothing | Nobody |
| GitHub's mergeability stays unknown after the last read | `skip` | Logs it, writes nothing | The next run reads it again |
| A hand-off marker names the live head | `skip` | Writes nothing | A person; a new head re-arms the task |
| A try marker names this main commit | `skip` | Writes nothing | The next main commit |
| A `claude/` head commit under 60 minutes old | `skip` | Writes nothing | The next run checks it again |
| On an `agent/` branch: a Rework round marker for the live head under 75 minutes old, or a queued Rework run | `skip` | Writes nothing | Rework; the next run checks it again |
| A conflict beyond the cap of 3 | `skip` | Writes nothing | The next main commit |
| A dry run, or a run started by a push | (plan only) | Writes nothing; the summary lists each decision | The clock, or a manual run |

The outcome of each fix leg, a closed list (`scripts/conflict_merge_workdir.py`):

| Situation | Outcome | What the run does | Who acts next |
| --- | --- | --- | --- |
| `bundle` committed a checked merge | `ready` | Uploads the bundle; the `push` job replaces this outcome with its own | The `push` job |
| GitHub took the push | `pushed` | One merge commit whose parents are the head and main, then the resolution comment | CI and `pr-review` on the merge commit; on an `agent/` branch, Rework after a non-pass review |
| Git merges main cleanly: GitHub's answer was stale | `clean` | Writes nothing, no model run | Nobody |
| The head moved after the gate, at the checkout or before the push | `moved` | Pushes nothing | The next main commit |
| Before the push, the pull request is closed, a draft or has `do-not-merge` | `closed` | Pushes nothing | Nobody |
| A conflicted path under `.github/workflows/` or `.claude/` (no model run), or the model gave up | `unsure` | Hand-off | A person, on the pull request |
| The check command failed on the resolution | `checks-red` | Hand-off; the fix leg's summary shows the failure lines of `check.log` | A person, on the pull request |
| `submit`'s third failed check, a marker or out-of-scope change at `bundle`, or a commit `push-bundle` rejects | `out-of-scope` | Hand-off | A person, on the pull request |
| GitHub refused the push | `push-refused` | Hand-off | A person, on the pull request |
| GitHub refused the push for lack of the workflows permission | `workflow-permission` | Hand-off | A person, on the pull request |
| A leg recorded no valid outcome, or `pushed` without its comment | (none) | Without an outcome the leg's report fails with `RUN FAILED`; in both cases the `handoff` job fails; no hand-off. Without an outcome it sets `needs-review`, because the next try waits for a new main commit | The [Fix task](triage-labels.md#fix-task) files it |

`unsure` carries a category: `protected-path` from `classify`, or the
model's `conflicting-intent`, `needs-context` or `unreadable-file`. A
hand-off swaps `ready-for-agent` for `ready-for-human` on the issue of an
`agent/issue-<n>` pull request whose body closes it, which also stops
Rework there. It adds `needs-review` to the pull request and posts one
comment with `<!-- conflict-merge-handoff head:<head sha> -->`, at most once
per head. Resolve the conflict, or push to the branch: a new head re-arms
the task. The task never arms or disarms auto-merge.

## Start a run by hand

Actions, conflict-merge, Run workflow. Leave `pr` empty to plan every open
pull request, or name one; clear `dry_run` to let the run write.

```bash
gh api --method POST \
  repos/fabiandistler/agents/actions/workflows/conflict-merge.yml/dispatches \
  --input - <<'JSON'
{"ref": "main", "inputs": {"pr": "<n>", "dry_run": "false"}}
JSON
```
