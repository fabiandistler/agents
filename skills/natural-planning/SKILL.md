---
name: natural-planning
category: workflow
environments: chat
description: Plans one multi-step project with GTD's Natural Planning Model (purpose, outcome, brainstorm, organize, next actions). Use when a project feels stuck, vague, or overwhelming; not for inbox triage or picking today's task.
metadata:
  version: "1.0"
---

# Natural Planning Model

Apply the five phases of David Allen's *Getting Things Done* (GTD) as a flexible reasoning tool.

## When to use

- A single project feels stuck, vague, or overwhelming and needs deliberate
  planning before action.
- A to-do is not yet a concrete physical next action and belongs to a larger
  project that needs clarifying first.
- A stalled project needs its purpose or outcome restated before organizing
  or picking actions.

Not for:
- Triaging an inbox or processing loose inputs into a task manager.
- Picking what to work on today from existing next actions.
- Finding out, writing down or reviewing a project's requirements (use
  requirements-engineering).

## The five phases

| # | Phase | Key question / output |
|---|-------|------------------------|
| 1 | **Purpose & principles** | "Why are we doing this at all?" — success criteria, decision rules. |
| 2 | **Envision the outcome** | "What does success look and feel like?" — a concrete completion picture. |
| 3 | **Brainstorm** | "What are all the possible moves?" — quantity first, no judging yet. |
| 4 | **Organize** | "What structure does this need?" — sections, sequences, priorities. |
| 5 | **Identify next actions** | "What is the very next physical thing to do?" — one per movable front. |

When a tier calls for brainstorming or organization, use the purpose to guide brainstorming and the envisioned outcome to guide organization.

## How much planning is actually needed

**Plan only as much as it takes to get the project off your mind.**

The shares are a rule of thumb.

| Tier | Choose when | What's actually needed |
|------|---|---|
| Light (~80%) | One owner, and the next step is obvious once the outcome is clear | Just a clear outcome (phase 2) plus a next action (phase 5). |
| Medium (~15%) | The outcome is clear, the steps to it are not | The above, plus some brainstorming — a sketch, informal notes. |
| Full (~5%) | No agreed definition of done, or several owners | All five phases, deliberately and in writing. |

## Workflow: walking a project through the model

Use the purpose and outcome the user supplies. Ask clarifying questions one at a time and wait for each answer.

1. **Assign the tier first.** For Light, go straight to step 6 if the outcome is already clear. Otherwise, follow steps 2 and 3, then go to step 6. Medium and Full continue in order.
2. **Clarify the purpose.** Ask "Why are we doing this at all?" if the user has yet to supply it.
3. **Clarify the outcome picture.** Ask for a concrete picture of completion if the outcome is still unclear.
4. **Brainstorm without editing.** Generate possible steps or angles without waiting for the user to suggest ideas. Defer judgment and structure.
5. **Organize the ideas** — group, sequence, prioritize into an outline, flowchart, or list.
6. **Decide the next action(s)** — one concrete physical next action per currently-movable front; fronts owned by someone else become Waiting For (who owes what). Stop when nothing is vague.

## The physical-next-action rule

Test each candidate next action:
- [ ] Does it describe visible physical behavior rather than a result or an intention? "Email Jane to propose three possible dates" passes. "Schedule a meeting" names an outcome.
- [ ] Could someone else do exactly this, right now, without asking a clarifying question first?
- [ ] If not — make gathering the missing information the next action; that is usually what unblocks a stalled decision.

## Diagnosing a stuck planning session

**Move up — the project needs clarity** (arguing details with no agreed outcome; every idea a variation of one thing; each solution creating new problems). Return to the workflow's clarification steps for the chosen tier before organizing or picking actions.

**Move down — the project is clear but motionless** (clear outcome, no physical next action; planning circling purpose instead of producing something doable). Follow the remaining steps for that tier and name the next physical action.

**Reactive planning is the failure pattern:** schedules and action lists create busywork when the project's direction is unclear. Move up to clarify it.

## Worked example

In: "our onboarding is bad" — vague, no owner, no definition of fixed.

- Tier: Full — no agreed definition of done and several teams involved, so all five phases in writing.
- Purpose: new hires ship a first change in week one without hand-holding.
- Outcome: a checklist a new hire follows alone, verified by one pilot hire.
- Brainstorm: buddy system, docs sprint, sample task repo, video walkthrough, FAQ from recent hires.
- Organize: pilot first (checklist + one volunteer), then harden what worked.
- Next actions: email Priya to volunteer as pilot; ask recent hire Tomas for his top three confusions (Waiting For: Tomas).

## Output

When applying this skill to a project, produce:
1. The envisioned outcome and the purpose if the workflow called for it, stated concretely.
2. The chosen tier and how much brainstorming and organization it warrants.
3. A brainstorm list if the tier calls for one.
4. An organized structure if the tier calls for one.
5. A list of concrete physical next actions — checked against the physical-next-action rule above, one per currently-movable front of the project.
6. A Waiting-For list for fronts whose next move belongs to someone else — who owes what — kept separate from your own next actions.

If the process stalls, apply the [stuck-session diagnostic](#diagnosing-a-stuck-planning-session).
