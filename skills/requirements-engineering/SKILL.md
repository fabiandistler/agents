---
name: requirements-engineering
category: workflow
activation: auto
environments: coding
description: Guides requirements engineering from a context check that picks a story or Pflichtenheft track to reviewed requirements with acceptance criteria. Use when eliciting, writing, reviewing or changing requirements, user stories or a Lastenheft.
metadata:
  version: "0.1"
---

# Requirements engineering

Guides the user through finding out what stakeholders need, writing it down so
that nobody can misread it, checking it before anything is built, and handling
changes without losing track. Every run reads where the project stands, then
works in one of four modes (Elicit, Write, Review, Change), for as many rounds
of this spiral as the project needs. The skill ends at reviewed requirements
with acceptance criteria; it creates no tickets.

## When to use

- Requirements for a client project, a sprint or an internal tool:
  "Anforderungen aufnehmen", "Anforderungen formulieren", "help me write the
  requirements for this feature".
- A Lastenheft arrives from the client, or a Pflichtenheft is owed: "der Kunde
  hat ein Lastenheft geschickt", "ich muss ein Pflichtenheft schreiben".
- Acceptance criteria or user stories: "Akzeptanzkriterien für diese User
  Story", "write acceptance criteria for these stories".
- Preparing a stakeholder interview, or turning meeting notes into
  requirements.
- Checking requirements before they are built, or handling a change after the
  client agreed to them: "Änderungsantrag", "Nachtrag zum Pflichtenheft",
  "the product owner wants to change this story".
- Catching up the requirements after a hotfix or an emergency code change.

Do not use for:

- A README, runbook or API reference (use `documentation`).
- Planning a project's purpose, outcome and next actions (use
  `natural-planning`).
- Attacking a finished proposal, ADR or decision before it goes out (use
  `purple-team`).
- Taking a greenfield PoC to production through a spec and a TDD loop:
  suggest the user run the `poc-spec-loop` command.

## Vocabulary

[references/glossary.md](references/glossary.md) defines the RE terms this
skill uses; the bold terms below are defined there. Read it at the start of a
run.

## Rules in every mode

- **Problem first.** Open every step with one sentence on the problem it
  solves, then say what to do and which document results. Each step below
  starts with that sentence.
- **Explain terms.** Explain each RE term in plain words the first time it
  comes up in a session, using the glossary's definition.
- **Source.** No requirement without a **source**: the person, the meeting
  with its date, or the document it comes from.
- **Recording consent.** Meeting notes and transcripts may be sources. Before
  a project's first transcript or recording is used, in any mode, ask once
  whether every participant agreed to the recording, and record the answer in
  the README; without consent, work from the user's own notes.
- **Proposed until confirmed.** Everything the agent suggests (a requirement,
  a wording, a priority) is **proposed** until a named stakeholder **confirms**
  it. Record the stakeholder's name and the date; only a stakeholder confirms,
  never the agent on their behalf. When the user is the stakeholder who
  decides, such as the product owner, their agreement in the chat counts, with
  their name and that day's date. A confirmation covers the whole entry,
  priority included: any change to a confirmed entry sets it back to proposed.
- **Project language.** Write the documents in the project's language, field
  labels and headings included: a German client gets German documents. Settle
  it only once the subject is known, and recommend no language before then.
  Take it from the existing documents or the client's material, else ask once
  during the context check.
- **Legal points are orientation.** Statements about Werkvertrag, Abnahme or
  other law are orientation, not legal advice; say so, and suggest involving
  someone qualified when a decision depends on them.
- **Other skills if available.** The skill works on its own. It uses
  `grilling`, `to-questionnaire`, `domain-modeling` and `to-tickets` only if
  available, at the steps that name them.

## Project files

```text
<project>/
├── GLOSSARY.md            client domain terms
└── docs/requirements/
    ├── README.md          context check, track, baseline, stakeholders,
    │                      assumptions, open questions, next step
    ├── requirements.md    story track: every requirement
    ├── pflichtenheft.md   Pflichtenheft track: requirements in its chapters
    └── changes.md         Pflichtenheft track, after the baseline
```

