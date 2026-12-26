# ADR-0040: Conflict merge merges main into a conflicted bot pull request, once per main commit

## Status

Accepted (2026-12-14) by the maintainer, as decided in the spec #1461
(section "Maintainer decisions (2026-12-14)"). Departs, for merge commits
only and only after 60 minutes, from
[ADR-0026](0026-rework-serves-all-agent-branches.md)'s reason for keeping
bots out of `claude/` branches; 0026's decision for Rework stands. Rework
([ADR-0015](0015-rework-task.md)), the PR review and auto-merge
([ADR-0011](0011-pr-review-merge-exception.md)) are unchanged.

Amended 2026-12-14: the maintainer revised Q2 of the spec, so agents also
runs the gate on a daily schedule (see *Trigger*).
Amended 2026-12-25: a leg without an outcome sets `needs-review`, no hand-off.

Amended 2026-12-15: spec #1461's *Revision 2026-12-15* splits the fix into
a fix job without a push token and a push job with the App token (see *Two
jobs*); a push run only plans until the action accepts the push event.

Amended 2026-12-15 by the maintainer after run 49603865875: the model only
resolves, and a plain step after the model step runs the check command,
commits and bundles (see *The fix*).

Amended 2026-12-15 by the maintainer after run 49617760090: diagnose first;
a failed merge-and-push subcommand leaves a diagnostic that the report step
prints (see *Live runs*).

## Context

When main moves, a pull request from a bot or Claude branch can stop merging
cleanly. No factory task merges main into a pull request branch, and main
moving fires no event on the pull request. GitHub runs no `pull_request`
workflow on a conflicted pull request, so the required `secrets` and
`allowlist` checks never report; the publisher arms auto-merge only while
GitHub reports the pull request mergeable. The pull request stalls until the
maintainer resolves the conflict by hand.

Evidence, read 2026-12-14:

- #1449 (`agent/issue-1442`) was conflicted (`mergeable: false`,
  `mergeable_state: dirty`); at 16:25Z so were #1413 (`agent/issue-1389`)
  and dotfiles#204 (`agent/issue-202`).
- Earlier conflicts were resolved by hand: home#105 (a `claude/` branch) and
  repo-maintenance#388 (`agent/issue-380`). On 2026-11-14 `update-branch`
  answered 422 on #826's conflicts, and a subagent merged main by hand
  ([missing pull request runs](../wiki/problems/missing-pull-request-runs.md)).
- A commit search lists 64 merge commits into `agent/` branches of this
  repository, nearly all made by the maintainer in GitHub's web UI.
- repo-maintenance#407 read `mergeable: null` (`unknown`), and two minutes
  later `true` (`behind`): GitHub computes mergeability lazily.

## Decision

- **A new task, Conflict merge, not an extension of Rework.** Rework fixes
  review findings after a review; this task merges main after a push to main.
  Caller `conflict-merge.yml`, reusable `factory-conflict-merge.yml`,
  variable `CONFLICT_MERGE_MODEL` (default `opus`,
  [ADR-0024](0024-review-rework-retro-on-opus.md)). Other repositories call
  it through a thin caller pinned to a commit SHA
  ([ADR-0018](0018-reusable-factory-workflows.md)).
- **Scope.** An open, non-draft pull request into the default branch from a
  same-repository branch starting with `agent/`, `maintenance/` or `claude/`,
  not labelled `do-not-merge`. Not Dependabot, human branches or forks.
- **Live sessions.** A `claude/` pull request is skipped while its head
  commit's committer date is less than 60 minutes old; the next push to main
  checks it again. `agent/` and `maintenance/` get no such wait.
