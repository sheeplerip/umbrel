# Knetterman's Office

Knetterman's Office is a private administration project for a Dutch scooter repair, maintenance and used-parts business.

## Umbrel Community App Store

This repository is structured as the **Knetterman App Store**. Add this repository in umbrelOS under **Settings → App Stores → Add repository**:

`https://github.com/sheeplerip/umbrel`

The app ID is `knetterman-office`. Its Umbrel listing and Compose deployment are in `knetterman-office/`.

### Container publishing

GitHub Actions builds the server image from `server/Dockerfile` and publishes it to GitHub Container Registry (GHCR) when `main` changes. The first published package may be private by default. Before installing on Umbrel, open the package settings for `knettermans-office` in GitHub and set package visibility to **Public**, so the Umbrel host can pull it without GitHub credentials.

The app manifest currently points to `ghcr.io/sheeplerip/knettermans-office:0.1.6`.

## Important: development preview only

The Community Store packaging is an installation/deployment milestone, **not a declaration that the business software is production-ready**. Do not enter real invoices, receipts, customer records or other live business data yet.

The current API foundation still needs database/transaction fixes, automated functional tests, complete schema migration coverage, full authentication and user management, invoice PDF snapshots, Dutch VAT/accounting validation, secure backup and tested restore, and broader Android/desktop synchronization. The Android client now has an initial connected income/expense workflow: receipt capture, server-side OCR review, a durable offline receipt outbox, and synchronization of expenses and issued invoices. Broader synchronization for the other business modules is still outstanding.

## Architecture direction

- Umbrel server is the authoritative data store and API.
- Android and desktop browser clients communicate with the API; they never share or open the SQLite database file directly.
- Remote access is intended to remain private through Tailscale. Do not port-forward the service to the public internet.
- Original documents must remain available alongside reviewed structured data.
- Issued invoice numbers are allocated server-side; issued invoices must not be edited or renumbered.

## Development

Server:
```bash
cd server
python -m venv .venv
# Activate the virtual environment, then:
pip install -e .
OFFICE_API_TOKEN="use-a-long-random-secret" uvicorn office.web:app --reload
```

Validate store packaging:
```bash
python -m pip install pyyaml
python scripts/validate_umbrel_store.py
```

See `docs/DATA_MODEL.md` and `docs/SECURITY_AND_BACKUPS.md` for current design constraints and outstanding work.