Exactly one file holds the requirement entries, chosen by the track. Raw notes,
transcripts, interview guides and questionnaires never go into the repository:
print them in the chat, or write them to a path outside the repository that
the user names. A source points to them.

## 1. Resume or start

**Problem:** without a record of where the last session stopped, each session
starts from scratch and earlier decisions get lost.

1. Read `docs/requirements/README.md` if it exists. Tell the user the recorded
   track and next step in two lines, then continue from that next step unless
   the user asks for something else. When the user reports that the contract,
   the teams, the criticality or the size (a second ticket or a second
   deciding stakeholder) changed, run the context check again.
2. Without that README, run the **context check** (step 2), then create the
   README from [assets/requirements-readme.md](assets/requirements-readme.md)
   in the project's language, filled with the result.

Done when the README exists and records the track and a next step.

## 2. Context check and track

**Problem:** a contract document nobody reads wastes a sprint, while a missing
one leaves a fixed-price acceptance with nothing to check against; the
documentation depth has to fit the project.

First ask for the **subject** on its own: what the requirements are about, in
one sentence (a feature, an issue, a change), and where it lives (the
repository, directory, issue or document). A request that names only a
repository, a product or a catalogue has no subject yet; ask before anything
else. Recommend no document language until the subject is known; then take it
from that project's files, as the language rule above says.

Once the subject is known, ask in one round of numbered questions, each with
a recommended answer where the repository or the user's material suggests one:

1. Contract type: fixed price or Werkvertrag, agile fixed price, time and
   material or Dienstvertrag, or an internal sprint?
2. How many teams work on the system?
3. Criticality: is the system critical or regulated (safety, health, finance,
   a law that names it), or long-lived and shared by several companies?
4. Stability: are the requirements expected to hold, or to change often?
5. Size: does the subject fit in one ticket, with the user as the only
   stakeholder who decides?

Pick the **track**, first match wins:

1. Agile fixed price → **Pflichtenheft track** at epic level: the
   **Pflichtenheft** holds the epics; the stories that carry the detail stay
   in the team's backlog, outside the repository and the Pflichtenheft.
2. Fixed price or Werkvertrag → Pflichtenheft track. Under a Werkvertrag
   (§ 631 BGB) the contractor owes a result that the client accepts in the
   Abnahme (§ 640 BGB), so every owed result needs an acceptance criterion to
   check against.
3. Several teams, a critical or regulated system, or a long-lived system shared
   by several companies → Pflichtenheft track, whatever the contract.
4. Otherwise (time and material, Dienstvertrag, internal sprint) → **story
   track**: requirements as user stories, with the **quality requirements** in
   the same requirements file.

Stability does not pick the track; record it, because unstable requirements
mean more rounds of the Change mode.

**Short path.** A subject takes the short path when it is on the story track,
fits in one ticket, and has the user as its only stakeholder who decides.
The full shape (every field, assumption lists, a review of the whole set) costs
more than a change of a few dozen lines is worth, but the review still finds
real defects, so the short path drops fields, not the review. It keeps:

- the statement and its acceptance criterion (Given … When … Then …);
- the source;
- the status, with the confirmation by name and date;
- the Review mode's checker and the model review of each entry, which finds
  what the checker cannot, such as an assumption the evidence contradicts.

It makes optional: the kind, rationale and priority fields, the assumptions
list (an entry that rests on an assumption still lists it), the `GLOSSARY.md`
entries, the interview guide and questionnaire, and the set-level review with
its ISO/IEC 25010 completeness walk. A **quality requirement** keeps its
kind field, because the checker tests only an entry of kind quality for a
measured value. Write a line `Path: short` (German: `Weg: kurz`) below the
title of `requirements.md`, never in a Pflichtenheft, so the checker requires
only the kept fields; drop it, and add the missing fields, once the subject
outgrows one ticket or gains a second stakeholder.

Tell the user the track and its reason in one sentence, and whether the short
path applies, and let them overrule both. Record the subject, the document
language, the answers, the track, the path and the reason in the README.

## 3. Work in one mode

Take the mode from the README's next step or from the user's request. Each mode
names the document it results in; every mode ends with step 4.

