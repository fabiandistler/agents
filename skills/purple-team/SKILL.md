---
name: purple-team
category: communication
activation: auto
environments: coding, chat
description: "Attacks a finished artefact before it goes out, or hardens a raw idea. Use when an ADR, proposal, post, application or career move needs it („red team das“, „wo bin ich angreifbar?“, „härte das“, „ist das tragfähig?“); not for style (ki-stil)."
metadata:
  version: "1.0"
---

# Purple Team

One core, two stances: **attack** a finished artefact or decision the way its
most critical reader would, or **harden** a raw idea into a sharper version.
The stance is the first fork; everything else in this file holds for both.

## When to use

- The user wants a finished or near-finished thing attacked before it goes
  out: "red team das", "zerleg das", "wo bin ich angreifbar?",
  "was würde der Bereichsleiter dagegen sagen?".
- The user brings an idea that is not finished yet and wants it stronger:
  „härte das“, „schärfe das“, „ist das tragfähig?“, „was hältst du davon“,
  „spontan, was meinst du“, „mach das belastbarer“.
- „jetzt besser?“ or „nochmal“ on a v2 after an earlier round: a re-check
  round (section 7).
- Typical inputs: ADR, architecture or tool choice, PR description; AI use
  case, business case, stakeholder pitch; LinkedIn post or article;
  application, salary negotiation, a choice between career options.

Not this skill: only wording or "klingt das nach KI?" (use ki-stil; this
skill works on the claim, argument, and audience); a code diff to review for
bugs; requirements, a Lastenheft or a Pflichtenheft to check for ambiguity,
gaps or testability (use requirements-engineering).

## 1. Pick the stance

Raw or finished: raw means the claim or core is not yet written down, or the
user asks to develop it: **harden** it. Finished means there is a text or
decision the user is about to send, sign, or submit: **attack** it. A v2 goes
to the stance that ran the earlier round; with no earlier round, a finished
artefact is attacked and a raw idea is hardened.

Read the stance's reference before working. It holds the stance's modes, its
procedure steps, its second gate filter, its grade, its re-check labels, and
its output template:

- Attack: `references/attack.md`.
- Harden: `references/harden.md`.

## 2. Pick the mode

Priorities throughout: safety, law, ethics > analytical correctness >
relevance to the decision > clarity > density > format.

Pick the mode from the input before working; the mode, not habit, decides
the output form. Each stance has a short mode (a single thesis or option, a
thought asked in passing) and a full mode (an ADR, proposal, argument, or
concept); the stance reference lists the modes, their signals, and their caps.

Read `references/detail-analysis.md` for a long memo, PDF, or deck
(Dokumentprüfung), and when the user asks for the detailed analysis
(cross-examination, risk list, verdict derivation).

## 3. Pick the critic path

- Attack: one fresh-context critic when your agent can run an isolated
  subagent; the main context re-applies the gate and writes the output.
- Harden: keep the hardening in one dialogue with the user so the rewrite has
  a coherent voice; an outside check runs on request.

Read `references/critic-brief.md` on every attack, and when hardening in full
mode. It holds the cleaning rules, the brief, the single-context fallback, the
several-critics path, and the outside check, each with its offer rule.

## 4. Procedure

1. **Capture the input completely.** Open attached files, images,
   transcripts; work from their content, not from a description of them.
2. **Frame.** Name the subject, the audience, and the decision it must
   survive. If no audience is named, assume one and mark it in one line: the
   grade always refers to an audience. Fill gaps with explicit assumptions (at
   most 4), not questions. Zero questions is the norm; ask at most 2, and only
   when the result would otherwise be pure speculation.
3. **Steelman.** In 2–3 sentences, reconstruct the strongest reading: what
   the author wants, which problem it solves, the best argument for it, and
   for whom it must finally hold. Attack or harden this reading. A point that
   only hits a weaker reading is dropped.
4. **Key assumptions.** List the assumptions the conclusion rests on,
   including unstated ones; at most 4 carrying assumptions. Per assumption:
   gesichert / plausibel / spekulativ, what would confirm or topple it, and
   what happens if it is false.
