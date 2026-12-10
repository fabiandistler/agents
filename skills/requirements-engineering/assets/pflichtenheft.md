# Pflichtenheft template

On the Pflichtenheft track, the requirements-engineering skill creates
`docs/requirements/pflichtenheft.md` from the variant below that matches the
project's language, and leaves the other out. A project in another language
takes the English headings. This file holds every requirement entry of the
project; there is no `requirements.md` on this track. What each chapter holds,
and why, is in `references/pflichtenheft.md`.

- Entries keep the shape and labels of `assets/requirements.md`, with a
  level-4 heading `#### REQ-001 <short title>`. IDs run across the whole
  document, so moving an entry to another chapter keeps its ID.
- Assumptions are list items `- A-001 …` in chapter 5.1; the checker resolves
  `Hängt ab von` / `Depends on` against them.

## German

```markdown
# Pflichtenheft: <Projektname>

Auftraggeber: <Name>. Auftragnehmer: <Name>. Vertrag: <Art und Datum>.

## 1 Einleitung

### 1.1 Zweck

<Wozu dieses Pflichtenheft dient und wer es liest.>

### 1.2 Umfang

<Das System, was es leistet und was nicht, der Nutzen; bei Lieferung in Stufen, welche Stufe was liefert.>

### 1.3 Produktüberblick

#### 1.3.1 Produktumfeld

#### 1.3.2 Produktfunktionen

<Je Funktionsbereich ein Satz mit seinen REQ-IDs.>

#### 1.3.3 Nutzergruppen

#### 1.3.4 Einschränkungen

<Die REQ-IDs der Randbedingungen aus Kapitel 3.>

### 1.4 Begriffe

Die Fachbegriffe stehen in `GLOSSARY.md`, das zu diesem Pflichtenheft gehört.

## 2 Referenzen

- <Lastenheft, Version, Datum>

## 3 Anforderungen

### 3.1 Schnittstellen

#### REQ-001 <Kurztitel>

<Felder wie in requirements.md>

### 3.2 Funktionen

### 3.3 Benutzbarkeit

### 3.4 Leistung

### 3.5 Daten

### 3.6 Entwurfsrandbedingungen

### 3.7 Normen und Vorschriften

### 3.8 Weitere Qualitätsmerkmale

## 4 Verifikation

<Ablauf der Abnahme: Testumgebung, Testdaten, Beteiligte, Protokoll der Befunde.>

## 5 Anhang

### 5.1 Annahmen und Abhängigkeiten

- A-001 <was als gegeben angenommen wird> (Quelle: <Person, Besprechung mit Datum oder Dokument>)

### 5.2 Abkürzungen

- <Abkürzung>: <Langform>
```

## English

```markdown
# Contractor specification: <project name>

Client: <name>. Contractor: <name>. Contract: <kind and date>.

## 1 Introduction

### 1.1 Purpose

<What this document is for and who reads it.>

### 1.2 Scope

<The system, what it does and does not do, the benefit; for a delivery in stages, which stage delivers what.>

### 1.3 Product overview

#### 1.3.1 Product perspective

#### 1.3.2 Product functions

<One sentence per function area with its REQ IDs.>

#### 1.3.3 User characteristics

#### 1.3.4 Limitations

<The REQ IDs of the constraints in chapter 3.>

### 1.4 Definitions

The domain terms are in `GLOSSARY.md`, which belongs to this specification.

## 2 References

- <Lastenheft or client requirements, version, date>

## 3 Specified requirements

### 3.1 External interfaces

#### REQ-001 <short title>

<Fields as in requirements.md>

### 3.2 Functions

### 3.3 Usability

### 3.4 Performance

### 3.5 Logical database

### 3.6 Design constraints

### 3.7 Standards compliance

### 3.8 Software system attributes

## 4 Verification

<How the acceptance runs: test environment, test data, participants, record of findings.>

## 5 Appendices

### 5.1 Assumptions and dependencies

- A-001 <what is held true> (Source: <person, meeting with date, or document>)

### 5.2 Acronyms and abbreviations

- <acronym>: <expansion>
```
