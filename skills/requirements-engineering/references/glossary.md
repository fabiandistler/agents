# Glossary: requirements engineering

The vocabulary of this skill. Use these terms exactly, in the user's chat and
in the documents the skill writes. German equivalents follow in parentheses,
because the documents are written in the project's language. The terms follow
the IREB CPRE Foundation Level syllabus where it has one; where Sommerville's
textbook uses another word, that word is listed under _Avoid_.

This file holds the skill's own terms. The client's domain terms go into the
project's `GLOSSARY.md` instead.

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
The first step of every run: the questions about contract type, teams,
criticality and stability that decide how much documentation the project
needs.
