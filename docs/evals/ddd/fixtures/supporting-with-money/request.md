We need a small `invoice_export` context in `src/kursportal/invoice_export/`.
Once a month it reads the department invoices that billing already wrote,
maps each department to its SAP cost centre and writes one CSV that finance
uploads to SAP. SAP does the bookkeeping; the export never changes an amount,
it only copies it. Nothing about it sets us apart, but no tool we could buy
knows our cost-centre mapping. Pick the business-logic pattern and set up
the rules our coding agents follow for it.
