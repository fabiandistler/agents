# Critic brief

How to hand the artefact to an isolated critic: the attack's default path,
its single-context fallback, the several-critics path, and the harden
stance's outside check. The critic sees only what its brief contains.

## Contents

- [Why a separate critic](#why-a-separate-critic)
- [Attack: default path and fallback](#attack-default-path-and-fallback)
- [Clean the artefact first](#clean-the-artefact-first)
- [Brief template](#brief-template)
- [Several critics](#several-critics)
- [What the main context does with the result](#what-the-main-context-does-with-the-result)
- [Harden: outside check](#harden-outside-check)

## Why a separate critic

Models may give more favorable feedback when the user says they wrote or like
the text ([Sharma et al., ICLR 2024](https://arxiv.org/abs/2310.13548)). A
fresh critic also gives wording you helped draft an independent reading, and
it is not anchored on the reasoning that produced the text or the version.

## Attack: default path and fallback

- **Default: one fresh-context critic.** If your agent can run an isolated
  subagent, brief it per the template below with only the cleaned artefact,
  the audience and decision, and the criteria (materiality gate, lenses,
  verdict anchors). Never the conversation, the author's reasoning, or
  ownership and affect cues ("meine Idee", "gefällt mir"); strip those
  first. The main context re-applies the gate and writes the output.
- **Single-context fallback**: your agent cannot run an isolated subagent.
  Run the same procedure in order, in this context: first write down the
  cleaned artefact, audience, and decision; treat your own earlier
  contributions as a stranger's text; critique only what is written there.

## Clean the artefact first

Remove from what you pass on:

- Ownership cues: "mein Entwurf", "ich habe geschrieben", "unsere Idee",
  author names in the request.
- Affect and reassurance requests: "gefällt mir", "bin stolz drauf", "ist doch
  gut, oder?", "sei nicht zu streng".
- The conversation: earlier drafts, your own suggestions, the author's
  explanations of what they meant.
- Reasoning outside the artefact. Reasoning inside it stays: an ADR's
  context section, a proposal's business case, a post's argument are part of
  what is judged.

Keep: the artefact verbatim, the audience, the decision it must survive, and
hard facts the user stated that the audience will also know (budget limit,
deadline, role). State such facts neutrally.

## Brief template

Fill the angle brackets; pass nothing else.

```text
You are an adversarial critic. Judge the artefact below as its most critical
reader would. You do not know who wrote it.

Audience: <who reads or decides>
Decision it must survive: <what the audience decides on it>
Known constraints: <neutral facts, or "none">
Lenses: <3–5 lenses with their key questions, or one lens set>

Procedure:
1. Steelman: 2–3 sentences on the strongest reading. Attack only that.
2. Key assumptions: list them (incl. unstated), at most 4 carrying ones;
   gesichert / plausibel / spekulativ.
3. Quality of information: judge the numbers and sources the argument rests on.
4. Per lens: a concrete objection or condition.
5. Pre-mortem, consider-the-opposite with concrete reasons, outside-in forces,
   the three hardest audience questions.
6. Materiality gate: drop any point that could be written without reading
   this text, unless you make it specific. Mark as Feinschliff any point the
   audience would not decide differently on. Report gaps that affect the
   decision; a sound artefact may yield zero critical points.

Write each finding in German:
- Stelle: <quote, section, or number>
- Befund: …
- Beleg: …
- Wirkung auf die Entscheidung: …
- Was ihn widerlegen würde: …
- Linse: …
- Einstufung: kritisch / Feinschliff · gesichert / plausibel / spekulativ

End with:
- Verdikt-Vorschlag: one of Entscheidungsreif / Belastbar mit Restaufgabe /
  Angreifbar / Bedingt tragfähig / Nicht tragfähig, with one sentence why.
  Write "Grenzfall zwischen X und Y" if two adjacent levels both fit.

Verdict anchors: <paste the five verdict anchors of the attack stance>

Artefact:
<artefact verbatim>
```

## Several critics

- Only when the user asks for it ("mehrere Kritiker", "volle Breitseite").
  When the artefact is high-stakes and expensive to reverse (a leadership
  proposal with a budget decision, a job application, an ADR that locks in a
  platform), run the default path and offer the several-critics pass in one
  closing line that names its cost (about one extra full pass per critic
  plus the merge); start it only after the user agrees.
- Run 2–4 independent critics. Same brief for every critic; only the lenses
  line differs. Give each critic one of the lens sets A–D
  (`stakeholder-lenses.md`, last section), so critics differ by perspective,
  not only by label.
- Start them independently and keep their findings private until the main
  context combines them. They never see each other's findings and never
  debate: skip a debate round to preserve distinct judgments.
  In a study of seven NLP benchmarks, voting without debate captured most gains
  ([Choi et al., NeurIPS 2025](https://arxiv.org/abs/2508.17536)).
- Merge into a deduplicated union: same place and same mechanism = one
  finding. Note how many critics raised it; convergence is a signal, not
  proof, and a point only one critic found can still be the decisive one.
- Without isolated subagents, walk the lens sets one by one in the main
  context, writing each pass's findings before starting the next, and say in
  the output that the passes were not independent.

## What the main context does with the result

1. Re-apply the materiality gate. Critics told to find gaps usually find
   some; drop what fails either filter.
2. Several critics: merge first, as above.
3. Decide the verdict yourself from the surviving points; the critic's
   proposal is input, not the answer.
4. Write the output in the stance's template.

## Harden: outside check

Vollhärtung only: run an outside check when the user asks for one. When the idea is about to go out (pitch, post, ADR submission) and the user has not asked, offer it in one closing line („Außencheck auf Wunsch: ein frischer Blick sucht den stärksten Einwand deines Adressaten.“) and start it only after the user agrees. The check:

1. If your agent can run an isolated subagent, give it ONLY the hardened version plus the stated audience – not the raw idea, not the load points, not the conversation. Ask for the single strongest objection that audience would raise, tied to a phrase in the version.
2. Single-context fallback: after writing the version, run the same check as a separate step – reread only the version, take the audience's seat, name the single strongest objection.
3. Put the objection through the gate. If it passes, fold it into the version and list it under BELASTUNG marked „Außencheck“. If it fails, drop it.
4. Cap: one revision pass. Whatever is still open goes into HEBEL-FRAGEN; hand back instead of looping.
