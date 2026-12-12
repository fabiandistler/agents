# Requirements: invoice list

The invoice list of the accounts payable team; Kim Weber confirms them.

## Invoice list

### REQ-001 Sort open invoices by due date

- Kind: functional
- Statement: As an accounts payable clerk, I want the open invoices sorted by due date, so that I pay the most urgent first.
- Acceptance: Given three open invoices due on 2026-12-20, 2026-12-15 and 2026-12-31, when I open the list, then it shows them in the order 2026-12-15, 2026-12-20, 2026-12-31.
- Rationale: Late payments cost a fee.
- Source: Kim Weber, email, 2026-12-05
- Status: proposed
- Priority: Must

### REQ-002 Filter by supplier

- Kind: functional
- Statement: As an accounts payable clerk, I want to filter the list by supplier, so that I can answer a supplier's call.
- Acceptance: Given invoices from the suppliers Nordbau and Lindqvist, when I filter by Nordbau, then the list shows only the Nordbau invoices.
- Rationale: Suppliers call to ask about their open invoices.
- Source: Kim Weber, email, 2026-12-05
- Status: proposed
- Priority: Should
- Depends on: A-001

### REQ-003 Load the list within two seconds

- Kind: quality (performance efficiency)
- Statement: The invoice list shall show 500 open invoices within 2 seconds of the request.
- Acceptance: Given 500 open invoices, when I open the list, then all 500 rows are shown within 2 seconds.
- Rationale: The clerks open the list many times a day.
- Source: Kim Weber, email, 2026-12-05
- Status: proposed
- Priority: Should
