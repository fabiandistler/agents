# PR review runbook

For the repository maintainer, who operates the PR review workflow with admin
access to the repository settings.

`.github/workflows/pr-review.yml` assesses, reviews and labels every pull
request. It is a thin caller: the jobs live in the reusable workflow
`.github/workflows/factory-pr-review.yml`, which other repositories call at a
pinned commit ([ADR-0018](../adr/0018-reusable-factory-workflows.md);
[reusable workflow and inputs](pr-review-reusable-workflow.md)). The review
keeps one sticky comment up to date and requests the maintainer's review. For
a gated pull request it may also enable GitHub's native
[auto-merge](#auto-merge). It never approves, requests changes or merges
directly: GitHub's auto-merge merges once the required checks pass. Why, and
its limits: [ADR-0011](../adr/0011-pr-review-merge-exception.md),
[ADR-0025](../adr/0025-small-skill-edits-low-risk.md).

Related pages:

- [Software factory user guide](../factory/README.md) and
  [architecture](../factory/architecture.md): where the review sits among the factory's tasks
- [Labels and thresholds](triage-labels.md#pull-request-labels)
- [Troubleshooting and reading a run](pr-review-troubleshooting.md)
- [Acceptance record](pr-review-acceptance.md)
- In the review payload: [linked issues](pr-review-linked-issues.md), [PR comments](pr-review-comments.md)
- [Verdict status](pr-review-verdict-status.md)
- [Event policy for `pull_request_target`](pr-review-event-policy.md)
- [Reusable workflow and inputs](pr-review-reusable-workflow.md)
- [Auto-merge gates, ownership and revocation](pr-review-auto-merge.md)

## Contents

- [Jobs and security model](#jobs-and-security-model)
- [Auto-merge](#auto-merge)
- [Setup](#setup)
- [Rollout](#rollout)
- [Dry run](#dry-run)
- [Manual re-run](#manual-re-run)
- [Model change](#model-change)
- [Quota and cost](#quota-and-cost)
- [Disable and roll back](#disable-and-roll-back)
- [Known limits](#known-limits)

## Jobs and security model

The workflow triggers on `pull_request_target` (`opened`, `synchronize`,
`reopened`, `ready_for_review`, `labeled`) and on a manual `workflow_dispatch`
with a pull request number and `dry_run` (default `true`). A `labeled` event
reviews only for [`review:rerun`](#manual-re-run). From 2026-12-02
the `pull_request_target` trigger runs only with the event policy of
[setup step 8](#setup).

| Job | Permissions and secrets | Does |
| --- | --- | --- |
| `hold` | write: contents, pull-requests, issues; no model token | On a push, disables the bot's auto-merge; when `do-not-merge` is added, disables any auto-merge. Never enables. |
| `release` | read: contents, pull-requests, issues; write: statuses; no model token | When a person adds `human:released`, sets [`pr-review/verdict`](pr-review-verdict-status.md#review-gate) on the head from its gated status; no review. Never a label or auto-merge. |
| `assess` | read: contents, pull-requests, issues | `pr_github.py` fetches the context over REST; `pr_risk.py` classifies it. |
| `review` | `contents: read`, `id-token: write`; `CLAUDE_CODE_OAUTH_TOKEN`, optional `ANTHROPIC_API_KEY` | Installs a pinned Claude Code CLI; `pr_review.py` sanitizes and caps the input, runs `claude -p` in a base checkout, parses the verdict. |
| `publish` | write: contents, pull-requests, issues, statuses; no model token | `pr_publish.py` (run by `pr_publish_step.py` with the caller's switches) re-fetches, plans and, through `pr_apply.py`, writes, then sets [`pr-review/verdict`](pr-review-verdict-status.md). |

- **Base code only.** `pull_request_target` runs the workflow file and scripts
  from the default branch. No job checks out or executes the pull request
  head; the diff, file list and base files arrive through the REST API. A
  pull request that edits the pipeline is reviewed by the version on `main`.
- **Credential split.** Only `review` holds the model token, and it has no
  write scope. The jobs that write hold no model token and check out nothing;
  `review` checks out the caller's base with `persist-credentials: false`. The
  default of both workflow files is `permissions: {}`.
- **The model only advises, and only reads a base checkout**
  ([ADR-0023](../adr/0023-pr-review-reads-the-base-tree.md)): Claude Code CLI
  with `--tools Read,Grep,Glob --restricted`, a replaced system prompt, no
  settings, MCP servers or slash commands. Injected text can
  sway its verdict but cannot run a command, write, or read the token. Its risk can
  raise the path-based risk, never lower it. Title, body and diff are
  untrusted: HTML comments (in code diffs only neutralized), zero-width
  characters and base64 blobs are stripped. Unparseable output becomes
  `concerns` and `high`.
- **Drafts and forks** are assessed and labeled but not reviewed; their
  review is `skipped`. A fork's diff never reaches the job that holds a
  secret, and a fork never auto-merges.
- **Fresh data before writing.** `publish` re-fetches the pull request,
  plans, then re-fetches again right before the first write and re-plans
  from that data. If the head moved since the assessment, it aborts with
  `head_sha_changed`; a closed pull request aborts with
  `pull_request_closed`. Both write nothing.
- **One sticky comment.** It is found by the hidden marker
  `<!-- pr-review-bot -->` and the bot author; a human comment quoting the
  marker is never edited. An unchanged body is not rewritten.
- **Inline findings.** `publish` posts a `COMMENT` review on the assessed
  head. It anchors findings to added or context lines on the head side of the
  fresh diff. The sticky comment keeps the verdict and summary and lists
  findings without an inline location. If GitHub rejects the batch with HTTP
  422, the sticky comment lists all findings and publish reports the failure.
  The API does not guarantee that the error identifies individual comments,
  so the publisher keeps the batch together and withholds merge signals.
  A manual dry run prints the same inline plan unless the caller chose quiet
  logs. Rework still reads the review artifact. Inline replies and threads
  from earlier rounds do not affect a new round.
- **Reviewer.** `fabiandistler` is requested as reviewer. When the maintainer
  authored the pull request, GitHub refuses a self-review request, so
  `publish` assigns them and adds `needs-review`. A draft gets neither the
  request nor the assignment; the `ready_for_review` run asks for them.
- **Concurrency.** One group per pull request; a new push cancels the run for
  the old head. Each label event has its own group, so neither a
  `do-not-merge` hold nor a `review:rerun` run cancels a push review, or is
  cancelled by one. A manual dry run has its own group,
  `pr-review-<n>-dry-run`; a write dispatch shares the pull request's group. The group is defined in `factory-pr-review.yml` only; a caller
  defines none, because a group shared with the called workflow would cancel
  the caller.

Risk rules are `PATH_RULES` in `scripts/pr_risk.py`; the prompt is
`scripts/pr_review_prompt.md`.

## Auto-merge

`publish` enables GitHub's native auto-merge only when every gate holds on
the re-fetched data: `PR_AUTO_MERGE` is `true` (risk `low`) or `medium` (also
the medium tier), the review is a complete `pass`, the head is unchanged and
mergeable, and the head branch is not `agent/consolidation-*`. The bot owns
only the auto-merge it labelled `auto-merge:bot`, disables it on a push or a
worse verdict, and never merges directly. Gates, tier, ownership,
decision D: [PR review auto-merge](pr-review-auto-merge.md).

## Setup

All settings live under the repository's **Settings** tab.

1. **Model token.** *Secrets and variables → Actions → Secrets*:
   `CLAUDE_CODE_OAUTH_TOKEN`, made with `claude setup-token` from the
   maintainer's subscription. It is valid for one year; see
   [token renewal](#token-renewal). Every model task reads the same secret.
   Only the `review` step of `factory-pr-review.yml` sees it; the caller
   passes it by name. Without any credential every review is
   `review:unavailable` with `needs-review`. Why a subscription and not an
   API key: [ADR-0012](../adr/0012-pr-review-on-claude-subscription.md).
   Optional, tried first: [federation](factory-inputs.md#workload-identity-federation),
   then `ANTHROPIC_API_KEY` ([cost](#quota-and-cost)).
2. **Model (optional).** *Variables*: `PR_REVIEW_MODEL`, a Claude Code model
   alias (`sonnet`, `opus`, `haiku`) or full model name. Unset means `opus`
   (`DEFAULT_MODEL` in `scripts/pr_review.py`). Delete the variable if it
   still holds an OpenCode Zen model ID: the CLI rejects it, and every review
   becomes `review:unavailable`.
3. **Auto-merge switch.** *Variables*: `PR_AUTO_MERGE`. Leave it unset until
   step 5 of the [rollout](#rollout). Any value but `true` or `medium` keeps
   auto-merge off.
4. **Labels.** `publish` creates its ten labels on first use and leaves
   existing ones as they are. Create `review:rerun` and `human:released`
   (the [review gate](pr-review-verdict-status.md#review-gate)) once, one
   call each:
   `gh api repos/fabiandistler/agents/labels -f name=review:rerun`.
   `python3 scripts/factory_repo_setup.py labels` prints the colour and
   description onboarding gives them.
5. **Repository settings.** *General → Pull Requests*: **Allow auto-merge**
   on, **Automatically delete head branches** on (`delete_branch_on_merge`).
   On 2026-11-07 both were on. Check with
   `gh api repos/fabiandistler/agents --jq '{allow_auto_merge, delete_branch_on_merge}'`.
6. **Ruleset (one-time, manual).** *Rules → Rulesets → `default` → Require
   status checks to pass*: require `checks`, `bats`, `mermaid`, `secrets` and
   `pr-review/verdict` from GitHub Actions; add the last
   [in this order](pr-review-verdict-status.md#adding-it-to-the-ruleset).
   Then make `allowlist / allowlist` (`task-allowlist.yml`, ADR-0030) a
   required status check too; it is required since 2026-12-06.
   **Make a check required only after its workflow is on `main` and has run
   on the open pull requests.** A head without a required check cannot merge
   until a push starts the check. A newly merged workflow runs on an open
   pull request only after its next event, so check each open head with
   `gh api repos/fabiandistler/agents/commits/<head-sha>/check-runs --jq '.check_runs[].name'`;
   where the check is missing, push to the pull request, or close and reopen
   it, before you change the ruleset. On 2026-12-06 `allowlist` was required by
   07:44Z, but #1219 brought its workflow to `main` only at 08:22Z, so every
   open pull request waited for a push.
7. **Actions policy.** *Actions → General*: Actions enabled, and the
   allowed-actions policy permits `actions/checkout`, `actions/setup-python`,
   `actions/upload-artifact` and `actions/download-artifact` (all pinned to
   commit SHAs).
8. **Event policy (one-time, manual).** *Actions → Policies*: an active
   policy that allows `pull_request_target` and `workflow_dispatch` for
   `.github/workflows/pr-review.yml` only: the caller, which carries the
   trigger, not `factory-pr-review.yml`. From 2026-12-02 GitHub blocks
   `pull_request_target` in public repositories without one. Steps, check
   and sources: [pr-review-event-policy.md](pr-review-event-policy.md).

Nothing runs before the workflow is on the default branch: a dispatch needs
the file there, and `pull_request_target` reads it from there.

## Rollout

1. Merge the scripts, tests, docs and workflow with `PR_AUTO_MERGE` unset.
   From then on every pull request event writes labels and the comment.
2. Run the [Actions dry run](#dry-run) on an open docs-only pull request
   (Markdown files under `docs/` outside `docs/agents/`, `docs/adr/` and
   `docs/factory/`).
3. Observe for a week: labels, verdicts and the comment on real pull
   requests. Check that no `auto-merge:bot` label appears.
4. Make the [ruleset change](#setup) (step 6 of the setup).
5. Set `PR_AUTO_MERGE` to `true`, then record the acceptance runs in the
   [acceptance record](pr-review-acceptance.md).

**Test pull requests must still have checks running.** A docs pull request
whose CI finishes before `publish` runs is already mergeable, so GitHub
refuses to arm auto-merge as "clean" ([decision D](pr-review-auto-merge.md#gates)): the run
stays green but adds `needs-review` and nothing merges. To see an armed
auto-merge, open the test pull request (or push to it) and let `publish` run
while `checks`, `bats`, `mermaid` and `secrets` are still in progress.

## Dry run

**Locally, read-only.** Runs the same scripts against a real pull request.
Needs `gh auth status` to succeed. Run it from the repository root:

```bash
scripts="$PWD/scripts"; pr=NNN; out=/tmp/pr-review-$pr
mkdir -p "$out" && cd "$out"
export GITHUB_TOKEN="$(gh auth token)"
python3 "$scripts/pr_github.py" --repo fabiandistler/agents --pr "$pr" --output context.json
python3 "$scripts/pr_risk.py" --context context.json --output assessment.json
python3 "$scripts/pr_review.py" --context context.json --dry-run --output request.json  # no network
python3 "$scripts/pr_review.py" --context context.json > review.json  # claude -p if ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN is set (key first)
PR_AUTO_MERGE=true python3 "$scripts/pr_publish.py" --live --repo fabiandistler/agents \
  --pr "$pr" --assessment assessment.json --review review.json
```

The last command prints the plan: label changes, the comment body, the
reviewer action and `decision.auto_merge` (`enabled` for an eligible docs
pull request, else `off`, `kept`, `disabled` or `human`). Drop
`PR_AUTO_MERGE=true` to see today's behaviour. `--write` is refused outside
GitHub Actions (exit 7).

**In Actions.** Dispatch with the default `dry_run: true`:

```bash
gh api --method POST \
  repos/fabiandistler/agents/actions/workflows/pr-review.yml/dispatches \
  --input - <<'JSON'
{"ref": "main", "inputs": {"pr": "NNN", "dry_run": "true"}}
JSON
```

Or *Actions → pr-review → Run workflow*. A dry run calls the model once,
re-fetches the pull request, re-checks the head SHA and the policy on that
fresh data and plans exactly what a write run would, then writes nothing.
`hold` does not run on a dispatch. Check:

- a dry run has its own concurrency group (`pr-review-<n>-dry-run`), so it
  no longer cancels a review run of the same pull request, nor is cancelled
  by one; a second dry run of the same pull request cancels the first. A
  write dispatch (`"dry_run": "false"`) still shares the review run's group;
- `assess`, `review` and `publish` are green;
- the run summary under **PR review decision** shows the risk, the verdict,
  the auto-merge state and the planned labels;
- the pull request has no new labels or comments.

## Manual re-run

- **Fresh review of the same head,** such as after fixing the body: add
  `review:rerun`. It runs as a push would, and `publish` takes the label off;
  add it again to repeat ([ADR-0027](../adr/0027-review-rerun-label.md)).
- **Fresh review after a model or prompt change:** dispatch as above with
  `"dry_run": "false"`. It writes exactly what a pull request event would.
- **Usage limit:** the review-retry sweep re-runs it once after the reset
  ([ADR-0029](../adr/0029-review-retry-after-usage-limit.md)).
- **Same run again** (a red job after a transient failure):
  `gh run rerun <run-id>` on the same commit; `--failed` only for a red
  job, as a `review:unavailable` run is green.
- **No verdict on the head:** dispatch with `"dry_run": "false"`
  ([verdict status](pr-review-verdict-status.md)).
- **A new push** always triggers a fresh assessment and review.

## Model change

The default is the alias `opus`, which follows the current Opus model, so
it does not go stale. A misspelled model fails safe as `review:unavailable` on
every pull request.

1. Check the name locally: `claude -p --model <name> --tools "" 'Say OK'`.
2. Set the repository variable `PR_REVIEW_MODEL` to it. No code change is
   needed; unset it to return to the default.
3. Dispatch a dry run and check that the review is not `unavailable`.

Changing `DEFAULT_MODEL` itself is a `scripts/pr_*` change, so its pull request
is high risk and needs a human review.

### CLI update

The review job installs `@anthropic-ai/claude-code` at the exact version
pinned in `.github/workflows/factory-pr-review.yml`; the next step hands it
the token. Dependabot does not update it. To update, check the release notes,
change the version, and dispatch a dry run before merging. A test fails if the
pin loses its exact version. First rerun the ADR-0013 sandbox check.

### Token renewal

`claude setup-token` tokens last one year. An expired token makes every review
`review:unavailable`. Run `claude setup-token` locally and replace the secret
`CLAUDE_CODE_OAUTH_TOKEN`; the other model workflows pick up the same value.

## Quota and cost

- One review job makes one `claude -p` call of up to 40 turns, 600 seconds.
  Other label events, drafts and forks make none. The input is capped:

  | Cap | Limit | Effect |
  |---|---|---|
  | Diff fetched | 400 KiB | partial |
  | Diff | 2000 lines, 200,000 bytes | partial |
  | Base contents, fetched and sent | 20 files, 100,000 bytes | files named |
  | Base tree paths | 5000 fetched, 20,000 bytes sent | list cut |
  | Title, body | 500, 50,000 bytes | noted |
  | Linked issue | title 500, body or brief 20,000 bytes | noted |
  | Comment | 10,000 bytes | older ones dropped |
  | Standards file | 65,536 bytes | run stops |
  | Request total | 300,000 bytes, about 75k tokens | see below |

  Only a diff cut is partial. Over the total, base contents go first. The
  payload and comment name the files sent without base content and, on a diff
  cut, the last file shown in full and the files not shown.
- Each review draws on the maintainer's Claude subscription usage limits,
  shared with interactive Claude Code use. With `ANTHROPIC_API_KEY` set, it
  first spends the linked Console organization's credits: the plan's monthly
  ones, then any purchased credit or auto-reload, which is real money
  ([ADR-0036](../adr/0036-api-key-before-subscription-token.md)). Forks
  are never reviewed, so outsiders cannot spend the quota. A reached limit or an outage yields `review:unavailable` and no
  auto-merge, never a pass. `opus` uses the quota faster than `sonnet`.
- Anthropic sizes subscription limits for ordinary, individual use. One
  review per push in the maintainer's own repository is that; do not reuse
  the token for other people's repositories.
- The repository is public, so standard runners cost no Actions minutes.

## Disable and roll back

Before a step that stops reviews, remove `pr-review/verdict` from the
ruleset, or merges wait.

- **Stop auto-merge:** delete `PR_AUTO_MERGE` or set it to `false` (`true`
  stops only the medium tier). The next run per pull request disables the
  bot's own auto-merge. To stop one pull request at once, add `do-not-merge`.
- **Stop model calls:** delete `CLAUDE_CODE_OAUTH_TOKEN`,
  `ANTHROPIC_API_KEY` and `ANTHROPIC_FEDERATION_RULE_ID` (the token also stops
  the implementer, Rework, Retro, the issue triage and the skill audit), or
  pause the workflow as below. Pull requests keep their
  risk labels and comment, with `review:unavailable`.
- **Pause everything:**
  `gh api --method PUT repos/fabiandistler/agents/actions/workflows/pr-review.yml/disable`
  (resume with `.../enable`). A disabled workflow cannot be dispatched.
- **Remove:** revert the merge commit in a pull request. Labels and bot
  comments stay; `gh api --method DELETE repos/fabiandistler/agents/labels/risk:low`
  deletes a label from every pull request.

## Known limits

- **Interactive agents still never merge.** The merge guard
  (`scripts/pr_merge_guard.py`, `merge-guard` plugin) is unchanged and blocks
  agents from merging and from enabling auto-merge.
- **No `unlabeled` trigger.** Removing `do-not-merge` re-arms nothing until
  the next push, a `review:rerun` label or a dispatch with `"dry_run": "false"`.
- **Small race.** `do-not-merge` added between the final re-fetch and the
  enable write leaves auto-merge on until the `labeled` run of `hold`
  disables it moments later.
- **Fork pull requests are never reviewed by the model,** including those
  from the maintainer's own fork.
- **Partial reviews never auto-merge.** A capped or unavailable diff, or
  hidden markup (HTML comments, hidden elements, zero-width characters,
  base64 blobs) removed from the diff, marks the review partial in the
  comment. Base contents cut to the cap do not. A docs
  pull request that adds a Markdown comment therefore waits for a human.
