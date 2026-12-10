### REQ-001 Find a customer by number

- Kind: functional
- Statement: As a sales clerk, I want to find a customer by number, so that I can answer calls at once.
- Acceptance: Given customer 4711 in the ERP, when I search for 4711, then the result list shows that customer.
- Rationale: Searching by name loses time when names repeat.
- Source: Kim Weber (head of sales office)
- Status: confirmed (Kim Weber)
- Priority: Must

### REQ-002 Show the customer's open orders

- Kind: functional
- Statement: As a sales clerk, I want to see a customer's open orders, so that I can answer delivery questions.
- Acceptance: Given customer 4711 with order 815 open, when I open customer 4711, then the page lists order 815.
- Rationale: Most calls ask about a delivery date.
- Source: Kim Weber (head of sales office)
- Status: Confirmed (2026-12-09)
- Priority: Should
- Depends on: REQ-001
