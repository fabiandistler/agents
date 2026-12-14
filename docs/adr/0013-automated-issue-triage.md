# ADR-0013: New issues are triaged by a model that may set only `needs-info`

## Status

Accepted (2026-11-10) by the maintainer, after the review of #743: the bot
sets `needs-info` itself, the three Actions jobs run it, and the brakes below
stand.

Partly superseded 2026-11-26 by
[ADR-0021](0021-triage-sets-ready-for-human.md): the bot also sets
`ready-for-human`. The rest of this decision stands. Builds on
[ADR-0012](0012-pr-review-on-claude-subscription.md) (the model runs through
`claude -p` on the Claude subscription).

Amended 2026-12-14 (#1429) by the maintainer: a triage that could not answer
posts one notice on the issue instead of writing nothing; see
[the amendment](#amendment-of-2026-12-14-unavailable-triage-notice-1429).

Its rejected option "the bot also sets `ready-for-agent`" is superseded
2026-12-14 by [ADR-0039](0039-triage-sets-ready-for-agent.md): under a caller's daily cap it does.

## Context

Issues reach `ready-for-agent`, and from there the implementer, only after the
maintainer has triaged them by hand with `/triage`. `triage-label.yml` marks
every new issue `needs-triage` and stops there, so untriaged issues wait for
the maintainer (#735 on 2026-11-10). The PR side already has an automated
review (`pr-review.yml`); the issue side has no automated step.

Adding `ready-for-agent` starts the implementer. A model that sets that label
would chain issue → implementation → PR with no human in between before the
PR review.

## Decision

`.github/workflows/issue-triage.yml` triages an issue in three jobs, split the
same way as the PR review:

- **assess** (issues read, no model): fetch the issue and its comments and
  decide with `scripts/issue_triage_policy.py` whether the trigger may start a
  model run.
- **triage** (model token, no GitHub token): `scripts/issue_triage.py triage`
  runs `claude -p --restricted --tools Read,Grep,Glob` in a checkout of the
  default branch. The model checks whether the request is already implemented,
  previously rejected in `.out-of-scope/`, and traceable in the code, and
  answers with a category, one recommended state, evidence, and either
  questions or a draft agent brief.
- **publish** (issues write, no model): post one comment and move the label.

The bot applies **`needs-info` only**. `ready-for-agent`, `ready-for-human`
and `wontfix` stay recommendations in the comment; the maintainer sets them,
and only the maintainer closes an issue. Since
[ADR-0021](0021-triage-sets-ready-for-human.md) the bot also sets
`ready-for-human`.

Brakes:

- Only issues by `OWNER`, `MEMBER` or `COLLABORATOR` reach the model. The
  repository is public; an outsider spends neither the quota nor the prompt.
- The automatic triggers (a new issue, the reporter answering `needs-info`)
  stop after two bot triages per issue. The maintainer adding `needs-triage`
  or starting a manual run is not capped.
- When the reporter answers a `needs-info` issue, it moves back to
  `needs-triage` without a model, whether or not a triage follows. This holds
  for every reporter, outsiders included, and for a `needs-info` the
  maintainer set: it is the triage state machine's own transition, and it only
  returns the issue to the maintainer's queue.
- Publish re-reads the labels and writes nothing if the maintainer changed the
  state while the model ran.

## Considered options

- **The bot also sets `ready-for-agent`.** Rejected for now: it starts the
  implementer, and the only brake left would be the PR review and the merge.
  Reopen once the recommendations have proved right for a few weeks.
- **Recommendations only, no label at all.** Rejected: `needs-info` stops
  nothing downstream, and a bot that asks the reporter at once saves a round
  trip.
- **`anthropics/claude-code-action`.** Rejected for the reason in ADR-0012:
  the model job would hold a GitHub write token. It could reproduce bugs with
  Bash; the read-only checkout cannot, so "confirmed" means traced in code.
- **A scheduled Claude Code routine** (like the skill audit). Rejected: the
  clock delays triage to the next run, and the session holds full rights.

## Consequences

- Each new issue by a collaborator costs one `claude -p` run of up to 40 turns
  on the subscription, shared with interactive use and the PR review.
- `claude --restricted` confines the file tools to the allowed directories
  and refuses process files such as `/proc/self/environ` (checked with 2.1.321 on
  2026-11-10); an answer that contains the token is refused before it can be
  published. The pinned CLI version is shared with the PR review and bumped
  with it.
- Issues filed with a state label already (maintenance runs, `to-tickets`)
  are not triaged again.
- The issue text is untrusted even from a collaborator. It reaches the model
  as one JSON document between marker lines, so it cannot pose as prompt
  structure; it can still sway the recommendation, which is why the bot's own
  power stops at `needs-info` and a comment.
- `--restricted` also refuses symlinks in the checkout that resolve outside it
  (files, directories and `/proc/<pid>/environ`; checked 2026-11-10). The
  check holds for the pinned version only: before the CLI pin is bumped, run
  it again with the new version (Read and Grep on a file, a `/proc` link and
  a directory link outside the working directory must all be refused).
- A consumer's triage also passes the pinned factory checkout as an explicit
  `--add-dir` under `--restricted`. The factory is a second source of
  read-only evidence, with its repository and commit in the system prompt.
- A synthetic check of 2.1.321 on 2026-11-26 used the pinned CLI with a local
  mock model endpoint. Read and Grep found a file in the added directory and
  refused files outside both directories, including a directory symlink
  from the factory to an outside directory. Read also refused the adjacent
  `triage/context.json` and a workspace symlink to `/proc/self/status`. The
  added directory's `CLAUDE.md` did not load. Recheck both directories when
  updating the CLI pin.
- The triage job always checks out the default branch, and a newer trigger
  waits for the run in flight instead of cancelling it.
- Publish posts the comment before it moves the label, so a failed label
  write leaves the reasoning visible and the run red. The comment still
  counts towards the two automatic triages.
- `triage-label.yml` re-reads the labels before it adds `needs-triage`. That
  narrows the race with a parallel `needs-info` to the gap between two API
  calls; if both labels ever land, the next run reports conflicting state
  labels and skips the issue.

## Amendment of 2026-12-14: unavailable triage notice (#1429)

**Context.** A triage that cannot answer (no credential, the turn limit
`error_max_turns`, a provider limit 429 or 529, any other CLI failure) has
status `unavailable`. Publish wrote nothing for it and the run ended green, so
the issue showed no trace (agents run 49125892311 on #1407, repo-maintenance
run 49132535162 on repo-maintenance#396).

**Decision.** Publish posts one comment marked
`<!-- issue-triage-unavailable -->`: `Triage unavailable:` with the
normalized reason and the run link. The labels stay as they are (a reply
still moves `needs-info` back to `needs-triage`). The run stays green and the
Fix task files nothing. The reason is the CLI's `subtype` (only `error_*`
values) and `api_error_status`, or the fixed phrases `no credential` and
`CLI failure`; never the CLI's free-text message, which may echo the issue.
Publish checks the reason against that grammar again, because it crosses a
job boundary. The marker is its own kind in `factory_handoff.py`, so the
notice never counts towards the two automatic triages; it is read the same
way, only from comments by the workflow bot. A later successful triage posts
its comment as before and leaves the notice alone.

**A second unavailable run edits the notice** instead of staying silent.
Rejected: staying silent. The notice would then link a stale run and reason,
while an edit notifies nobody and keeps the latest failing run one click
away, as the review's sticky comment does.
