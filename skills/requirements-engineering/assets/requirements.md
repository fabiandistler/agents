# Requirements file template

On the story track, the requirements-engineering skill creates
`docs/requirements/requirements.md` from the variant below that matches the
project's language, and leaves the other out. A project in another language
takes the English labels. The shape is fixed, because the Review mode's
checker reads the file line by line:

- Each entry starts with a heading `### <ID> <short title>`. IDs run
  `REQ-001`, `REQ-002`, …; a rejected entry keeps its ID, and no ID is reused.
- Each field is one line, `- <label>: <value>`, with the labels of one
  variant, in the order shown.
- `Hängt ab von` / `Depends on` appears only when the entry rests on another
  requirement or an assumption (`A-001` in the README).
- A further acceptance scenario goes on its own indented line, `  - `, right
  below the acceptance field.
- Dates are written `YYYY-MM-DD`.
- On the short path, a line `Weg: kurz` / `Path: short` follows the title
  sentence, and each entry needs only the statement, acceptance, source and
  status fields; the others may stay out.

## German

```markdown
# Anforderungen: <Projektname>

<Ein Satz: welches System diese Anforderungen beschreiben und wer sie bestätigt.>

## <Funktionsbereich oder Epic>

### REQ-001 <Kurztitel>

- Art: funktional | Qualität (<Merkmal nach ISO/IEC 25010>) | Randbedingung
- Anforderung: <User Story, oder EARS-Satz mit „muss“ oder „sollte“>
- Akzeptanz: Gegeben sei <Ausgangslage>, wenn <Ereignis>, dann <beobachtbares Ergebnis>.
  - Gegeben sei <Ausgangslage>, wenn <Ereignis>, dann <beobachtbares Ergebnis>.
- Begründung: <warum der Stakeholder das braucht>
- Quelle: <Besprechung, Datum, Zeitmarke | Person | Dokument>
- Status: vorgeschlagen | bestätigt (<Name>, <Datum>) | verworfen
- Priorität: Must | Should | Could | Won't
- Hängt ab von: REQ-…, A-…
```

## English

```markdown
# Requirements: <project name>

<One sentence: which system these requirements describe and who confirms them.>

## <Feature area or epic>

### REQ-001 <short title>

- Kind: functional | quality (<ISO/IEC 25010 characteristic>) | constraint
- Statement: <user story, or EARS sentence with "shall" or "should">
- Acceptance: Given <context>, when <event>, then <observable outcome>.
  - Given <context>, when <event>, then <observable outcome>.
- Rationale: <why the stakeholder needs it>
- Source: <meeting, date, timestamp | person | document>
- Status: proposed | confirmed (<name>, <date>) | rejected
- Priority: Must | Should | Could | Won't
- Depends on: REQ-…, A-…
```