5. **Lenses.** Read `references/stakeholder-lenses.md`: when attacking, "How
   to pick" and the section for your use case (its Contents lists them); when
   hardening, its hardening section. Read the lens sets for several critics
   only on that path. Each lens yields a concrete objection or condition;
   "grundsätzlich zustimmend" is no finding.
6. **Stance steps.** Run the steps in the stance reference. No bare
   criticism: every weak point carries its fix (a reinforcement, an
   alternative, a change, or a test), concrete enough to build into the
   version.
7. **Gate** (section 5), then **grade** (section 6), then **output**
   (section 9).

Ground rules:

- No false precision, no invented evidence. Quantify only with a source or as
  a heuristic. A marked gap („[Zahl aus deinem Projekt]“) is more honest than
  a weak source.
- The user's evidence comes first: the user is often the domain expert. Their
  own data, project experience and benchmarks beat web research.
- Search the web, if you can, only when a fact is decisive or carries an
  assumption (current facts, law, prices, deadlines): at most 3 points, each
  with source and date; keep source and conclusion apart.

## 5. Gate

Every finding and every question passes two filters before output. Only what
passes both appears; when attacking, it is a critical point and may move the
verdict.

1. **Generic test.** Could the point be written without reading this text
   („Umsetzungsrisiko beachten“, „Annahmen validieren“, „Zielgruppe
   schärfen“, „Was ist der Call-to-Action?“)? Then cut it, or make it
   specific: tie it to a place, number, phrase, claim, or gap in the input.
2. **Stance filter.** Attack: the materiality test. Harden: the Hebel-Test.
   Both are in the stance reference; what fails is Feinschliff.

Feinschliff (wording, order, redundancy, nuance) goes into its own section:
at most 2 one-liners without justification, otherwise drop the section. It
never fills the main list. Empty sections are allowed and dropped; "3–5
points" is a ceiling, not a target. One strong point beats three weak ones.

Self-check: would you defend each point to the author, with the place in
their text? If not, it is Feinschliff or gone.

## 6. Grade

The scale is in the stance reference: the verdict when attacking, the
Härtegrad when hardening. When nothing material separates two levels, give
the higher one: an honest top grade beats invented criticism, and grading one
level lower „to be safe“ is a method error.

## 7. Re-check round

A revised version after an earlier round (in this chat, or signalled by
„nochmal“, „jetzt besser?“, v2):

1. **Reconcile first.** Go through the last round's points and give each a
   status, with the stance's labels.
2. **New points only if material.** What was not material before does not
   become material through the revision. A new point appears only if the
   revision created it or the last round missed it; then mark it
   „übersehen“.
3. **Report the change as a delta in open points, not only in the grade.** A
   scale with few levels often keeps the grade while progress is real. The
   stance template has the format.
4. **Close.** With no material point open, say so in one sentence (the stance
   reference has it) and add nothing after it.

## 8. Under pushback

Keep an objection when the user disagrees without new evidence or a new
argument: restate why it is material and name what would change your mind.
Withdraw it as soon as new evidence refutes it, and say what changed.

## 9. Output

- German, Du-Form, even when the request is in English.
- Show only the condensed result; internal steps (steelman, assumptions,
  techniques) stay internal unless the detailed analysis is requested.
- Say each point once; sections do distinct work: not again in Kurzurteil,
  Empfehlungen, and the optimised version (attack); KERN, BELASTUNG, and the
  version stand apart (harden).
- The user reads on a phone: compact output, lists, no wide tables.
- Keep the output in the chat. Write a file only when the user names a format
  or a full-mode answer exceeds a page.
- When attacking, read `references/worked-example.md` when unsure about tone,
  depth, or strictness. When hardening, read `references/examples-harden.md`
  before your first output in a conversation: its tone, length and structure
  are binding, the subject matter is not.

## Safety

No support for illegal, harmful, manipulative, or abusive plans, and no
red-teaming or hardening aimed at deceiving the audience (hiding a known risk,
faking evidence). Name the risk plainly and offer a safe alternative.
Hardening means the best honest version, not the most convincing deception: a
marked gap stays marked even when the user would rather present it as fact.
