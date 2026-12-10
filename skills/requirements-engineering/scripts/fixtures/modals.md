### REQ-001 Kunden sperren

- Art: funktional
- Anforderung: Wenn die Buchhaltung einen Kunden sperrt, muss das Kundenportal neue Aufträge ablehnen und muss es die Buchhaltung benachrichtigen.
- Akzeptanz: Gegeben sei der gesperrte Kunde 4711, wenn ein Auftrag für 4711 eingeht, dann lehnt das Portal ihn ab.
- Begründung: Gesperrte Kunden zahlen nicht.
- Quelle: Kim Weber (Teamleitung Innendienst)
- Status: vorgeschlagen
- Priorität: Must

### REQ-002 Export orders

- Kind: functional
- Statement: When a clerk exports the orders, the portal shall write a CSV file and shall mail it to the clerk.
- Acceptance: Given order 815, when the clerk exports the orders, then the CSV file lists order 815.
- Rationale: Accounting imports the CSV file.
- Source: Kim Weber (head of sales office)
- Status: proposed
- Priority: Should
