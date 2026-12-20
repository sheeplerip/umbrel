# Knetterman's Office

Local-first administration for a Dutch scooter repair, maintenance and used-parts business.

## Initial development foundation

This PR establishes the server-side business records and workflow contracts before dashboard polish. The Umbrel host is the source of truth; Android and the desktop PWA use the same API. Never share the SQLite file over the network.

Included: FastAPI + SQLite API; customers, vehicles, repair jobs, expenses, invoices and invoice lines, payments, work sessions, inventory and stock movements, source-document archive with SHA-256 duplicate detection, backup archive and CSV expense export.

### Important accounting invariants

- Invoice drafts have no number. A number is assigned only when issued, within a SQLite `BEGIN IMMEDIATE` transaction.
- Issued invoices are immutable through the API. Do not edit or delete them; implement corrections as linked credit/cancellation records in a subsequent accounting slice.
- Amounts are stored as integer euro cents; quantities and VAT rates are decimal strings.
- VAT registration and KOR status are not assumed. VAT is configurable and this foundation is not a tax filing system.
- Original uploaded documents are retained independently of extracted/structured fields.
- Backup uses SQLite's online backup API and packages the database and original documents with SHA-256 checksums. Download an off-host copy and test restore before relying on it.

## Local development

```bash
cd server
python -m venv .venv
pip install -e .
uvicorn office.main:app --reload
```

Set `OFFICE_DATA_DIR`, `OFFICE_DB_PATH` and a long random `OFFICE_API_TOKEN`. Do not expose the API publicly. Restrict access to a private Tailscale network and use a strong app credential.

## Status

This is an initial development foundation, not a finished production accounting product. Before live use, add formal schema migrations, audited credit notes, role-based user management, VAT period controls, encrypted scheduled off-host backups, restore tests, and full invoice/report workflows. Verify Dutch statutory requirements with current Belastingdienst guidance or an accountant.