### Elicit

**Problem:** asked "what do you want?", stakeholders rarely name what they
need, and requirements nobody asked about surface after the build.

Read [references/elicitation.md](references/elicitation.md) before the first
elicitation step of a session, and [references/writing.md](references/writing.md)
before the first entry it yields.

- When the subject is an existing issue, document or system, check each
  claim the elicitation relies on against the current state (code, merged
  pull requests, the document) before the first round, and cite the evidence
  for each; search with a second pattern before calling a claim unconfirmed.
  A claim that cannot be checked goes into the README's open questions, not
  into an entry.
- Prepare each stakeholder interview as a guide that starts from a concrete
  case, a story or a prototype, and asks after jargon and "obvious" domain
  knowledge. Say when observation would find what the interview misses.
- Turn a stakeholder's story into a scenario, and the scenario into entries.
- Interview the user in rounds of numbered questions, each with a recommended
  answer; use `grilling` if available.
- For a stakeholder who answers in writing, fill
  [assets/questionnaire.md](assets/questionnaire.md); if `to-questionnaire` is
  available, suggest the user run it instead, outside the repository.
- From meeting notes or a transcript, add proposed entries whose source is the
  meeting, its date and the timestamp; the consent rule above applies.
- A **Lastenheft** from the client is a source document: cite it, and turn its
  items into proposed entries as
  [references/pflichtenheft.md](references/pflichtenheft.md) describes.
- Record each unanswered point as an open question in the README.

Result: proposed entries in the requirements file, open questions in the
README.

### Write

**Problem:** a requirement that can be read two ways gets built the wrong way,
and nobody notices before the acceptance or the sprint review.

Read [references/writing.md](references/writing.md) before the first entry of
a session. On the story track, create `docs/requirements/requirements.md` from
[assets/requirements.md](assets/requirements.md) if it is missing, in the
variant of the project's language.

On the Pflichtenheft track, read
[references/pflichtenheft.md](references/pflichtenheft.md) as well, and create
`docs/requirements/pflichtenheft.md` from
[assets/pflichtenheft.md](assets/pflichtenheft.md) instead. It holds every
entry in its chapters, each with an acceptance criterion, because the Abnahme
is checked against them.

- One entry per requirement, in the template's shape: ID (`REQ-001`,
  `REQ-002`, …), kind, statement, acceptance, rationale, source, status,
  priority, and dependencies when there are any. On the short path (step 2),
  kind, rationale, priority and `GLOSSARY.md` entries are optional; a quality
  requirement keeps its kind.
- Statement: a **functional requirement** states one testable behaviour, as a
  user story on the story track and as an EARS sentence on the Pflichtenheft
  track. A quality requirement or a **constraint** is always an EARS sentence.
  An EARS sentence takes "muss"/"shall" when binding and "sollte"/"should"
  when desirable.
- A quality requirement's kind names its ISO/IEC 25010 characteristic, and its
  statement and acceptance a measured value with its unit.
- Acceptance: Given … When … Then …, in German "Gegeben sei … Wenn … Dann …".
- Status: proposed, unless a named stakeholder confirmed the entry; then the
  status carries the name and the date. Priority: MoSCoW, which the agent may
  only propose; the product owner keeps the backlog order.
- An **assumption** goes into the README's list as `A-001`, `A-002`, …, on
  the Pflichtenheft track into its chapter 5.1; an entry that rests on it
  lists it among its dependencies.
- Write each settled client domain term into the project's `GLOSSARY.md`; use
  `domain-modeling` if available, otherwise follow the format in the writing
  reference. The skill's own vocabulary stays out of that file.

Result: entries in the requirements file, terms in `GLOSSARY.md`.

### Review

**Problem:** a defect found in a requirement costs a conversation; found in
code, it costs a rebuild.

