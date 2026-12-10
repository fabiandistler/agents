# Writing requirements

How to write the entries of the requirements file: the entry shape, the
sentence patterns, acceptance criteria, quality requirements, constraints,
assumptions, status and priority, and the client's terms. The Write mode opens
this page; the entry shape itself is in
[../assets/requirements.md](../assets/requirements.md).

## Contents

- [The entry](#the-entry)
- [User stories](#user-stories)
- [EARS sentences](#ears-sentences)
- [Acceptance criteria](#acceptance-criteria)
- [Quality requirements](#quality-requirements)
- [Constraints](#constraints)
- [Assumptions](#assumptions)
- [Status and priority](#status-and-priority)
- [Client terms in GLOSSARY.md](#client-terms-in-glossarymd)
- [Source](#source)

## The entry

**Problem:** requirements written each in a different shape get reviewed and
traced differently, and a missing field goes unnoticed.

Every requirement is one entry with these fields, labelled in the document's
language (German / English):

- `Art` / `Kind`: functional, quality with its ISO/IEC 25010 characteristic,
  or constraint.
- `Anforderung` / `Statement`: one requirement in one sentence. When it needs
  "und"/"and" to join two behaviours, write two entries.
- `Akzeptanz` / `Acceptance`: how a tester shows that it is met.
- `Begründung` / `Rationale`: why the stakeholder needs it, in one sentence;
  it lets the team judge trade-offs later.
- `Quelle` / `Source`: the meeting with date and timestamp, the person, or the
  document with its section. It points to the raw notes; it never copies them.
- `Status`, `Priorität` / `Priority`: see
  [Status and priority](#status-and-priority).
- `Hängt ab von` / `Depends on`: the requirement and assumption IDs this entry
  rests on, only when there are any.

A German story-track example, one functional and one quality requirement:

```markdown
### REQ-001 Kunden über die Kundennummer finden

- Art: funktional
- Anforderung: Als Sachbearbeiter im Innendienst möchte ich einen Kunden über seine Kundennummer finden, damit ich Rückfragen am Telefon sofort beantworten kann.
- Akzeptanz: Gegeben sei der Kunde 4711 im ERP, wenn ich 4711 in die Suche eingebe, dann zeigt die Trefferliste genau diesen Kunden.
  - Gegeben sei ein ERP ohne Kunden mit der Nummer 9999, wenn ich 9999 eingebe, dann meldet die Suche „Kein Kunde mit dieser Nummer“.
- Begründung: Der Innendienst sucht heute über den Namen und verliert bei gleichen Namen Zeit.
- Quelle: Refinement Kundensuche, 2026-12-08, 00:14:30
- Status: vorgeschlagen
- Priorität: Must
- Hängt ab von: A-001

### REQ-002 Antwortzeit der Kundensuche

- Art: Qualität (Performance efficiency: time behaviour)
- Anforderung: Wenn ein Sachbearbeiter nach einer Kundennummer sucht, muss das Kundenportal bei mindestens 95 % der Suchen die Trefferliste innerhalb von 1 s anzeigen.
- Akzeptanz: Gegeben seien 50 gleichzeitige Nutzer und 200 000 Kunden im ERP, wenn 1 000 Suchen nach Kundennummer laufen, dann zeigen mindestens 95 % die Trefferliste innerhalb von 1 s.
- Begründung: Die Suche läuft während des Telefonats; jede Wartezeit unterbricht das Gespräch.
- Quelle: Kim Weber (Teamleitung Innendienst), Refinement Kundensuche, 2026-12-08
- Status: bestätigt (Kim Weber, 2026-12-09)
- Priorität: Must
- Hängt ab von: REQ-001
```

## User stories

**Problem:** a requirement that names no user and no benefit tells the team
what to build, but not for whom or why, so nobody can weigh it against
another.

On the story track, the statement of a functional requirement is a user
story:

- German: `Als <Rolle> möchte ich <Ziel>, damit <Nutzen>.`
- English: `As a <role>, I want <goal>, so that <benefit>.`

The role is a user group named in the README's stakeholder list, not "der
Nutzer" when several groups use the system. One goal per story. A story alone
is not testable; its acceptance criteria make it so, and an exact rule (a
limit, a calculation) goes into them.

## EARS sentences

**Problem:** free prose hides the trigger, the precondition or the system that
has to respond, so two readers picture two behaviours.

Use an EARS sentence for every quality requirement and constraint, and for a
functional requirement wherever a user story does not fit (on the Pflichtenheft
track, for every one). The clauses always come in the same order: optional
preconditions, an optional trigger, the system's name, the response. A sentence
has any number of preconditions, at most one trigger and exactly one system.

The patterns, German first; the German wording is this skill's rendering, not
part of EARS:

- Ubiquitous, always active:
  `Das <System> muss <Reaktion>.` /
  `The <system> shall <response>.`
- State-driven, active while a state holds:
  `Solange <Vorbedingung>, muss das <System> <Reaktion>.` /
  `While <precondition>, the <system> shall <response>.`
- Event-driven, the response to a trigger:
  `Wenn <Auslöser>, muss das <System> <Reaktion>.` /
  `When <trigger>, the <system> shall <response>.`
- Optional feature, only where the product includes the feature:
  `Sofern <Merkmal vorhanden ist>, muss das <System> <Reaktion>.` /
  `Where <feature is included>, the <system> shall <response>.`
- Unwanted behaviour, the response to an undesired situation:
  `Falls <Auslöser>, dann muss das <System> <Reaktion>.` /
  `If <trigger>, then the <system> shall <response>.`
- Complex, keywords combined:
  `Solange <Vorbedingung>, wenn <Auslöser>, muss das <System> <Reaktion>.` /
  `While <precondition>, when <trigger>, the <system> shall <response>.`

Rules for the modal verb:

- "muss"/"shall" is binding: a system that does not meet it fails the
  acceptance. "sollte"/"should" is desirable; any pattern takes it in place
  of "muss".
- Never write bare "soll": German readers take it as binding or as optional,
  depending on who reads.
- At most one "muss" per sentence. Two binding responses are two requirements.
- In an EARS sentence, a Must priority takes "muss"/"shall"; a "sollte"
  sentence is Should or Could.
- Keep "Falls … dann" for unwanted behaviour, so it does not blur with "Wenn".

## Acceptance criteria

**Problem:** without agreed criteria, "done" is decided in the review by
whoever argues best, and testers have nothing to derive tests from.

Write each criterion as one Gherkin scenario on one line. German uses Gherkin's
official keywords "Gegeben sei" (plural "Gegeben seien"), "Wenn", "Dann", "Und",
"Aber"; English uses "Given", "When", "Then", "And", "But".

- Given: the state that already holds, not a user action.
- When: one event or action, by a person or another system.
- Then: an outcome a tester can observe, such as a shown value, a stored
  record, a message or a measured time. "works correctly" is not observable.
- Use concrete values ("Kunde 4711"), not abstractions ("ein gültiger Kunde").
- Cover the normal case and the most likely failure; each further scenario on
  its own indented line. Keep a scenario to three to five steps; a longer one
  usually tests two things.

## Quality requirements

**Problem:** "schnell" or "secure" reaches the contract unmeasured, and at the
acceptance nobody can show whether it was met.

- Kind: the characteristic's English name from ISO/IEC 25010:2023, and the
  subcharacteristic after a colon where one fits:
  `Qualität (Performance efficiency: time behaviour)`.
- Statement: an EARS sentence with the value and its unit.
- Acceptance: the measured value, its unit, and the conditions of the
  measurement (load, data volume, environment, where it is measured).
- Replace every vague word ("schnell", "einfach", "benutzerfreundlich",
  "fast", "easy") with a value. When the stakeholder has no number, propose
  one, keep the entry proposed, and add an open question to the README.
- Walk the nine characteristics with the stakeholder as a checklist, and write
  an entry for each one that matters for this system.

The nine characteristics of ISO/IEC 25010:2023, each with its
subcharacteristics:

- Functional suitability, the functions meet stated and implied needs:
  functional completeness, functional correctness, functional appropriateness.
- Performance efficiency, within time and throughput limits and with
  efficient resource use: time behaviour, resource utilization, capacity.
- Compatibility, exchanging information or sharing an environment with other
  products: co-existence, interoperability.
- Interaction capability, specified users can complete their tasks through
  the user interface: appropriateness recognizability, learnability,
  operability, user error protection, user engagement, inclusivity, user
  assistance, self-descriptiveness.
- Reliability, the specified functions keep working under specified
  conditions over time: faultlessness, availability, fault tolerance,
  recoverability.
- Security, defending against attacks and giving each party only the access
  it is authorised for: confidentiality, integrity, non-repudiation,
  accountability, authenticity, resistance.
- Maintainability, changeable effectively and efficiently: modularity,
  reusability, analysability, modifiability, testability.
- Flexibility, adapting to changed requirements, contexts or environments:
  adaptability, scalability, installability, replaceability.
- Safety, avoiding states that endanger life, health, property or the
  environment: operational constraint, risk identification, fail safe, hazard
  warning, safe integration.

Older documents use the 2011 names: usability is now interaction capability,
portability is now flexibility, maturity is now faultlessness, user interface
aesthetics is now user engagement, and accessibility is split into inclusivity
and user assistance. Safety is new.

## Constraints

**Problem:** a mandated platform, law or interface written as a wish gets
traded away in planning; as a kind of its own, it stays fixed.

- Kind: `Randbedingung` / `constraint`. A constraint restricts how the system
  is built (platform, language, interface, law); a quality requirement states
  how well it performs.
- Statement: a ubiquitous EARS sentence, such as
  `Das Kundenportal muss die Kundendaten über die REST-Schnittstelle des ERP lesen.`
- Source: whoever mandates it, with the document (IT policy, interface
  contract, law and paragraph).
- Acceptance: how compliance is checked, by a test of the interface, an
  inspection or a document. A constraint from a law is orientation, not legal
  advice.

## Assumptions

**Problem:** requirements rest on facts about the environment nobody checked,
and when one breaks, nobody knows which requirements fall with it.

- An assumption goes into the README's list, not into the requirements file:
  `- A-001 Die Kundennummern im ERP sind eindeutig. (Quelle: Kim Weber, 2026-12-08)`.
  IDs run `A-001`, `A-002`, … and are never reused. On the Pflichtenheft
  track the list is the Pflichtenheft's chapter 5.1 instead, because the
  client confirms the assumptions with it; see [pflichtenheft.md](pflichtenheft.md).
- If the system has to make it true, it is a requirement; if the environment
  is expected to keep it true, it is an assumption.
- Every entry that rests on an assumption lists its ID under `Hängt ab von` /
  `Depends on`. When the assumption breaks, review each entry that names it in
  the Change mode.

## Status and priority

**Problem:** an entry the agent wrote can look agreed when nobody agreed to
it, and a priority the model set reflects the model, not the client.

Status:

- `vorgeschlagen` / `proposed`: every new entry, and every entry the agent
  wrote or reworded.
- `bestätigt (<Name>, <Datum>)` / `confirmed (<name>, <date>)`: only after a
  named stakeholder agreed, in a meeting or in writing; the date is the day
  they agreed. Never on the agent's own judgement.
- `verworfen` / `rejected`: the stakeholder decided against it. The entry
  stays, so its ID and its rationale remain traceable.
- The status covers the whole entry, priority included. A changed statement,
  acceptance or priority sets a confirmed entry back to proposed.

Priority uses MoSCoW, which sorts requirements into scope for one release or
timebox:

- Must: without it the release is pointless, unlawful or unsafe. If a
  workaround exists, it is not a Must.
- Should: important and painful to leave out, but a workaround exists.
- Could: desirable; the first to drop when time runs short.
- Won't: agreed not to deliver this time, and recorded so it does not creep
  back in.

Keep the Musts to about 60 % of the effort, so that Should and Could leave room
when estimates slip. Priorities hold for one timeframe; review them at the end
of each timebox or release. The agent proposes a priority with its reason, and a
stakeholder confirms it with the entry. MoSCoW decides what is in scope; the
order of the backlog is the product owner's decision, and the agent never
reorders it.

## Client terms in GLOSSARY.md

**Problem:** when client and team use one word for two things, or two words
for one thing, each side reads the requirements differently.

A term is settled when the stakeholder agreed what it means. Write it into the
project's `GLOSSARY.md` at the repository root, created with the first term; if
a `GLOSSARY-MAP.md` lists several contexts, use that context's glossary and ask
when the context is unclear. The format is the one `domain-modeling` uses:

```markdown
# <Context name>

<One or two sentences on what this context is.>

## Language

**Kundennummer**:
Die siebenstellige Nummer, unter der das ERP einen Kunden führt.
_Avoid_: Kunden-ID, Debitorennummer
```

- One term per concept; list the rejected synonyms under `_Avoid_`.
- One or two sentences saying what the term is, in the project's language.
- Only the client's domain terms. The skill's own vocabulary (requirement,
  source, track, baseline) stays out; it lives in [glossary.md](glossary.md).
- Use the settled term in every entry, never one of its `_Avoid_` synonyms.

## Source

- Alistair Mavin, *EARS: the Easy Approach to Requirements Syntax*, the
  official guide: patterns, clause order and ruleset; paraphrased. The German
  rendering is this skill's own. https://alistairmavin.com/ears/
- ISO/IEC 25010:2023, *Product quality model*, catalogue page
  https://www.iso.org/standard/78176.html and the standard's preview pages
  (scope, foreword, clause 3), hosted by iTeh Standards:
  https://cdn.standards.iteh.ai/samples/78176/13ff8ea97048443f99318920757df124/ISO-IEC-25010-2023.pdf
  The remaining subcharacteristics follow the ISO 25000 portal, a secondary
  source: https://iso25000.com/index.php/en/iso-25000-standards/iso-25010
- Cucumber, *Gherkin reference* and the German keywords:
  https://cucumber.io/docs/gherkin/reference/,
  https://cucumber.io/docs/gherkin/languages/
- IREB, *CPRE Foundation Level Syllabus* 3.3.0, sections 1.1 (kinds of
  requirements), 3.3 (phrase templates, including EARS and the user-story
  template) and 4.2 (a quality model as a checklist); paraphrased.
  https://hub.ireb.org/media/pages/resources/cpre-foundation-level-syllabus/9c084b1cfd-1787039954/cpre_foundationlevel_syllabus_en_v.3.3.0.pdf
- DSDM Consortium, *DSDM Agile Project Framework* handbook, chapter 10
  (MoSCoW prioritisation); paraphrased.
  https://www.agilebusiness.org/wp-content/uploads/2026/05/DSDM-Agile-Project-Framework-Handbook.pdf
- Ken Schwaber and Jeff Sutherland, *The Scrum Guide* 2020: the product owner
  orders the product backlog. https://scrumguides.org/scrum-guide.html
- Matt Pocock, `domain-modeling` skill, `GLOSSARY-FORMAT.md` (MIT License):
  the `GLOSSARY.md` format. https://github.com/mattpocock/skills

As of 2026-12-10, the EARS patterns were checked against Mavin's guide, and
the 25010 list against the preview of the second edition, published 2023-11:
the preview names all nine characteristics, the subcharacteristics of the
first four, and every name changed since 2011. The other subcharacteristics
of reliability, security, maintainability and flexibility come from the
secondary source.
