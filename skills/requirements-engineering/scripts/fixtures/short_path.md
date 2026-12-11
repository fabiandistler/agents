# Requirements: export button

The CSV export of the invoice list, confirmed by the product owner.

Path: short

### REQ-001 Export the invoice list as CSV

- Statement: As an accountant, I want to export the filtered invoice list as a CSV file, so that I can reconcile it in a spreadsheet.
- Acceptance: Given a list filtered to 12 invoices, when I click "Export CSV", then the downloaded file holds a header row and 12 invoice rows.
- Source: Sam Ortiz (product owner), chat, 2026-12-10
- Status: confirmed (Sam Ortiz, 2026-12-10)

### REQ-002 Name the export file

- Statement: As an accountant, I want the export file named after the filter date, so that I can tell exports apart.
- Acceptance: Given the filter date 2026-12-10, when I export, then the file is named invoices-2026-12-10.csv.
- Status: proposed
