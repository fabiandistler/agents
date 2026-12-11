# Glossary: requirements engineering

The vocabulary of this skill. Use these terms exactly, in the user's chat and
in the documents the skill writes. German equivalents follow in parentheses,
because the documents are written in the project's language. The terms follow
the IREB CPRE Foundation Level syllabus where it has one; other words for the
same concept, such as older textbook terms, are listed under _Avoid_.

This file holds the skill's own terms. The client's domain terms go into the
project's `GLOSSARY.md` instead.

## Contents

- [Kinds of requirement](#kinds-of-requirement)
- [Provenance and status](#provenance-and-status)
- [Contract documents](#contract-documents)
- [Process](#process)
- [Source](#source)

## Kinds of requirement

**Functional requirement** (de: funktionale Anforderung):
A requirement about a result or a behaviour that a function of the system
provides.
_Avoid_: feature requirement

**Quality requirement** (de: Qualitätsanforderung):
A requirement about a quality concern that the **functional requirements** do
not cover, such as performance, security or learnability, stated with a
measurable criterion.
_Avoid_: non-functional requirement, nichtfunktionale Anforderung, NFR

**Constraint** (de: Randbedingung):
A requirement that narrows the solution space beyond what the **functional
requirements** and **quality requirements** need, such as a mandated platform,
law or interface.
_Avoid_: restriction, limitation

**Assumption** (de: Annahme):
Something about the system's environment that is held true without proof;
requirements that rest on it fail when it turns out false.
_Avoid_: using it for a requirement nobody has confirmed (that is **Proposed**)

## Provenance and status

**Source** (de: Quelle):
The person, meeting or document a requirement comes from.
_Avoid_: origin, reference

**Proposed** (de: vorgeschlagen):
The status of a requirement that no named stakeholder has confirmed yet,
including every requirement the agent suggested itself.
_Avoid_: assumed, draft, Annahme

**Confirmed** (de: bestätigt):
The status of a requirement that a named stakeholder agreed to on a recorded
date.
_Avoid_: approved, accepted, freigegeben

## Contract documents

**Lastenheft** (en: client requirements specification):
The client's statement of everything it requires from the contractor's
deliveries and services within one contract (DIN 69901-5).
_Avoid_: requirements document, Anforderungsdokument

**Pflichtenheft** (en: contractor specification):
The contractor's specification of how it will realise the client's
**Lastenheft** (DIN 69901-5).
_Avoid_: SRS, Gesamtsystemspezifikation, functional specification

## Process

**Context check** (de: Kontext-Check):
The first step of every run: the question for the subject and where it
lives, then the questions about contract type, teams, criticality, stability
and size that decide the project's **track** and whether the **short path**
applies.

**Subject** (de: Gegenstand):
What the requirements are about, in one sentence (a feature, an issue, a
change), and where it lives. A repository, a product or a catalogue alone is
not a subject.
_Avoid_: scope, topic

**Track** (de: Zweig):
One of the two ways the skill documents a project: the **Pflichtenheft
track** for fixed-price contracts, several teams or critical systems, the
**story track** for time-and-material work and internal sprints.
_Avoid_: branch, path (the **short path** is a shape within the story track), mode

**Short path** (de: kurzer Weg):
A reduced shape within the **story track**, not a third track: for a subject
that fits in one ticket and has the user as its only deciding stakeholder,
each entry needs only statement, acceptance, **source** and status.
_Avoid_: light mode, lite track

**Validation** (de: Validierung):
Checking with the stakeholders that the documented requirements state what
they need; the checker and the model review only check that the requirements
are written well (verification).
_Avoid_: verification, Abnahme (the client's acceptance of the built result)

**Baseline** (de: Baseline):
The agreed state of the **Pflichtenheft** once the client has confirmed it;
from then on every change needs a **change request**.
_Avoid_: freeze, sign-off

**Change request** (de: Änderungsantrag):
A recorded proposal to change a requirement after the **baseline**, with its
cause, the requirements it affects, its cost and the decision on it.
_Avoid_: change order, Nachtrag (the Nachtrag is the contract amendment a
change request can lead to)

## Source

- IREB, *CPRE Foundation Level Syllabus* 3.3.0 and its glossary: the kinds of
  requirement, source, validation, baseline and change request; paraphrased.
  https://hub.ireb.org/media/pages/resources/cpre-foundation-level-syllabus/9c084b1cfd-1787039954/cpre_foundationlevel_syllabus_en_v.3.3.0.pdf
- DIN 69901-5:2009, Lastenheft and Pflichtenheft, read through secondary
  sources: https://de.wikipedia.org/wiki/Lastenheft,
  https://de.wikipedia.org/wiki/Pflichtenheft
