# Changes file template

On the Pflichtenheft track, once the client has confirmed the Pflichtenheft
(the baseline), the requirements-engineering skill creates
`docs/requirements/changes.md` with the first change request, from the variant
below that matches the project's language, and leaves the other out. A project
in another language takes the English labels. Before the baseline, and on the
story track, the file does not exist.

- Each change request starts with a heading `### CR-nnn <short title>`. IDs
  run `CR-001`, `CR-002`, … in every document language; a rejected change
  request keeps its ID, and no ID is reused. A new one goes at the end.
- Each field is one line, `- <label>: <value>`, with the labels of one
  variant, in the order shown.
- `Betroffen` / `Affected` lists each affected requirement or assumption ID on
  its own indented line, `  - `, with what happens to it.
- The new wording lives in the entries of `pflichtenheft.md`, never here; each
  changed entry names the change request in its source.
- Dates are written `YYYY-MM-DD`.

## German

```markdown
# Änderungsanträge: <Projektname>

Änderungen an pflichtenheft.md nach der Baseline, die README.md festhält.

### CR-001 <Kurztitel>

- Ursache: <warum die Änderung nötig ist: Kundenwunsch, neue Vorschrift, Fehler im Pflichtenheft, Notfalländerung am Code>
- Quelle: <Besprechung, Datum, Zeitmarke | Person | Dokument | Commit>
- Änderung: <was sich ändert, in ein bis zwei Sätzen>
- Betroffen:
  - REQ-…: geändert | neu | entfällt
  - REQ-…: hängt ab von REQ-…; geprüft, bleibt
  - A-…: REQ-… hängt davon ab; gilt weiter
- Aufwand: <Personentage und Preis | kein Mehraufwand>, geschätzt von <Name>
- Entscheidung: offen | angenommen (<Name>, <Datum>) | abgelehnt (<Name>, <Datum>)
```

## English

```markdown
# Change requests: <project name>

Changes to pflichtenheft.md after the baseline that README.md records.

### CR-001 <short title>

- Cause: <why the change is needed: client request, new regulation, defect in the Pflichtenheft, emergency code change>
- Source: <meeting, date, timestamp | person | document | commit>
- Change: <what changes, in one or two sentences>
- Affected:
  - REQ-…: changed | new | dropped
  - REQ-…: depends on REQ-…; checked, stays
  - A-…: REQ-… depends on it; still holds
- Effort: <person-days and price | no extra effort>, estimated by <name>
- Decision: open | accepted (<name>, <date>) | rejected (<name>, <date>)
```
