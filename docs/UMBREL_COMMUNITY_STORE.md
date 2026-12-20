# Umbrel Community Store deployment notes

## Store identity
- Store ID: `knetterman`
- Display name: `Knetterman App Store`
- App ID: `knetterman-office`

The app directory name and the `id` in `umbrel-app.yml` must match, and the app ID must begin with the store ID plus a hyphen.

## First deployment checklist
1. Wait for the GitHub Actions container publish workflow to complete successfully.
2. Open the repository's Packages section and make `knettermans-office` public. Umbrel cannot pull a private GHCR package anonymously.
3. Confirm that `ghcr.io/sheeplerip/knettermans-office:0.1.0` exists.
4. Add `https://github.com/sheeplerip/umbrel` as a Community App Store in umbrelOS.
5. Refresh the store and check that Knetterman's Office appears.
6. Install only as a development preview. Do not enter live business data.
7. Confirm the app opens through Umbrel's app proxy and that its persistent data directory survives restart/reinstall testing.

## Security note
The packaged entry point refuses to start if `OFFICE_API_TOKEN` is empty. Compose supplies the Umbrel-provided `APP_PASSWORD` as this token. This is only a single shared API gate; it is not the final multi-user login/session design. Keep access private and do not expose the API through router port forwarding or Tailscale Funnel.

## Current limitations
The current API foundation has known SQL placeholder-count defects in the expense and work-session write paths and has not passed functional tests. This is why the listing is explicitly labelled as a development preview. Fix and test those defects before any live data is entered.
