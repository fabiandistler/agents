# PR review verdict status

For the repository maintainer. The `publish` job of
`.github/workflows/factory-pr-review.yml`, called by
`.github/workflows/pr-review.yml`, sets the commit status `pr-review/verdict`
on the head SHA it reviewed, as its last write. Once the ruleset requires it,
every merge, a hand-armed auto-merge included, waits until the review of that
head is published. It does not judge the verdict, the review stays advisory
([ADR-0011](../adr/0011-pr-review-merge-exception.md), amendment of
2026-11-11), with one exception: the [review gate](#review-gate) on reach
paths. Jobs and the security model are in the
[runbook](pr-review-runbook.md).

## States

| Review of the head | State | Merge |
| --- | --- | --- |
| No run has published yet (new push, run still going) | none: GitHub shows *Expected — Waiting for status to be reported* | waits |
| `pass`, `concerns` or `block`, partial or not, no reach path changed | `success` | may proceed |
| `pass` on a reach path | `success` | may proceed |
| `concerns` or `block` on a reach path, not released | `failure` | waits for the maintainer's [`human:released`](#review-gate) |
| `concerns` or `block` on a reach path, released by the maintainer | `success` | may proceed |
| `review:unavailable` | `error` | waits for a [re-run](#escape-a-head-without-a-verdict) |
| Draft | `pending` | waits for the `ready_for_review` run |
| Fork (never reviewed by the model) | `success` | may proceed; the maintainer reviews it |

The status links to the run that set it. The `publish` step summary shows the
state as `pr-review/verdict: …`.

## Guarantees

- **Nothing sets it green ahead of time.** A status belongs to a commit, so a
  push starts the new head with no status. No job writes a placeholder: the
  missing required status is the wait.
- **A failed or skipped run leaves no green.** A dry run writes nothing. A
  run whose assessment failed skips `publish`. A run that aborts
  (`head_sha_changed`, `pull_request_closed`) writes nothing. When an earlier
  write of the same run fails, `publish` withholds `success` and goes red;
  `gh run rerun <run-id> --failed` sets it. A refused auto-merge enable is
  the exception: it leaves auto-merge off, so `publish` still sets the
  status. Nor does a failed inline review withhold it once its fallback is written.
  A refusal for a pull request that is already mergeable or has a
  failing check keeps the run green ([decision D](pr-review-auto-merge.md#gates));
  any other refusal turns it red alone.
- **Only this context.** `publish` and `release` hold `statuses: write`,
  which could set any status. The writer (`scripts/pr_actions.py`) refuses
  any other context and any commit but the assessed head, so neither job can
  touch `checks` or another required check. It refuses `failure` unless the description
  starts with the review gate's `Gated: `, so only the gate turns it red.

## Review gate

Issue #1199, [ADR-0032](../adr/0032-reach-concerns-human-release.md). A
pull request that changes a **reach path** and gets a
`concerns` or `block` verdict keeps `pr-review/verdict` red until the
maintainer adds `human:released`. Factory and interactive pull requests are
gated alike.

- **Reach paths** are one list, `REACH_PATHS` in `scripts/pr_risk.py`:
  `.github/workflows/`, `scripts/pr_review_prompt.md`, `scripts/pr_card_prompt.md`, `scripts/pr_risk.py`,
  `scripts/self_merge_paths.py`, `scripts/pr_auto_merge.py`,
  `install.sh`, `scripts/install/`, `instructions/`, the guard plugins
  `merge-guard` and `secret-guard`, their scripts and their opencode adapters
  (`scripts/opencode/pr-merge-guard.js`, `secret-read-guard.js`), and
  `scripts/check_*`.
  A rename counts its old path too, and an unreadable file list counts as
  reach. The assessment JSON carries `reach` and `reach_paths`.
- **Release:** read the review comment, then add `human:released`. Only the
  maintainer's own label event counts (`scripts/pr_release.py`): `publish`
  reads the latest `labeled` event for it and ignores one set by a bot, the
  App or anyone else, as [ADR-0027](../adr/0027-review-rerun-label.md)
  ignores bot senders. A label the App or `github-actions[bot]` sets
  releases nothing. GitHub cannot tell the maintainer from an agent that
  acts under the maintainer's account with their token: an interactive
  agent never adds `human:released`. The merge guard
  (`scripts/pr_merge_guard.py`) blocks the usual forms: `gh pr edit`/`gh
  issue edit --add-label`, `gh pr create --label`, `gh api` or `curl` label
  writes on an issue or pull request, and tool calls with a `labels`
  argument. It does not see GraphQL mutations that take label node IDs
  (`addLabelsToLabelable`, `labelIds` on `updateIssue`/`updatePullRequest`/`createIssue`), a `gh` alias or a script file, or an agent
  without the guard installed.
- **A push takes the release off:** the `hold` job removes `human:released`
  with the `review:*` labels, so the gate applies to the new head. Should
  the hold not run or fail, the release still covers one head: `publish`
  counts the maintainer's event only when it is newer than the push of the
  head commit, from the head branch's repository activity, and the latest
  force push. The committer date would not do: the pusher sets it.
- **Emergency exit:** the ruleset's admin bypass.
- **Setup:** create the label once, as `publish` never adds it:
  `gh api repos/fabiandistler/agents/labels -f name=human:released`.

`publish` evaluates the release whenever it runs, and adding
`human:released` runs the model-free `release` job, so the label alone turns
a gated head green, without a new review. `release` reads the verdict from
the head's gated status, which `publish` set on that commit, and writes the
status `publish` would write. It writes nothing for a head whose review still
runs (that `publish` reads the release), for any other status, or for anyone
else's label. A `publish` that writes at the same moment can overwrite it;
add the label again, or add `review:rerun`
([manual re-run](pr-review-runbook.md#manual-re-run)).

## Escape: a head without a verdict

Dispatch the workflow with `"dry_run": "false"` for the pull request
([manual re-run](pr-review-runbook.md#manual-re-run)). The dispatch reviews
the current head and sets the status on it. This covers:

- pull requests opened before the status existed;
- pull requests whose events start no workflow, such as one opened with
  another workflow's `GITHUB_TOKEN`;
- an unavailable review, once its cause is fixed
  ([troubleshooting](pr-review-troubleshooting.md#symptoms)).

When the review cannot run at all (token expired, workflow paused or
removed), every pull request waits. Fix the cause, or remove
`pr-review/verdict` from the ruleset
([disable and roll back](pr-review-runbook.md#disable-and-roll-back)).

## Adding it to the ruleset

A one-time manual step (runbook [setup](pr-review-runbook.md#setup), step 6),
in this order:

1. Merge the change that sets the status, and wait until one pull request
   shows `pr-review/verdict`. GitHub offers a check in the ruleset only after
   it has reported in the repository within the past seven days.
2. *Rules → Rulesets → `default` → Require status checks to pass*: add
   `pr-review/verdict` (and `bats`) with GitHub Actions as the source.
   `publish` writes the status with the workflow's `GITHUB_TOKEN`. If the next
   pull request's merge box does not count the status, set that check to any
   source.
3. Push to, or dispatch with `"dry_run": "false"` for, each pull request that
   is still open; until then it has no status on its head and waits.

Inspect the ruleset with `gh api repos/fabiandistler/agents/rulesets`.
