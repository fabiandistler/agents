# Pflichtenheft

How to write the Pflichtenheft on the Pflichtenheft track: why every entry
needs an acceptance criterion, the outline and where each entry goes, the epic
level for an agile fixed price, a client's Lastenheft as a source, and the
client's confirmation. The Write mode opens this page; the skeleton is
[../assets/pflichtenheft.md](../assets/pflichtenheft.md).

## Contents

- [Acceptance criteria and the Abnahme](#acceptance-criteria-and-the-abnahme)
- [Outline](#outline)
- [Where each entry goes](#where-each-entry-goes)
- [Agile fixed price: epics and stories](#agile-fixed-price-epics-and-stories)
- [A Lastenheft from the client](#a-lastenheft-from-the-client)
- [Confirmation](#confirmation)
- [Source](#source)

## Acceptance criteria and the Abnahme

**Problem:** under a fixed-price contract the client accepts a result, not
effort, and a requirement without an acceptance criterion leaves the
acceptance to whoever argues best.

- A Werkvertrag (§ 631 BGB) obliges the contractor to deliver the promised
  result and the client to pay for it; fixed-price software projects are
  usually contracted this way. Time and material is usually a Dienstvertrag
  (§ 611 BGB), which owes the work, not a result.
- In the Abnahme (§ 640 BGB) the client accepts the work as made as
  contracted. The client may not refuse it over an insignificant defect, and
  work counts as accepted when the client lets a reasonable deadline after
  completion pass without naming at least one defect.
- The Pflichtenheft says what "as contracted" means. Every entry therefore
  carries an acceptance criterion, and the Abnahme is checked against these
  criteria: each is a test the client can run or watch.

The checker reports an entry without `Akzeptanz` / `Acceptance` as
`missing-field`; fix every such finding before the client confirms.

## Outline

**Problem:** a home-grown structure leaves gaps the client finds at the
Abnahme, and the outline most templates still copy, IEEE 830-1998, has been
superseded by ISO/IEC/IEEE 29148.

The outline follows the SRS example outline of ISO/IEC/IEEE 29148:2018
(clause 8.5.2) as secondary sources render it; it is not checked against the
standard's text. Those sources agree on the frame and disagree on chapter 3,
so chapter 3 takes the order of the standard's SRS content clauses (9.6.11 to
9.6.18) from the table of contents of its official preview. German heading
first, the clause in brackets:

- 1 Einleitung / Introduction
  - 1.1 Zweck / Purpose (9.6.2): what the document is for, who reads it.
  - 1.2 Umfang / Scope (9.6.3): the system by name, what it does and does
    not do, the benefit for the client; for a delivery in stages, which stage
    delivers which part (9.6.9, apportioning).
  - 1.3 Produktüberblick / Product overview
    - 1.3.1 Produktumfeld / Product perspective (9.6.4): the systems, users
      and interfaces around the system.
    - 1.3.2 Produktfunktionen / Product functions (9.6.5): each function area
      in one sentence with its REQ IDs; no requirement is stated here.
    - 1.3.3 Nutzergruppen / User characteristics (9.6.6): who uses the
      system, with their expertise and how often.
    - 1.3.4 Einschränkungen / Limitations (9.6.7): what narrows the
      contractor's options, by the REQ IDs of the constraints in chapter 3.
  - 1.4 Begriffe / Definitions: points to the project's `GLOSSARY.md`, which
    goes to the client with the Pflichtenheft.
- 2 Referenzen / References: the Lastenheft with version and date, the
  contract, and the standards and interface documents that entries cite.
- 3 Anforderungen / Specified requirements (9.6.10), every entry of the
  project, in eight sections 3.1 to 3.8; see the next section.
- 4 Verifikation / Verification (9.6.19): how the Abnahme runs: test
  environment, test data, who takes part, how findings are recorded. The
  criteria stay in the entries, so nothing is written twice.
- 5 Anhang / Appendices (9.6.20)
  - 5.1 Annahmen und Abhängigkeiten / Assumptions and dependencies (9.6.8):
    the `A-nnn` list. On this track it lives here, not in the README, because
    the client confirms the assumptions with the contract.
  - 5.2 Abkürzungen / Acronyms and abbreviations.

Keep a chapter that has nothing to say, with "entfällt" / "not applicable" and
the reason, so the client sees that it was considered.

## Where each entry goes

**Problem:** an entry filed under the wrong chapter is missed by the reader
who checks that chapter, typically the client's specialist for it.

Entry headings and IDs follow the template. With many entries in a section,
add numbered subheadings (3.2.1, 3.2.2) and put the entries one level below.

- 3.1 Schnittstellen / External interfaces (9.6.11): every input and output
  of the system, to users, hardware, other software and networks; a
  compatibility requirement about an interface goes here.
- 3.2 Funktionen / Functions (9.6.12): the functional requirements, grouped
  by function area or epic.
- 3.3 Benutzbarkeit / Usability (9.6.13): quality requirements of the 25010
  characteristic interaction capability.
- 3.4 Leistung / Performance (9.6.14): performance efficiency: response
  times, throughput, users, data volumes.
- 3.5 Daten / Logical database (9.6.15): what data the system keeps, how it
  relates, its integrity rules and how long it is kept.
- 3.6 Entwurfsrandbedingungen / Design constraints (9.6.16): mandated
  platform, language, framework or hardware.
- 3.7 Normen und Vorschriften / Standards compliance (9.6.17): constraints
  from laws, regulations and standards, each naming its paragraph.
- 3.8 Weitere Qualitätsmerkmale / Software system attributes (9.6.18): the
  other 25010 characteristics: reliability, security, maintainability,
  flexibility, safety.

## Agile fixed price: epics and stories

**Problem:** a fixed price needs a scope the contract fixes, while sprints
need detail that only emerges as the team builds; specifying every story up
front defeats the sprints, specifying none leaves the Abnahme nothing to check.

- Chapter 3.2 holds one entry per epic: an EARS sentence for the capability,
  and acceptance criteria at epic level, end-to-end scenarios for each business
  case the client named. These are what the Abnahme checks.
- Quality requirements, constraints and interfaces stay at full detail in
  their chapters: they apply to every story, and the Abnahme measures them.
- The stories live in the team's product backlog, not in the repository, and
  the Pflichtenheft never lists them. A story adds detail without restating
  its epic, so no requirement has two homes. Its acceptance criteria are the
  sprint review's check; the epic's are the Abnahme's.
- Draft each story as a story-track entry whose ID is its epic's ID plus a
  number, `REQ-005.1`, `REQ-005.2`, …, and whose source is the person or
  meeting it comes from. It stays proposed until the product owner confirms
  it with name and date.
- Keep the drafts in a file at a path outside the repository that the user
  names, as for a questionnaire, and run the checker on that file. It reads
  the file alone, so a story lists no epic or assumption under `Hängt ab von`
  / `Depends on`: the ID names the epic, and the epic carries the
  assumptions.
- Once the checker exits 0 on the file, hand the confirmed stories over as
  the Review mode hands over confirmed entries; the product owner orders the
  backlog.
- A story that needs behaviour outside its epic's acceptance criteria changes
  the contract; once the client has confirmed the Pflichtenheft, take it to
  the Change mode.

## A Lastenheft from the client

**Problem:** a Lastenheft copied into the Pflichtenheft keeps its vague and
bundled items, and the client's wording becomes the contractor's promise
without anyone checking it.

- Record the Lastenheft as a source: list it in chapter 2 with title, version
  and date. It stays the client's document; cite it, do not copy it into the
  repository.
- Turn each item into one or more entries, and rewrite it on the way: split
  bundled items, give vague words a measured value, add acceptance criteria.
- Each entry's source names the Lastenheft, its version and the section,
  `Quelle: Lastenheft Kundenportal, Version 1.2, Abschnitt 4.3`.
- Every such entry starts as proposed, though the client wrote the item: the
  entry is the contractor's reading of it, and only the client's confirmation
  makes that reading binding.
- An item the contractor will not deliver stays as an entry with priority
  Won't and its rationale, so the gap is agreed now, not found at the Abnahme.
- An item nobody can interpret or price becomes an open question in the
  README, naming the client's contact who can answer it.

## Confirmation

**Problem:** work started on an unconfirmed Pflichtenheft rests on the
contractor's reading of the Lastenheft, and every difference surfaces as a
dispute at the Abnahme.

Take the Pflichtenheft to the client once the checker passes and the model
review is done, and walk it with them as in any stakeholder validation. Ask
for the confirmation before implementation starts: DIN 69901-5 has the work
follow the client's acceptance of the Pflichtenheft, and only the confirmed
text is what the Abnahme checks.

## Source

- ISO/IEC/IEEE 29148:2018, catalogue page and the revision that will replace
  it: https://www.iso.org/standard/72089.html,
  https://www.iso.org/standard/94091.html. Clause numbers and the order of
  the SRS content clauses come from the official preview, hosted by iTeh
  Standards:
  https://cdn.standards.iteh.ai/samples/72089/62bb2ea1ef8b4f33a80d984f826267c1/ISO-IEC-IEEE-29148-2018.pdf
- The SRS example outline (clause 8.5.2), from secondary sources that disagree
  on chapter 3: https://github.com/bonellia/srs-ieee-latex,
  https://entalpa.com/en/guides/srs-template,
  https://www.reqview.com/papers/ReqView-Example_Software_Requirements_Specification_SRS_Document.pdf
- IEEE 830-1998, superseded by ISO/IEC/IEEE 29148:
  https://standards.ieee.org/ieee/830/1222/
- DIN 69901-5, catalogue page:
  https://www.dinmedia.de/en/standard/din-69901-5/113428752. Its definitions
  of Lastenheft and Pflichtenheft, and that implementation starts after the
  client accepts the Pflichtenheft, from secondary sources:
  https://de.wikipedia.org/wiki/Lastenheft,
  https://de.wikipedia.org/wiki/Pflichtenheft
- § 611, § 631 and § 640 BGB, consolidated text of the Federal Ministry of
  Justice, for orientation only:
  https://www.gesetze-im-internet.de/bgb/__611.html,
  https://www.gesetze-im-internet.de/bgb/__631.html,
  https://www.gesetze-im-internet.de/bgb/__640.html

As of 2026-12-10, ISO/IEC/IEEE 29148:2018 is the current edition and its third
edition is a draft (DIS) whose ballot closed on 2026-12-08; the outline above
was not checked against either text. DIN 69901-5 is cited in its edition of
2009-01, and the three BGB paragraphs were read in their consolidated version.