- **Trigger.** A push to the default branch; also a manual run for one pull
  request, a dry run by default. No schedule (Q2): a merge by the bot's
  auto-merge starts no `push` run, so its main commit is checked at the next
  push by a person. Revisit when bot auto-merges become common.
  *Amended 2026-12-14 (Q2 revised):* in agents also a model-free daily
  schedule that plans like a push run, as the medium tier
  ([ADR-0038](0038-medium-auto-merge-tier.md)) would have armed 44 of 112
  medium pull requests in a month. Other repositories keep push and manual.
  *Amended 2026-12-15:* a push run only plans until `claude-code-action`
  accepts `push`; the schedule and a manual run fix (see *Push runs only
  plan* below).
  *Amended 2026-12-16:* the schedule had never fired. The `claude` account
  wrote its cron line and a merge commit kept that, so GitHub ties the line
  to no person (#864). The line moves to 04:41 in a squash-merged PR.
- **Lazy mergeability.** A model-free gate reads every in-scope pull request
  once, then re-reads those still `null` up to five more times, about two
  minutes in all. Only `mergeable: false` with `mergeable_state: dirty` is a
  conflict; a pull request still `null` is skipped as `unknown`. A stale
  conflict ends model-free as `clean` when git merges cleanly.
- **Markers.** Before any fix, the gate posts
  `<!-- conflict-merge main:<main sha> head:<head sha> -->`: one try per pull
  request and main commit, spent even if the fix fails. A hand-off posts
  `<!-- conflict-merge-handoff head:<head sha> -->`, at most once per head.
  Only the workflow bot's markers count. Both live in the handoff protocol
  module.
- **The fix.** A model-free step merges main with `git merge --no-ff
  --no-commit`, never a rebase or force-push. One model run edits only the
  conflicted files. A script pushes only if no conflict marker remains, no
  other path changed, the caller's check command passes, and a re-read of the
  pull request shows it still open, not a draft, not `do-not-merge` and at
  the same head. The push starts CI and a normal review.
  *Amended 2026-12-15:* the push job checks the parents, the changed paths
  and the markers again on the bundled commit. The check command runs only
  in the fix job, beside code the model edited, so its result is as
  trustworthy as that job; the pushed commit's CI is the binding check.
  *Amended 2026-12-15 (check in a plain step):* live run
  [49603865875](https://github.com/fabiandistler/agents/actions/runs/49603865875)
  (fix job 152754508235, throwaway #1497, whose checks are green in CI)
  ended `checks-red`. Its step summary showed `scripts/check_all.sh` with
  18 failed tests, all in `scripts/test_conflict_merge_push_bundle.py`
  (`assert 1 == 0` in each refusal case; `git fetch exited 1` in
  `test_a_github_api_error_leaves_the_bundle_ready`); the same merge checked
  green in a session and in CI. The model ran `bundle`, and with it the
  check command, through its Bash tool inside `claude-code-action`, which
  differs from a plain step in ways not pinned down (git config, `TMPDIR` or
  the sandbox; `agent_run_settings.py` only adds PreToolUse hooks). There the
  model also chose when and how the check ran, beside code it edited. The
  maintainer decided that the model only resolves. Its tool call `submit`
  keeps the cheap loop (stage, markers, unmerged paths, scope: exit 3 and
  retry, the third failure final `out-of-scope`) and records the staged tree
  and the notes in `resolution.json`; `give-up` stays. A plain step after the
  model step, `bundle`, checks HEAD and MERGE_HEAD, the markers and the scope
  again, ends `out-of-scope` when a conflicted file changed after the last
  `submit`, then runs the check command as before (once more after a rewrite
  of conflicted paths, red on a change outside them, the reason recorded),
  commits as the workflow bot and writes the bundle. It takes the check
  command from the caller's input through `env`, never from a file in the
  work directory, yet it still runs the factory scripts and the repository
  code, which the model could edit during its turn. A model that records
  nothing still ends RUN FAILED; this amendment left the push job and
  `push-bundle` unchanged. *Amended after run 49617760090:* the step also
  runs after a failed model step (`!cancelled()`), so a resolution
  submitted before the failure still gets checked and bundled. The classify
  step sets `conflict` only once the merge is under way, so a failed setup
  command still skips the model and `bundle`.
- **Hand-off.** When the checks fail, the model is unsure, a conflicted path
  lies under `.github/workflows/` or `.claude/`, or the push is refused, the
  pull request gets one bot comment naming the outcome and `needs-review`;
  the issue of an `agent/issue-<n>` pull request goes from `ready-for-agent`
  to `ready-for-human`. A hand-off blocks later tries until a new head
  re-arms it (Q1).
- **Workflow permission (Q3).** The Claude GitHub App has no workflows
  permission. Whether GitHub refuses a merge commit that only carries
  workflow changes already on main is unverified; the script names such a
  refusal `workflow-permission`, and the first live run settles it.
  *Settled 2026-12-16:* run 49733748633 pushed a merge commit that carries
  six workflow files from main; GitHub accepted it.
- **Two jobs (amended 2026-12-15, #1469).** The `fix` job holds only
  `contents: read`: the model resolves and submits, a plain step after it
  (`conflict_merge_push.py bundle`) runs the check command and commits, and
  the job uploads the bundle with its outcome
  (artifact `conflict-merge-<pr>`). It passes `github_token:
  ${{ secrets.GITHUB_TOKEN }}`, so the action mints no App token, and it has
  no `id-token: write` either: any step there runs code the model edited,
  and with that scope it could exchange an OIDC token for the App token
  itself. The
  `push` job, for a `ready` outcome only, checks out nothing but the factory
  scripts and holds only `id-token: write`; a `claude-code-action` step
  whose one allowed tool is the `push-bundle` command the job built from the
  checked values gets the App token. Both model steps pass
  `claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}` and no
  federation input
  ([ADR-0041](0041-workload-identity-federation.md), amendment 2026-12-15).
  The model's instructions live in `scripts/conflict_merge_prompt.md` in
  the factory checkout.
- **Push runs only plan (2026-12-15).** `claude-code-action` at the pinned
  v1.0.295 throws `Unsupported event type: push` (`src/github/context.ts`),
  so a push run would spend the try markers and then fail. It plans like a
  dry run; the daily schedule and a manual run with `dry_run: false` fix.
  Revisit when the action accepts `push`, or relay the push run to a
  `workflow_dispatch`.
- **Byte budget (2026-12-15).** #1469 capped both jobs at 9,000 bytes and
  the file at 15,000. Each job carries the fetch, the check of the gate's
  values, the model step, the report and the artifact step, so the two jobs
  take 10,699 bytes and the file 15,527 (12,753 and 17,582 before the
  credential probe went with ADR-0041's amendment). The hand-off job (#1471)
  adds 1,804 bytes, so the file takes 17,331, under #1471's 18,500. Its
  writes live in `scripts/conflict_merge_handoff.py`, not in the gate CLI as
  the spec drafted: the gate CLI is near the 20,000-byte file-size hook.
  The plain check step brings the two jobs from 10,755 to 10,985 bytes and
  the file from 17,477 to 17,820: the check command moved from the classify
  step to it, and its reason went to the file's header comment. Its
  `!cancelled()` costs 23 bytes, joining its `run` lines saves 26, and
  writing classify's `conflict` only after the merge started saves 34, so
  the jobs take 10,948 bytes and the file 17,783.
- **Live runs (2026-12-15).** The App token exchange accepts a dispatch
  only while the calling workflow matches the default branch
  ([ADR-0018](0018-reusable-factory-workflows.md)), and main's
  `conflict-merge.yml` passes no secret. So the first run,
  [49535788679](https://github.com/fabiandistler/agents/actions/runs/49535788679),
  ran from a variant branch with main's caller and `id-token: write` in the
  fix job, for throwaway #1491. The gate posted its try marker; the fix leg
  classified one conflict, ran the setup command and started the merge; the
  probe logged "agent_run_credential: API credit, the one-token call
  succeeded". The model step then ended after 416 ms with `is_error` and no
  model usage, as implementer run 49526078472 did (#1490), so the outcome
  check reported RUN FAILED and the push leg ran no model. ADR-0041's
  amendment of 2026-12-15 traces that failure to the action's billing
  entrypoint: API credit does not cover action runs, so both model steps
  now run on `CLAUDE_CODE_OAUTH_TOKEN`. No merge commit was pushed, so
  neither the start of CI and `pr-review` on it nor Q3 is settled; the Q3
  throwaway #1492 got no run. A further live run on the subscription is
  still needed to settle both.
  *2026-12-15, run
  [49617760090](https://github.com/fabiandistler/agents/actions/runs/49617760090)*
  (throwaway #1506, closed since): the fix job (152804452258) ended `ready`;
  its plain step ran `scripts/check_all.sh` green in about 6 minutes. The push
  job (152809486882) pushed nothing: its Haiku step ran `push-bundle` with 3
  turns in 6 s, `is_error: false` and no denials, which fits an exit 1, one
  more run and the end; its report step logged `push-bundle recorded no
  outcome` and failed the job through `agent_run_report.py`'s `RUN FAILED`.
  The hand-off job (152809908084) failed on the same missing outcome. The
  action also logged `Failed to configure git authentication` (`fatal: not
  in a git directory`, `git-config.ts`, `configureGitAuth`), as that job
  checks nothing out, and carried on. The cause is unknown: `push-bundle`
  wrote its error to stderr, which only the model reads, and the action
  hides tool output. Q3 and the start of CI on a pushed merge commit stay
  open. Since then a subcommand of `conflict_merge_push.py` that exits 1,
  or 2 where its work directory exists, writes `diagnostic.txt` there: the
  error, the last 400 characters of git's stderr (a config value the call
  set, the token's header, hidden), the names of the `GIT_*` and proxy
  variables set, never their values, and whether `GH_TOKEN` is set, never
  its value. Without a valid outcome, `conflict_merge_gate.py outcome`
  prints the file's first 2,000 bytes, at most 20 lines, each behind the
  file name, in the job log and the run summary; the file stays out of the
  artifact.
  *2026-12-15, run
  [49637907057](https://github.com/fabiandistler/agents/actions/runs/49637907057)*
  (throwaway #1506 again, closed since): the fix job (152876662401) ended
  `ready`. The push job (152880552131) pushed nothing; its report step
  printed the diagnostic: `git fetch exited 128`, `fatal: cannot use bare
  repository '/tmp/conflict-merge-3yolf0q3' (safe.bareRepository is 'explicit')`.
  The model's Bash tool in `claude-code-action` gets that hardening from a
  git config file, not from `GIT_CONFIG_*`; a plain step lacks it. There
  git refuses the bare repository that `empty_repository()` made and its
  calls found by discovery. The setting also explains the 18 failed tests
  of run 49603865875 (same action pin, v1.0.295): with it, exactly those 18
  tests of `test_conflict_merge_push_bundle.py`, each running `push-bundle`
  up to the fetch, fail on that run's code (`ec9233f`), with `git fetch
  exited 128`, which pytest's short summary, cut to the terminal width, can
  show as the `exited 1` quoted above. Since then `empty_repository()`
  makes a repository that is not bare, as its calls never touch a work
  tree; the hardening stays, and a test runs `push-bundle` with it in a
  global git config. Q3 and the start of CI on a pushed merge commit stay
  open.
  *2026-12-16, run
  [49733748633](https://github.com/fabiandistler/agents/actions/runs/49733748633)*
  (#1506): the fix leg ended `ready`; the push leg pushed merge commit
  `97135e3` and posted the resolution comment; CI and `pr-review` ran on
  it, all checks green. The push path works end to end.
- **Cap.** At most 3 fixes per main commit, lowest pull request number
  first, one at a time.
- **Rework.** The gate skips an `agent/` pull request while a bot-written
  Rework round marker for its live head is younger than 75 minutes, or a
  Rework queue marker for it waits. If both still meet, git refuses the
  second push; neither force-pushes.
- **Auto-merge.** The task never arms or disarms it. `pr-review`'s `hold`
  disables the bot's auto-merge after the push until the merge commit's
  review passes. An auto-merge a person armed stays armed.
- **Repositories (Q4).** agents first; dotfiles and repo-maintenance after
  one live resolution has merged; home only once it calls the factory PR
  review.

## Considered options

- **Extend Rework.** Rejected: another trigger and another job, and
  `factory-rework.yml` is 42 bytes under the 20,000-byte file-size hook.
- **GitHub's update-branch endpoint.** Rejected: it answers 422 on a
  conflict, and a `GITHUB_TOKEN` push starts no checks.
- **Rebase and force-push.** Rejected: it rewrites review history and breaks
  every local copy of the branch.
- **Opt in by label.** Rejected for the reason 0026 gives: a branch prefix is
  fixed when the work starts, a label is not.
- **A schedule as the main trigger, or a model-free schedule sweep (Q2 b).**
  Rejected: GitHub delays scheduled runs, and a `cron:` line the agent wrote
  never fired (#864). *Amended 2026-12-14:* Q2 was revised to (b) for
  agents only, daily beside the push trigger, which stays the main one.
- **`git merge-tree` in the gate.** Rejected for now: exact, but every gate
  run would fetch every candidate head. Revisit if stale answers show up.
- **A `merge-conflict` label.** Rejected: it needs onboarding, and GitHub
  already shows the conflict on the pull request.
- **Try again at every main commit after a hand-off (Q1 b), or N tries per
  head (Q1 c).** Rejected: a stuck pull request would cost one model run per
  push to main.
- **A workflow-change pre-check now (Q3 b), or an own App with the workflows
  permission (Q3 c).** Rejected: the pre-check is filed only if a live run is
  refused; an own App widens every App-token run.
- **Give home the caller now (Q4 a).** Rejected: a resolution there would get
  no review.

## Consequences

- **Departure from 0026.** 0026 keeps Rework out of `claude/` branches
  because they may belong to live interactive sessions. This task pushes
  there, but only a merge commit and only after 60 minutes without a new
  commit, so a session whose push is refused needs a plain `git pull`, never
  a force-push. A head commit made long before its push passes the rule
  early; the committer date is the documented choice.
- **Cost.** Each pushed fix spends one model run plus a full review of the
  new head and CI; on an `agent/` branch a non-pass review may add Rework
  rounds. A hand-off spends the model run only; `clean`, `moved`, `closed`
  and a classify-time `unsure` spend none. The gate is one short model-free
  job per push to main. The cap bounds one main commit at 3 fixes and 3
  reviews.
- A Rework round started for a head this task then moves spends that round
  without a push; the review of the merge commit may start the next round,
  which counts toward Rework's cap of two.
- The Fix task watches `conflict-merge` and files a failed or timed-out run.
- Pull requests only behind main, stacked pull requests and a conflict that a
  push to the pull request itself creates stay out of scope.
