# Anforderungen: Kundenportal

## Kundensuche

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
