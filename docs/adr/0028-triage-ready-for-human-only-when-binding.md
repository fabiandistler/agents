# ADR-0028: Triage recommends `ready-for-human` only when a person is bound to act

## Status

Accepted (2026-12-05) by the maintainer. Partly supersedes
[ADR-0021](0021-triage-sets-ready-for-human.md): its consequence that the
prompt's "prefer `ready-for-human` over `ready-for-agent` when in doubt"
routes doubtful issues to the maintainer's queue no longer holds. The bot
still sets `needs-info` and `ready-for-human` itself and only recommends
`ready-for-agent` ([ADR-0013](0013-automated-issue-triage.md) and ADR-0021
stand).

Its rejected option "the bot sets `ready-for-agent` itself" is superseded
2026-12-14 by [ADR-0039](0039-triage-sets-ready-for-agent-under-a-daily-cap.md):
under a caller's daily cap it does.

## Context

A sweep of 118 triaged issues in agents, repo-maintenance and dotfiles
(2026-11-10 to 2026-12-05) found 87 (74%) set to `ready-for-human`; about 27
of those needed a person. 35 were reversible design choices (agents #997,
#1161, #1029, #802, #852, #924; repo-maintenance #232); 4 were decisions that
are expensive to reverse (agents #1000, #765, #753; repo-maintenance #236).
About 25 cited access
or testing that only the triage bot lacks: it has Read, Grep and Glob, no
Bash and no network, while the implementer has Bash, WebFetch and WebSearch
(`--allowedTools` in `factory-implementer.yml`). The maintainer set
`ready-for-agent` against a `ready-for-human` recommendation 24 times; 19 of
those ended in a merged implementer pull request.

The bot also missed the real blockers: deliverables under the paths the
implementer cannot write (agents #1058, dotfiles #80), which
[the write limits page](../wiki/problems/implementer-write-limits.md) says
triage must check. The prompt never named them.

The software-factory skill's Explore task asks "Where does a human
re-enter?". For a reversible choice the answer is the review of every pull
request, not a hand-off before the build.

## Decision

`scripts/issue_triage_prompt.md` describes the implementer: its tools, its
checks, and what it may not do, with the paths it cannot write taken from the
write limits page. The state rules become:

- **`ready-for-human`** only when a person must do or permit the work, and
  `**Why a human:**` names which: (A) access the implementer lacks
  (credentials, an account or settings page, secrets, an unreachable host);
  (B) manual testing neither CI nor the implementer can do; (C) the fix
  belongs in another repository, which keeps the factory-source rule for
  consumers; (D) a step the implementer may not take (a path it cannot write,
  a release, publishing, deleting, merging, anything irreversible or
  outward).
- **`needs-info`** for an open decision that is expensive to reverse (a new
  or changed ADR, a public interface, a security or trust boundary, a data
  migration), asked as one specific question, marked `Decision:`. The
  reporter has write access and can answer it.
- **`ready-for-agent`** for a reversible design choice or judgement call. The
  brief's `**Decision:**` line names the choice, a default and the
  alternative; the implementer states its choice in the pull request, where
  the maintainer can overrule it.
- In doubt between `ready-for-human` and `ready-for-agent`: `ready-for-agent`.
  "Prefer `needs-info` over a guess" stays for missing information.

The answer format and the JSON contract do not change, and neither does
`scripts/issue_triage_policy.py`. `scripts/test_issue_triage_answer.py`
keeps the prompt's paths in sync with the write limits page and its tool
names with the implementer's `--allowedTools`.

## Considered options

- **Keep the prompt as it is.** Rejected: three in four issues landed in the
  maintainer's work queue, most of which an agent could build.
- **The bot sets `ready-for-agent` itself.** Rejected for now: it would start
  implementer runs without the maintainer. A possible later step, once the
  new recommendations have been measured.
- **`ready-for-human` for expensive decisions.** Rejected: such an issue
  needs an answer, not an implementer or a person to build it; `needs-info`
  asks the question and returns the issue to triage when it is answered.

## Consequences

- More issues keep `needs-triage` with a `ready-for-agent` recommendation,
  and the maintainer sets the label; fewer land in `ready-for-human`.
- A wrong `ready-for-agent` recommendation costs at most an implementer run
  and a pull request the maintainer rejects in review, and only after the
  maintainer set the label.
- Consumers get the new prompt at their next pin bump of the factory.
- Measure again in about two weeks (around 2026-12-19): the share of
  `ready-for-human` and how often the maintainer overrides a recommendation.