Three stages, in this order: the checker, the model review, the stakeholder
**validation**. Read [references/validation.md](references/validation.md)
before the model review; its completeness check of the set walks the
ISO/IEC 25010 list in
[references/writing.md](references/writing.md#quality-requirements).

- Run the checker first, from the skill directory, with the absolute path of
  the requirements file or the Pflichtenheft:
  `python3 scripts/check_requirements.py <project>/docs/requirements/requirements.md`.
  Exit 1 means findings, one per line with the requirement ID and the rule;
  any other non-zero exit names its cause on stderr. Fix the findings with the
  user and re-run until it exits 0 before the model review.
- Model review: check each entry against the ISO/IEC/IEEE 29148
  characteristics of a single requirement, then the file against those of a
  set. Report each finding with its requirement ID (or "set") and the
  characteristic, and propose a fix; apply it only when the user agrees.
  Never set a status to confirmed. On the short path, the per-entry check is
  the whole model review.
- Stakeholder validation: take the findings, the open questions and the
  proposed entries to the stakeholders; they decide validity, not the model.
  An entry becomes confirmed only when the user names the stakeholder who
  agreed and the date; without both, it stays proposed.
- On the Pflichtenheft track, the client's confirmation of the whole
  Pflichtenheft sets the **baseline**: record it as
  [references/change.md](references/change.md#the-baseline) describes.
- Hand over when the review is done: suggest the user run `to-tickets` on the
  confirmed entries if that skill is available; otherwise tell the user the
  confirmed requirements are ready to transfer to their tracker. Create no
  tickets yourself.

Result: a findings list for the user, confirmed or rejected entries in the
requirements file.

### Change

**Problem:** an unrecorded change lets the documents and the system drift
apart, and on a fixed-price contract a change nobody recorded cannot be
priced.

Read [references/change.md](references/change.md) before the first change of
a session.

- Find the affected entries first: follow `Hängt ab von` / `Depends on` from
  the changed IDs in both directions, and list every affected ID.
- Story track: edit the entries directly. An edited entry is proposed until
  the product owner confirms it with name and date. No changes file.
- Pflichtenheft track before the **baseline**: edit as in the Write mode.
- Pflichtenheft track after the baseline (the client's confirmation of the
  Pflichtenheft): record a **change request** `CR-001`, `CR-002`, … in
  `docs/requirements/changes.md`, created from
  [assets/changes.md](assets/changes.md) with the first one: cause, source,
  affected IDs, effort or cost, and the decision with name and date. Each
  changed entry names its change request in its source and stays proposed
  until the decision is recorded.
- After an emergency code change (a hotfix, an incident fix), remind the user
  to update the requirements in the same session, and do it with them.

Result: updated entries; after the baseline also the change request, the
basis for pricing a Nachtrag.

## 4. End every run in the README

**Problem:** the next session cannot ask this one what it learned.

Before the run ends, update the README:

- Open questions: add the new ones, each with the stakeholder who can answer
  it, and tick the answered ones.
- Stakeholders and **assumptions** learned in this run, each in its list.
- Next step: one action the next session can start without asking the user,
  naming the mode and the person or document it needs.

Done when the README's next step names a mode, an action and who or what it
needs.

## Source

- IREB, *CPRE Foundation Level Syllabus* 3.3.0: kinds of requirements,
  requirements sources, baselines, handling change.
  https://hub.ireb.org/media/pages/resources/cpre-foundation-level-syllabus/9c084b1cfd-1787039954/cpre_foundationlevel_syllabus_en_v.3.3.0.pdf
- ISO/IEC/IEEE 29148:2018: the characteristics the model review checks,
  taken from secondary sources that the validation reference names.
  https://www.iso.org/standard/72089.html
- Ian Sommerville, *Software Engineering* (German edition), chapter 4,
  sections 4.2 to 4.6: the requirements engineering spiral, interview rules,
  observation, stories and scenarios, the change process. Paraphrased from the
  maintainer's notes on the chapter, not checked against the book.
- DIN 69901-5: Lastenheft and Pflichtenheft.
  https://www.dinmedia.de/en/standard/din-69901-5/113428752
- BGB § 631 (Werkvertrag) and § 640 (Abnahme), for orientation only:
  https://www.gesetze-im-internet.de/bgb/__631.html,
  https://www.gesetze-im-internet.de/bgb/__640.html

As of 2026-12-10, the vocabulary follows the CPRE Foundation Level syllabus
3.3.0, released 2026-04-01.
