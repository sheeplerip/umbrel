# Security and backup notes

- Keep the service private behind Tailscale; do not port-forward it publicly.
- Set a long random OFFICE_API_TOKEN. This initial bearer token is a single shared gate, not multi-user auth.
- Store persistent data in the Umbrel app data directory.
- Uploaded originals are content-hashed and stored outside the database.
- Backup calls SQLite's online backup API, then archives the database and originals with a SHA-256 manifest.
- Download backups to another device/location. A backup only on the same host is not disaster recovery.
- Test restore into an isolated directory before live use.
- No encryption-at-rest or automated off-host backup is included in this initial slice; do not represent it as complete.
