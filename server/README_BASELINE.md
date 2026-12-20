# Knetterman's Office — Umbrel development baseline

The Umbrel server is the source of truth for business records. The browser interface and future Android app use its authenticated API; the SQLite database is never shared directly over the network.

## First-time account setup

1. Open Knetterman's Office through the Umbrel app proxy.
2. On the first screen, enter the Umbrel app password (the bootstrap credential) and create an owner username and a strong password of at least 12 characters.
3. Sign in with the new owner account. The shared bootstrap credential is rejected by the API after an owner account exists.
4. The owner can create staff and read-only accounts from Users.

Passwords are stored as PBKDF2-SHA256 hashes. API sessions use random bearer tokens stored as hashes, expire after 30 days, and can be revoked by logout, password reset or account deactivation. Ten failed logins for a username within 15 minutes trigger a temporary throttle. Keep the Umbrel app private behind your trusted LAN/Tailscale access; do not expose it directly to the public internet.

## Current workflows

- Customer, scooter, repair job, supplier, expense, recurring-cost, inventory, work-session, calendar and maintenance records have create/list/edit forms.
- Invoice drafts can be created, issued with a server-assigned permanent number, paid and rendered to PDF.
- Receipts and documents accept PDF, PNG, JPEG and WEBP up to 25 MiB. SHA-256 duplicate detection retains originals. PDF text is extracted; scanned PDFs and images use Dutch/English Tesseract OCR when available. Extracted text is always marked for human review; it is not automatically posted to bookkeeping.
- Reports currently include operational period totals, expenses CSV, PDF/TXT summaries, full XLSX and a ZIP archive containing CSV tables and original documents.
- A local backup is created automatically once per UTC day, with 14 local copies retained. Owners can create, download, verify and restore backups. Restore requires explicit confirmation and first creates a safety backup. Each backup has SHA-256 manifest checks and a SQLite integrity check.

## Important limitations before live business use

- Local backups are not encrypted and are not replicated off the Umbrel host. Configure an encrypted off-host copy and test recovery on a separate machine before relying on backups.
- OCR is an assistant only. Check supplier, invoice/receipt number, dates, VAT rates and amounts against the original.
- Invoice PDF templates still need the complete verified legal business identity, VAT configuration, IBAN/payment terms and final Dutch invoice-field review.
- Reports are operational and are not a Dutch tax return or certified accounting statements.
- Bank reconciliation, complete credit-note/refund handling, advanced job costing, conflict-safe Android offline sync and full export re-import remain future work.

Use clearly marked test data only. Do not rely on this preview as the sole statutory bookkeeping system.
