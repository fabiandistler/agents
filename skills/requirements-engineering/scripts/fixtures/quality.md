### REQ-001 Antwortzeit der Kundensuche

- Art: Qualität (Performance efficiency: time behaviour)
- Anforderung: Wenn ein Sachbearbeiter nach einer Kundennummer sucht, muss das Kundenportal die Trefferliste ohne spürbare Wartezeit anzeigen.
- Akzeptanz: Gegeben sei der Betrieb am Montagmorgen, wenn Sachbearbeiter suchen, dann warten sie nicht auf die Trefferliste.
- Begründung: Die Suche läuft während des Telefonats.
- Quelle: Kim Weber (Teamleitung Innendienst)
- Status: vorgeschlagen
- Priorität: Must

### REQ-002 Kundendaten aus dem ERP

- Art: Randbedingung
- Anforderung: Das Kundenportal muss die Kundendaten über die REST-Schnittstelle des ERP lesen.
- Akzeptanz: Gegeben sei der Schnittstellentest der IT, wenn er gegen das Kundenportal läuft, dann besteht er.
- Begründung: Die IT-Richtlinie erlaubt keinen direkten Zugriff auf die ERP-Datenbank.
- Quelle: IT-Richtlinie Schnittstellen
- Status: vorgeschlagen
- Priorität: Must

### REQ-003 Accessible customer search

- Kind: quality (Interaction capability: inclusivity)
- Statement: The customer portal shall design the customer search after DIN EN ISO 9241-110 and § 3 BITV.
- Acceptance: Given REQ-002 and CR-001 are met and A-001 holds, when the audit of 2026-12-01 checks the search against ISO 9241 guidance, then the auditor finds no deviation.
- Rationale: Some clerks use a screen reader.
- Source: Kim Weber (head of sales office)
- Status: proposed
- Priority: Must
