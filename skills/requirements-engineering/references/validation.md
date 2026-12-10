# Validating requirements

How to review requirements once the checker exits 0: the ISO/IEC/IEEE 29148
characteristics the model review checks, worked examples, the findings report,
the stakeholder validation, and the handover. The Review mode opens this page
before the model review; the entry shape is in
[../assets/requirements.md](../assets/requirements.md).

## Contents

- [Three stages](#three-stages)
- [Characteristics of one requirement](#characteristics-of-one-requirement)
- [Characteristics of the set](#characteristics-of-the-set)
- [Worked examples](#worked-examples)
- [Reporting findings](#reporting-findings)
- [Stakeholder validation](#stakeholder-validation)
- [Handing over](#handing-over)
- [Source](#source)

## Three stages

**Problem:** each kind of check finds a different kind of defect, and a stage
that runs too early spends its attention on what a cheaper one finds by rule.

1. The checker finds defects of form: missing fields, duplicate IDs,
   confirmations without name or date, unmeasured quality requirements, words
   from its vague-word list, several "muss"/"shall", unknown dependencies.
2. The model review finds defects of meaning that no rule sees: two readings
   of one sentence, a missing condition, two behaviours in one entry, two
   entries that contradict each other.
3. The stakeholder validation decides whether these are the right
   requirements at all. **Validation** means checking with the stakeholders
   that the requirements state what they need; stages 1 and 2 only check that
   the requirements are written well, which is called verification.

Run them in this order, and run stage 1 again after every fix.

## Characteristics of one requirement

**Problem:** "check the requirements" without a list finds whatever the
reviewer happens to notice, and misses the rest the same way every time.

ISO/IEC/IEEE 29148 names nine characteristics of a well-formed requirement.
The list and the paraphrases follow secondary sources, not the standard's
text (see [Source](#source)); the German names are this skill's rendering.

- **Necessary** (notwendig): without it the system would have a gap a
  stakeholder cares about. Check that the rationale names that gap.
- **Appropriate** (angemessen): the detail fits the level it describes; it
  states what the system does, not how it is built, unless a **constraint**
  mandates the how.
- **Unambiguous** (eindeutig): it can be read one way only. Look for
  pronouns, "und/oder", unclear limits ("über 5 000 €": included or not,
  gross or net?), passive voice that hides who acts, and terms missing from
  the project's `GLOSSARY.md`.
- **Complete** (vollständig): it needs no further explanation to be built
  and tested: actor, trigger, conditions, response and every value are
  there, and no "TBD".
- **Singular** (singulär): it states one capability. Two responses joined by
  "und"/"and" under one "muss" pass the checker and still make two
  requirements.
- **Feasible** (machbar): it can be built within the technical, cost and
  schedule limits at an acceptable risk.
- **Verifiable** (verifizierbar): inspection, analysis, demonstration or a
  test can show that it is met. Its acceptance criterion names an outcome a
  tester observes.
- **Correct** (korrekt): it says what its source said, neither more nor
  less.
- **Conforming** (konform): it follows the shape the project agreed on: the
  entry template, an EARS sentence or a user story, Gherkin keywords, the
  glossary's terms.

Six of the nine can be judged from the text, the glossary and the README.
Necessary, feasible and correct need knowledge only the stakeholders or the
team have: raise them as questions, never as verdicts.

## Characteristics of the set

**Problem:** every entry can be well written while the file as a whole
contradicts itself or leaves out half the system.

After the entries, review the file as a whole against the five
characteristics 29148 names for a set, again after secondary sources:

- **Complete** (vollständig): the set covers what the system needs. Walk the
  README's stakeholders, the "what can go wrong" of each scenario, and the
  ISO/IEC 25010 characteristics from [writing.md](writing.md); name what no
  entry covers.
- **Consistent** (konsistent): no two entries contradict each other, and
  each term means one thing throughout.
- **Feasible** (machbar): the set as a whole fits budget and schedule; the
  Musts stay near 60 % of the effort.
- **Comprehensible** (verständlich): its readers, client, team and testers,
  understand what is expected and how the entries relate.
- **Able to be validated** (validierbar): every entry has a source and a
  stakeholder who can confirm it, so stage 3 can decide it.

The IREB CPRE syllabus adds two criteria for a set: non-redundant (no entry
repeats another) and traceable (each entry has its source and its
dependencies). Check them too, under their own names.

## Worked examples

**Problem:** a reviewer without examples flags style and misses meaning; with
worked examples, language models classified ambiguous requirements markedly
better in an industrial study (Bashir et al., ICSME 2025).

Read all pairs before the first entry of a review. Each bad entry passes the
checker; the defect is one only a reader finds. A pair shows the heading and
the fields the finding is about; the other fields stay as in the template.

### Unambiguous

```markdown
### REQ-021 Rechnungsfreigabe

- Anforderung: Wenn eine Rechnung über 5 000 € eingeht, muss das Rechnungsportal sie dem Vorgesetzten zur Freigabe vorlegen.
```

Finding: `REQ-021, unambiguous: "über 5 000 €" leaves open whether 5 000 € itself counts and whether the amount is gross or net; "dem Vorgesetzten" can be the clerk's or the cost-centre owner's superior.`

```markdown
### REQ-021 Rechnungsfreigabe

- Anforderung: Wenn eine Rechnung mit einem Bruttobetrag von mindestens 5 000,00 € eingeht, muss das Rechnungsportal sie der Leitung der Kostenstelle zur Freigabe vorlegen, die auf der Rechnung steht.
```

### Singular

```markdown
### REQ-008 Bestellung abschließen

- Anforderung: Wenn ein Kunde eine Bestellung absendet, muss der Webshop die Mengen im Lagerbestand reservieren und ihm eine Bestätigung per E-Mail senden.
```

Finding: `REQ-008, singular: two responses under one "muss"; reservation and e-mail fail and get tested separately. Proposal: split into two entries with the same source.`

```markdown
### REQ-008 Bestellmengen reservieren

- Anforderung: Wenn ein Kunde eine Bestellung absendet, muss der Webshop die bestellten Mengen im Lagerbestand reservieren.

### REQ-031 Bestellbestätigung per E-Mail

- Anforderung: Wenn ein Kunde eine Bestellung absendet, muss der Webshop ihm innerhalb von 5 Minuten eine Bestellbestätigung an seine hinterlegte E-Mail-Adresse senden.
```

### Verifiable

```markdown
### REQ-017 Export the monthly cost report

- Statement: As a controller, I want to export the monthly cost report, so that I can send it to the cost-centre managers.
- Acceptance: Given the cost report for November, when I export it, then the export works without errors.
```

Finding: `REQ-017, verifiable: "works without errors" is no observable outcome; the acceptance names neither the file format nor its content. Question for the controller: which format do the managers open?`

```markdown
### REQ-017 Export the monthly cost report

- Statement: As a controller, I want to export the monthly cost report, so that I can send it to the cost-centre managers.
- Acceptance: Given the cost report for November with 42 cost centres, when I export it, then I receive one XLSX file with one row per cost centre and the same totals as on screen.
```

### Complete

```markdown
### REQ-024 Passwort zurücksetzen

- Anforderung: Wenn ein Nutzer „Passwort vergessen“ wählt, muss das Kundenportal ihm einen Link zum Zurücksetzen senden.
```

Finding: `REQ-024, complete: the entry names neither where the link goes nor how long it works; the case of an unregistered address is missing.`

```markdown
### REQ-024 Passwort zurücksetzen

- Anforderung: Wenn ein Nutzer unter „Passwort vergessen“ eine registrierte E-Mail-Adresse eingibt, muss das Kundenportal an diese Adresse einen Link senden, mit dem er innerhalb von 30 Minuten ein neues Passwort setzen kann.
```

The unregistered address becomes its own entry with "Falls … dann".

### Appropriate

```markdown
### REQ-012 Änderungshistorie der Kundendaten

- Anforderung: Das Kundenportal muss jede Änderung an Kundendaten in der PostgreSQL-Tabelle customer_history speichern.
```

Finding: `REQ-012, appropriate: database and table are a design decision, not a stakeholder need. Question for Kim Weber: what does the history serve, an audit or undoing changes? If IT policy mandates PostgreSQL, that is a constraint with the policy as its source.`

```markdown
### REQ-012 Änderungshistorie der Kundendaten

- Anforderung: Wenn ein Sachbearbeiter Kundendaten ändert, muss das Kundenportal den alten Wert, den neuen Wert, den Sachbearbeiter und den Zeitpunkt speichern.
```

### Conforming

```markdown
### REQ-019 Sitzungsende

- Art: Qualität (Security: confidentiality)
- Anforderung: Nach 15 Minuten ohne Eingabe soll das Kundenportal die Sitzung beenden.
- Akzeptanz: Testen, ob man nach 15 Minuten abgemeldet ist.
```

Finding: `REQ-019, conforming: bare "soll" reads as binding or optional, the sentence follows no EARS pattern, and the acceptance is no Gherkin scenario.`

```markdown
### REQ-019 Sitzungsende

- Art: Qualität (Security: confidentiality)
- Anforderung: Wenn ein angemeldeter Nutzer 15 Minuten lang keine Eingabe macht, muss das Kundenportal seine Sitzung beenden.
- Akzeptanz: Gegeben sei ein angemeldeter Nutzer, wenn 15 Minuten lang keine Eingabe kommt, dann zeigt das Kundenportal die Anmeldeseite.
```

### Necessary and correct: questions, not verdicts

```markdown
### REQ-027 Rechnungen archivieren

- Anforderung: Das Rechnungsportal muss jede freigegebene Rechnung als PDF/A-3 archivieren.
- Quelle: Petra Lang (Kreditorenbuchhaltung), Interview, 2026-12-03
```

Bad finding: `REQ-027 is not necessary, because the DMS already archives invoices. Removed.`

Good finding: `REQ-027, necessary: question for Petra Lang: does the DMS already archive released invoices? REQ-027, correct: the source says "revisionssicher archivieren"; is PDF/A-3 her requirement or our reading of it?`

### Consistent (set)

```markdown
### REQ-005 Abgelehnte Bewerbungen löschen

- Anforderung: Wenn seit der Absage einer Bewerbung 6 Monate vergangen sind, muss das Bewerberportal die Bewerbung löschen.

### REQ-033 Talentpool

- Anforderung: Wenn ein abgelehnter Bewerber der Aufnahme in den Talentpool zustimmt, muss das Bewerberportal seine Bewerbung 24 Monate speichern.
```

Finding: `set, consistent: REQ-005 and REQ-033 contradict each other for a rejected applicant who agreed to the talent pool. Question for the HR lead: does the consent extend the retention?`

```markdown
### REQ-005 Abgelehnte Bewerbungen löschen

- Anforderung: Wenn seit der Absage einer Bewerbung 6 Monate vergangen sind und der Bewerber nicht der Aufnahme in den Talentpool zugestimmt hat, muss das Bewerberportal die Bewerbung löschen.
- Hängt ab von: REQ-033
```

## Reporting findings

**Problem:** findings without an ID and a characteristic cannot be checked
off, and a verdict where a question belongs takes the decision away from the
stakeholder.

- One line per finding: the requirement ID, or "set"; the characteristic; the
  words at fault, quoted; and a proposed fix or a question naming the
  stakeholder who can answer it.
- Report a finding only when you can name the second reading, the missing
  piece or the conflicting entry. "Could be clearer" is no finding.
- Leave out what the checker reports; it has already passed.
- Necessary, feasible and correct are questions for the stakeholder in the
  source, or for the team when the question is feasibility.
- Never set a status to confirmed or rejected, and never call an entry
  valid. When a fix needs a value the source does not give, propose one, keep
  the entry proposed, and add an open question to the README.

Print the report in the chat, in the user's language:

```text
Model review: docs/requirements/requirements.md, 14 entries

REQ-008  singular: … Proposal: …
REQ-017  verifiable: … Question for <stakeholder>: …
set      consistent: REQ-005 and REQ-033 … Question for <stakeholder>: …

No finding: REQ-001, REQ-002, …
```

Apply a proposed fix only when the user agrees. A fix to a confirmed entry
sets it back to proposed. Then run the checker again.

## Stakeholder validation

**Problem:** the model can tell whether a requirement is written well, but
only the stakeholders know whether it is the one they need.

1. Prepare one list per stakeholder: their proposed entries, the questions
   from the model review, and the open questions in the README that name
   them. Print it in the chat for the user to take along.
2. Walk the entries with the stakeholder, in a meeting or in writing. Walk at
   least one scenario through them, or show a prototype: an entry that reads
   well on its own can be wrong in the flow.
3. Collect in the meeting, rewrite afterwards: finding a defect and fixing it
   are separate steps, so the stakeholder sees every problem before the first
   fix.
4. When two stakeholders disagree, record the conflict as an open question
   naming both. The person the README names as deciding resolves it, by
   agreement, compromise, variants or decision; record who decided. The agent
   never picks a side.
5. Record what the user reports for each entry:
   - Agreed: `bestätigt (<Name>, <Datum>)` / `confirmed (<name>, <date>)`,
     with the stakeholder's name and the day they agreed, priority included.
     Without a name or a date, ask for it; the entry stays proposed until the
     user gives both. Silence, or an entry nobody objected to, is not
     agreement.
   - Decided against: `verworfen` / `rejected`. The entry stays.
   - Wants a change: reword it, keep it proposed, run the checker and the
     model review on it again, and take it back.
   - No answer yet: keep it proposed, with an open question in the README.
6. Run the checker again: it reports a confirmation without a name or a
   date.

When the user is the stakeholder who decides, for example the product owner,
their agreement in the chat counts, with their name and that day's date.

On the **Pflichtenheft track**, the client's confirmation of the whole
Pflichtenheft sets the **baseline**; record it as
[change.md](change.md#the-baseline) describes. From then on, changes go
through the Change mode.

## Handing over

**Problem:** reviewed requirements that never reach the team's backlog do
not get built, and every repository tracks its work in a different tool.

- The review is done when every entry is confirmed or rejected, or when the
  user decides to hand over the confirmed part now.
- Only confirmed entries are handed over; proposed ones wait for the next
  round.
- If `to-tickets` is available, suggest the user run it on the requirements
  file, naming the confirmed IDs. Otherwise tell the user that these
  requirements are ready to transfer to their tracker, and that each ticket
  should name its requirement ID and carry its acceptance criteria.
- Create no tickets, issues or work items yourself, even when a tracker's
  command line is at hand.
- Set the README's next step, such as the next stakeholder round for the
  entries still proposed.

## Source

- ISO/IEC/IEEE 29148:2018, *Requirements engineering*: catalogue page
  https://www.iso.org/standard/72089.html and its official preview, for the
  clause numbers only (5.2.5 characteristics of individual requirements,
  5.2.6 characteristics of a set). Its revision:
  https://www.iso.org/standard/94091.html. The standard's text was not
  consulted.
- Secondary sources for the two lists, which agree with each other:
  - Inthongsuk et al., *ImReq*, Table I (the nine characteristics, and which
    of them need project context): https://arxiv.org/pdf/2611.36969
  - Modern Requirements, "ISO 29148 Explained" (the five set
    characteristics): https://www.modernrequirements.com/blogs/iso-29148-explained/
  - John Welford, "The application of ISO 29148 to requirements in NZ
    infrastructure projects", INCOSE NZ slides (the clause numbers):
    http://www.extuitive.co.uk/papers/iso29148NzRequirements.pdf
- IREB, *CPRE Foundation Level Syllabus* 3.3.0, sections 3.8 (quality
  criteria, used as a cross-check), 4.3 (conflicts) and 4.4 (validation);
  paraphrased.
  https://hub.ireb.org/media/pages/resources/cpre-foundation-level-syllabus/9c084b1cfd-1787039954/cpre_foundationlevel_syllabus_en_v.3.3.0.pdf
- Bashir, Ferrari, Khan, Strandberg, Haider, Saadatmand, Bohlin,
  "Requirements Ambiguity Detection and Explanation with LLMs: An Industrial
  Study", ICSME 2025 Industry Track: on three industrial requirement sets,
  small open models classified ambiguous requirements about a fifth better
  with ten examples in the prompt than with none.
  https://www.ipr.mdu.se/pdf_publications/7221.pdf

As of 2026-12-10, both 29148 lists follow the secondary sources above, not
the standard's text. ISO marks the 2018 edition as to be revised; the DIS
ballot on its third edition closed on 2026-12-08, so the characteristics may
change with it.
