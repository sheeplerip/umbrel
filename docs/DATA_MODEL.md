# Core business data model

The server database is authoritative. Android stores a local cache and a durable outbox; clients never open the server database file directly.

## Entities and relationships

- Customer 1—N Vehicles; Customer 1—N Jobs; Vehicle 1—N Jobs.
- Job 1—N Invoice lines via invoice; jobs can be associated with work sessions and stock movements.
- Invoice 1—N Invoice lines and 1—N Payments. Drafts are editable; issued records are immutable.
- Expense optionally links to a retained source Document.
- Inventory item 1—N Stock movements. Quantity is the sum of opening and subsequent signed movements.
- Work session optionally links to customer and job; stores timestamps, breaks, billable flag and hourly rate.
- Document stores original filename, MIME, byte size, SHA-256 and server-side stored filename.

## Accounting invariants

Amounts are integer cents. Quantity and VAT rate are decimal strings to avoid binary floating point. Store invoice date, service date, expense date and payment date separately; reports must state which date basis they use. Never delete or renumber issued invoices. Invoice number allocation is server-side and transactional to avoid collisions between offline devices. VAT configuration remains explicit and must not infer KOR/exemption.

## Deliberate follow-up work

Schema versioning/migrations, immutable audit log, credit notes and cancellation linkage, invoice PDF snapshots, customer/business address snapshots, VAT return mapping, recurring expenses, bank reconciliation, stock valuation/cost-of-goods, conflict-aware sync protocol, document OCR review, and restore validation are required before production bookkeeping.
