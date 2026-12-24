# Android app

Native Kotlin + Jetpack Compose companion for Knetterman's Office.

## Build

- JDK 17
- Android SDK Platform 35
- Android Gradle Plugin 8.9.3
- Gradle 8.11.1
- Kotlin 2.0.21

Open this directory in Android Studio and allow Gradle sync to finish. The repository currently carries the Gradle wrapper properties; if the wrapper scripts/JAR are absent, use Android Studio's configured Gradle distribution or generate a wrapper with a local Gradle 8.11.1 installation.

## First connected workflow: income, expenses and receipts

1. Open Knetterman's Office in your Umbrel browser and sign in there.
2. Open the account menu and choose **Pair phone**. The web app displays a one-time code that expires after 10 minutes.
3. Enter the Umbrel address and that code in the Android app, then tap **Pair this phone**. The code can be used once only; generate a new one if it expires.
4. Open **Income & expenses**.
5. Choose **Scan receipt** to take a camera photo or select a PDF/JPEG/PNG/WEBP file. The Android share target also accepts shared images and PDFs.
5. The original is copied into app-private storage and added to the Room outbox before any network request. If an image exceeds the server's 25 MiB or 40-megapixel limits, the app creates a reduced JPEG upload copy; the full local original remains available for review.
6. WorkManager uploads it when a network is available. The server validates the file, deduplicates by SHA-256, retains the uploaded document and performs OCR (Dutch and English Tesseract language data).
7. Review the OCR suggestions and the original receipt. Correct supplier, date, category, gross amount, VAT and payment method before saving.
8. The reviewed expense is queued and posted to the server. It is linked to the retained original document.

OCR values are suggestions only. The app does not automatically book an expense based on OCR.

## Synchronization behavior

- Room is the local cache and durable outbox; the Umbrel API/database remains authoritative.
- Receipt capture works offline after the first successful sign-in. Local originals and queued work survive app restarts.
- WorkManager retries uploads and expense submission when connectivity returns. A manual **Sync now** action is available; a connected periodic sync runs every six hours.
- Documents are uploaded using `POST /api/documents` with `document_type=receipt` and multipart field `file`.
- OCR is read from `GET /api/documents/{id}/ocr`.
- Reviewed expenses are created through `POST /api/expenses`.
- The Android-generated `client_id` is a durable idempotency key. The server migration adds a unique nullable `expenses.client_id` column, so retrying after an uncertain network response cannot create a second expense.
- The app refreshes the server document list, expenses and issued invoices into its local cache.

This is the first synchronization slice for the income/expense workflow. It does **not** yet synchronize every business module (customers, scooters, jobs, inventory, calendar, timers, settings, etc.), nor does the current API expose a general change cursor/tombstone protocol for those records. That broader sync needs server revisions/change-feed semantics and conflict rules before it can safely be called complete.

## Session and network security

- The Android app does not ask for or store your Office password. Pairing is authorized from an already signed-in Office web session using a random, single-use code that expires after 10 minutes.
- The resulting 30-day bearer session token is encrypted with AES-GCM using a key held by Android Keystore. Sign out/revoke the session from the app to invalidate it.
- Receipt files are stored in the app-private files directory and shared with camera/viewer apps only through a read-granted FileProvider URI.
- Keep the server private behind Tailscale or another trusted private network. HTTPS is preferred. Cleartext HTTP is enabled for private LAN/Tailscale deployments; do not expose the API or send credentials over the public internet.
- For umbrelOS 2.0 local HTTPS, install your Umbrel's Local HTTPS CA on Android: Umbrel Settings → Advanced settings → Network → HTTPS access → How to use HTTPS → Advanced certificate settings → Android. The app accepts Android user-installed CA certificates so the Umbrel-issued certificate can be validated. Use the Umbrel hostname or local IP with the app port.
- Sign out to clear the locally stored session token.
