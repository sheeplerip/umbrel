# Knetterman's Office baseline

This branch introduces a server-owned SQLite schema and API foundation for customers, scooters, maintenance, repair jobs, suppliers, expenses, recurring costs, invoices, invoice lines, credit notes, payments, inventory, immutable stock movements, work sessions and breaks, calendar events, documents, settings, users/sessions and audit events.

Accounting amounts are stored as integer euro cents. VAT is configurable; no KOR or exemption status is assumed. Invoice numbers are assigned centrally at issue time. Issued invoice content and lines are protected by database triggers. Payments are capped at the outstanding balance. Stock quantity is changed by append-only stock movements. Date bases for invoice issue, service, due, expense and payment remain distinct.

This is a broad first schema/API baseline, not a certified Dutch accounting package. The browser dashboard lists records and summary metrics. Guided create/edit forms, complete OCR, invoice PDF rendering, credit-note/reversal flows, bank reconciliation, automated reminders, encrypted off-device backups and restore verification, full export/import, full password-based user management and Android sync still need implementation and tests. Do not enter real accounting records until these are complete and independently tested.
