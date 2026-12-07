# ADR-0033: A new review round classifies the new head from scratch

## Status

Accepted (2026-12-07) by the maintainer in spec #1250, after a grilling
session on 2026-12-07. Implemented in #1254.

## Context

The review-decisions skill lets the reviewer stop at a checkpoint pause after
a decision category with a `change` answer, post the drafts so far, and let
the author act on them. The remaining cards are deferred, not moot. When the
reviewer resumes, the pull request may have a new head: the author's commits
can change, remove or add decisions in every category, the finished ones
included. The skill needs a rule for what the reviewer sees then.

## Decision

- `protocol.py resume FILE --head <live head>` compares the live head with
  the paused protocol's `Head:`. On the same head it reopens the deferred
  cards and the round continues. On a different head it reports a new round
  and changes nothing.
- A new review round runs the full flow on the new head: gather inputs,
  split, classify and queue, as for a first review. Every decision on the new
  head gets a card, whether or not the reviewer settled it in the previous
  round. No answer is carried over.
- `protocol.py init --previous <old protocol>` links the previous round's
  protocol in the new header and closes the previous one, marking its
  deferred cards superseded, so no protocol stays paused. It refuses a
  previous protocol that is not paused.
- The new round's overview carries one bullet naming the previous round, the
  category it paused after, and that its answers are not carried over.

## Options rejected

- **Continue with the old cards on the new head.** The cards describe the
  code of the old head. After the author's changes their locations, chosen
  options and costs may be stale, and decisions the author added would get no
  card.
- **Mark matching earlier `ok` answers as accepted.** Matching a new decision
  to an old one by location and criterion is unreliable: lines move with every
  commit, and the classifier rewords criteria on each run. A false "already
  accepted" hides a decision the reviewer never saw in its new form, which
  costs more than reading a card twice.

## Consequences

- The reviewer may see a decision again that they answered `ok` in the
  previous round; the overview bullet says why.
- A new round costs a full classifier run on the new head.
- The previous protocol stays readable and closed; its deferred cards name
  the protocol that superseded them. A previous round's posted comment is
  not changed.
- Resuming a paused protocol needs the live head; `resume` refuses a paused
  protocol without `--head`. Protocols that are open or closed resume as
  before.
