# User Stories: Epic REQ-005 Kundensuche

### REQ-005.1 Kunden über die Kundennummer finden

- Art: funktional
- Anforderung: Als Sachbearbeiter im Innendienst möchte ich einen Kunden über seine Kundennummer finden, damit ich Rückfragen am Telefon sofort beantworten kann.
- Akzeptanz: Gegeben sei der Kunde 4711 im ERP, wenn ich 4711 in die Suche eingebe, dann zeigt die Trefferliste genau diesen Kunden.
- Begründung: Der Innendienst sucht heute über den Namen und verliert bei gleichen Namen Zeit.
- Quelle: Refinement Sprint 3, 2026-12-08, 00:14:30
- Status: bestätigt (Kim Weber, 2026-12-09)
- Priorität: Must

### REQ-005.2 Trefferliste nach Kundennummer sortieren

- Art: funktional
- Anforderung: Als Sachbearbeiter im Innendienst möchte ich die Trefferliste nach Kundennummer sortieren, damit ich einen Kunden in einer langen Liste finde.
- Akzeptanz: Gegeben seien die Kunden 4712 und 4711 in der Trefferliste, wenn ich nach Kundennummer sortiere, dann steht 4711 oben.
- Begründung: Bei Suchen nach einem Teil der Nummer zeigt die Liste viele Treffer.
- Quelle: Kim Weber (Product Owner), Refinement Sprint 3, 2026-12-08
- Status: vorgeschlagen
- Priorität: Should
- Hängt ab von: REQ-005.1
