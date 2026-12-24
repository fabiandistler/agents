# A Stop Hook That Coaches Design Smells

This repository has no Claude Code Stop hook that explains how to fix a new
design smell. `scripts/habit_on_stop.py` did that with Habit Hooks' guides from
2026-11-17 on. It was removed on 2026-12-24, and this project keeps it out.

## Why this is out of scope

**The `new-smells` check sees the same smells earlier.** Since 2026-12-02 it
runs the same detector at commit time, before pushing and in CI. An agent has
to fix a smell before it can commit, so at the stop there was little left to
coach.

**The check alone leads to real fixes.** On 2026-12-15 its message
(`PLR0913`, seven parameters) was enough for `hand_off` to take the run as one
`HandoffRun` (`f27e0d26`).

**It cost upkeep.** Four problems needed a fix within five weeks: it blocked
every stop when a tool was missing (#998), repeated its guide at every stop
(#1094), coached signatures chosen on purpose (#1093), and crashed on Posit
Workbench (#1567).

## What would reopen it

Agents that silence the check with `noqa` or answer it with parameter bags,
seen in merged pull requests.

## Prior requests

- #874: "feat(claude): coach new design smells with Habit Hooks on Stop"
