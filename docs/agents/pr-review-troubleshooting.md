# PR review troubleshooting

For the repository maintainer, when a run of `.github/workflows/pr-review.yml`
is red or a pull request carries labels you did not expect. Setup and the
security model are in the [runbook](pr-review-runbook.md); the label meanings
in [triage-labels.md](triage-labels.md#pull-request-labels). Failures of the
other factory tasks: the [user guide's troubleshooting](../factory/README.md#troubleshooting).

## Read a run

```bash
gh run list --workflow pr-review.yml --limit 5
gh run view <run-id>
gh run view <run-id> --log-failed
gh run download <run-id> -n pr-review
```

Artifacts: `pr-context` (the fetched pull request, including the diff),
`pr-assessment` (path risk and reasons), `pr-review` (verdict, findings, raw
model text). The `publish` step summary, **PR review decision**, shows the
risk, review status, verdict, auto-merge state, the `pr-review/verdict` state
and the labels the run added and removed; the full plan JSON follows it.

Every `scripts/pr_*.py` command line but `pr_card.py`, whose code 1 means no
reading card, shares one exit-code table (`scripts/pr_cli.py`); a code means
the same failure in every script:

| Code | Failure | Returned by |
| --- | --- | --- |
| 1 | a write action failed | `pr_publish.py`, `pr_apply.py` |
| 2 | usage | all |
| 3 | bad input file (context, assessment, review, response or plan) | `pr_risk.py`, `pr_review.py`, `pr_publish.py`, `pr_apply.py` |
| 4 | GitHub fetch failed | `pr_github.py`, `pr_risk.py`, `pr_publish.py` |
| 5 | missing `GITHUB_TOKEN` | `pr_github.py`, `pr_risk.py`, `pr_publish.py`, `pr_apply.py` |
| 6 | output file (`--output`, `--summary`) not writable | `pr_github.py`, `pr_risk.py`, `pr_review.py`, `pr_publish.py` |
| 7 | `--write` outside GitHub Actions | `pr_publish.py`, `pr_apply.py` |
| 8 | review unavailable (failed model call, such as a provider's HTTP 429), only with `--fail-on-unavailable`; exits after publishing `review:unavailable`, on purpose | `pr_publish.py` |

The jobs run `pr_github.py` and `pr_risk.py` (assess), `pr_review.py` and
`pr_card.py` (review) and `pr_publish.py` (hold, release, and publish through
`pr_publish_step.py`, which exits with its code). A provider failure is never a
red run unless the caller sets `fail_on_unavailable` (code 8 above):
`pr_review.py` exits 0 and the pull request shows `review:unavailable`.

## Symptoms

| Symptom | Check and recovery |
| --- | --- |
| Red run on a pull request event, no job ran, an error annotation says the event `pull_request_target` is not allowed | GitHub's default policy blocks the trigger in public repositories (from 2026-12-02, and during the brownouts before). Create the [event policy](pr-review-event-policy.md) of setup step 8, then push to the pull request or dispatch with `"dry_run": "false"`. |
| Labels missing after a green run | The run planned no change or aborted. Read the step summary: `aborted: head_sha_changed` means a push superseded the run (wait for the newer run); `pull_request_closed` needs no action. |
| `publish` or `hold` red with HTTP 403 | A write scope was refused. Check *Settings → Actions → General*: the policy must allow the jobs' `contents`, `pull-requests` and `issues` write scopes, and `statuses` for `publish`. Auto-merge writes also need **Allow auto-merge** on. The model token grants none of these. |
| `review:unavailable` on every pull request | Missing or expired `CLAUDE_CODE_OAUTH_TOKEN` ([token renewal](pr-review-runbook.md#token-renewal)), a `PR_REVIEW_MODEL` the CLI does not know (such as an old OpenCode Zen ID), a failed CLI install, a reached subscription limit or an outage. The review artifact's summary says whether the provider is not configured or the call failed. A failed call leaves one line in the `Review the diff` step log, `pr_review.py: the claude CLI …`, with the CLI's own reason (for example `api_error_status=401` for an expired token). With `ANTHROPIC_API_KEY` set, a failed key call (a revoked key, used-up credits) first logs `pr_review_claude: the API key call failed …`; the token call after it decides the status ([ADR-0036](../adr/0036-api-key-before-subscription-token.md)). The `Install Claude Code` step log shows install failures. Fix the cause, then follow the [manual re-run](pr-review-runbook.md#manual-re-run). Never paste the token into an issue or log. |
| Warning *No reading card* on a green run | The review is published without the card and its findings. Nothing is broken, but auto-merge does not arm, and without an agent at work it is your turn (`needs-review`). The `Review the diff` step log names the cause: a line `pr_card.py: no card: …` for a failed call or a wrong answer, exit 3 for a bad input file, exit 124 for more than 240 seconds, a traceback for missing criteria. Nothing retries it: to get a card for this head, add `review:rerun` ([ADR-0043](../adr/0043-reading-card.md)). |
| Stale decision: labels or auto-merge from an older head | Each push runs `hold`, which disables the bot's auto-merge at once, and a fresh assessment. If the newest run was cancelled or failed, dispatch with `"dry_run": "false"` for that pull request. |
| Conflicting labels, such as `risk:low` and `risk:high` together | Someone added a label by hand. The next successful `publish` keeps one label per family and removes the rest. Do not edit labels to override the policy; change `scripts/pr_risk.py` in a reviewed pull request instead. |
| Auto-merge not armed; comment says it could not be armed | GitHub refused to arm auto-merge because the pull request was already mergeable with its checks done, or had a failing check (decision D). The run stays green and asks for your click. Fix a failing check, then merge by hand if you agree. |
| `do-not-merge` removed, but auto-merge stays off | Intended: there is no `unlabeled` trigger. Push a commit, add `review:rerun`, or dispatch with `"dry_run": "false"` to let `publish` decide again. |
| `review:rerun` stays on, no new review | A bot added it (only a person's label starts a review), the assessment failed, or the head branch is in `skip_head_prefixes`: `publish` did not run. Take the label off and add it again. |
| Auto-merge you enabled was disabled | Either `do-not-merge` was on the pull request (it disables any auto-merge), or the pull request carried `auto-merge:bot`, so the bot treated it as its own. Do not add `auto-merge:bot` by hand. |
| `publish` or `hold` red: `disable_auto_merge` failed, `auto-merge:bot` still on | Intended: the label stays so the bot still owns the armed auto-merge. The next push runs `hold` again; or `gh run rerun <run-id> --failed`, or dispatch with `"dry_run": "false"`. |
| `publish` red: `enable_auto_merge` *not sent: an earlier action failed* | Intended: like the green verdict status, a run that failed to publish its verdict does not let the merge go ahead, and a failed label write would leave the auto-merge without `auto-merge:bot`. Fix the failed action, then `gh run rerun <run-id> --failed`. |
| `publish` red: `enable_auto_merge` failed, but `pr-review/verdict` is set | GitHub refused to arm auto-merge for a reason decision D does not cover, such as *Auto merge is not allowed for this repository* (turn on **Allow auto-merge**). Auto-merge stays off; the verdict status is still published. Fix the cause, then `gh run rerun <run-id> --failed`, or merge by hand. |
| Bot auto-merge stays on after a worse verdict | `auto-merge:bot` was removed by hand, so the bot now treats the auto-merge as a human's and leaves it alone. Disable it in the pull request page, or add `do-not-merge`. |
| Docs pull request merged, but no CI run on `main` | Expected: a merge through auto-merge armed with `GITHUB_TOKEN` starts no `push` workflow. CI on `main` runs with the next human push. |
| Pull request merged before `bats`, `mermaid`, `secrets`, `allowlist` or the review finished | The ruleset does not yet require all six checks: `checks`, `bats`, `mermaid`, `secrets`, `allowlist / allowlist` and `pr-review/verdict`. Make the one-time [ruleset change](pr-review-runbook.md#setup). |
| Retro pull request merged with a red `allowlist / allowlist` | The check was removed from the `default` ruleset's required checks. Make it required again ([setup step 6](pr-review-runbook.md#setup)), and revert the paths outside the list. |
| Merge blocked: `pr-review/verdict` *Expected — Waiting for status to be reported* | No run has published a verdict for this head yet. Wait for the run of the latest push. With no run (an older pull request, or one opened by another workflow's `GITHUB_TOKEN`), dispatch with `"dry_run": "false"`. See [verdict status](pr-review-verdict-status.md). |
| `pr-review/verdict` red, its description starts `Gated:` | The [review gate](pr-review-verdict-status.md#review-gate): a `concerns` or `block` verdict on a reach path ([ADR-0032](../adr/0032-reach-concerns-human-release.md)). Read the review comment, then either push a fix or, as the maintainer, add `human:released`: the model-free `release` job turns the status green without a new review. A push takes `human:released` off, and the new head waits for its own review; a `concerns` or `block` verdict on it needs a new release. Still red with the label on: a bot, the App or another account added it, which releases nothing; the `pr-review / release` job failed (read its run); or a `publish` of the same head wrote after it. Add the label again, or add `review:rerun`. |
| `pr-review/verdict` is `error` | The review was unavailable (row `review:unavailable` above). Fix the cause, then dispatch with `"dry_run": "false"`; any verdict turns it green, except a gated verdict on a reach path ([review gate](pr-review-verdict-status.md#review-gate)). |
| `publish` red with the annotation `REVIEW UNAVAILABLE: provider limit (HTTP 429)` (or 529), and no `factory-failure` issue | Intended: the provider was at its usage limit or overloaded, and `fail_on_unavailable: true` turned the run red after publishing. Nothing is broken, so the Fix task files no issue; the pull request's `review:unavailable` is the signal, with `needs-review` where nothing starts the review again. On a 429 the sticky comment names the limit, 5-hour or weekly, and its reset ([ADR-0029](../adr/0029-review-retry-after-usage-limit.md)). After the reset the review-retry sweep re-runs it once; a weekly limit without a reset time, or a second 429, needs the [manual re-run](pr-review-runbook.md#manual-re-run). The `review-retry` run lists why it skipped each pull request. |
| A pull request stays `review:unavailable` past its reset, and a `review-retry` run is red | The sweep failed to post its marker or to dispatch the review. The Fix task files the red run where `fix-task.yml` lists `review-retry` ([optional onboarding](factory-onboarding-optional.md#review-retry)). The red run's log names the failed call. A failed dispatch has spent the head's retry: add `review:rerun` for the [manual re-run](pr-review-runbook.md#manual-re-run). |
| `review-retry` runs cancelled | Expected: while a reset lies ahead, each completed review starts a waiter that replaces the last one; the newest still sweeps at the reset. A pending sweep that a newer sweep replaces also shows as cancelled; the newer sweep does its retries, but a newer `sweep-at-reset` starts no waiter, so a reset still ahead waits for the hourly clock or the next completed review ([ADR-0029](../adr/0029-review-retry-after-usage-limit.md)). |
| A review the sweep re-ran is red (a `pr-review` run of event `workflow_dispatch`), with no `factory-failure` issue | Expected: a run the sweep dispatched with `GITHUB_TOKEN` starts no `workflow_run`, so the Fix task never sees it ([ADR-0029](../adr/0029-review-retry-after-usage-limit.md), Consequences). The sweep does not retry that head again: read the run's log, then add `review:rerun`. |
| `pr-review/verdict` stays `pending` | The pull request is a draft. Mark it ready for review; that run sets the status. |
| `publish` red and `pr-review/verdict` not set | An earlier write of the run failed, so `publish` withheld the green status. Read the failed action in the step summary, then `gh run rerun <run-id> --failed`. A 403 on `/statuses/` means the `statuses: write` scope was refused (row `publish` or `hold` red with HTTP 403). |
| Duplicate sticky comments | Check for runs that bypassed the per-pull-request concurrency group. `publish` edits only the comment the bot authored with the marker; delete the extra ones by hand. |
