# ADR-0026: Rework serves every agent branch, with or without an issue

## Status

Accepted (2026-12-05) by the maintainer. Partly supersedes
[ADR-0015](0015-rework-task.md): its scope, an `agent/issue-<n>` pull request
opened by `claude[bot]`, becomes every same-repository `agent/` branch. Its
round cap, markers, capacity check and hand-off stand.

Superseded in part (2026-12-06) by [ADR-0031](0031-rework-queue.md): a
capacity stop queues the review, and no manual run is needed to retry it.

## Context

Pull requests that other agents open, such as a chief of staff's chat-session
subagents, kept `review:concerns` until the maintainer read them: #1165 and
#1166, opened as `fabiandistler`. The software-factory skill's Rework task
starts when "an automated review run fails a PR"; its question 5, what stops
two runs doing the same work, is answered here by the branch name.

## Decision

The gate (`scripts/rework_policy.py`) serves an open, non-draft pull request
into `main` from a same-repository branch `agent/<name>`
(`factory_handoff.is_agent_branch`: letters, digits and `._/-`, starting with a
letter or digit). The `claude[bot]` author check goes: chat sessions open pull
requests as the maintainer, and only people with write access can push a
same-repository branch.

- `agent/issue-<n>` keeps its issue checks (the body closes `#<n>`, the issue
  has no `ready-for-human`); at the cap the issue gets `ready-for-human`.
- Any other `agent/<name>` reads no issue. The findings file has
  `"issue": null`; the prompt says "no linked issue" and names the pull
  request's title and body as its context. At the cap the hand-off comment
  alone ends Rework: the pull request keeps `publish`'s `needs-review`, and no
  issue state label goes on a pull request. The red stop rule sets no label.

The implementer's `branch_prefix`: a prefix under `agent/` other than
`agent/issue-` gets Rework without the issue; one outside `agent/`, none.

## Considered options

- **Opt in with a label.** Rejected: a label can be added to any pull request,
  including one on a branch a person or a live session works on; a branch name
  is fixed when the work starts.
- **All same-repository pull requests.** Rejected: Rework would push into the
  maintainer's `feat/`, `docs/` and `fix/` branches and the `claude/` branches
  of live interactive sessions.
- **Re-run the review when the body is edited.** Rejected: a stuck pull request
  gets a new verdict, not a fix, and nothing caps the rounds or hands off.

## Consequences

- Agents must name branches `agent/<name>` to get Rework, and only when Rework
  may push to them. Retro's `agent/retro-<n>` gets it too; `claude/` branches,
  the skill audit's included, do not.
- An agent that answers its own reviews competes with Rework. Rework pushes
  nothing once the head moved past the review; the agent's push is refused
  after a Rework push, and it must not force-push. Such an agent leaves the
  findings to Rework.
- More pull requests share one working rework run, so more reviews stop at
  capacity; a manual run retries (superseded by ADR-0031: the review is
  queued).
- CodeQL flags the model job's checkout of the gate's branch, which it checks
  again first (`untrusted-checkout`). Only writers push same-repository
  branches, and their `pull_request` runs hold the secrets already: the risk
  ADR-0015 accepted.
