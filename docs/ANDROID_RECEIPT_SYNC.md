# Android receipt scanning and income/expense synchronization

## Server contract verified against the current API

| Operation | Endpoint | Contract |
|---|---|---|
| Sign in | `POST /api/auth/login` | JSON username/password; returns a 30-day bearer access token and user |
| Upload original | `POST /api/documents` | Multipart `file` plus `document_type=receipt`; accepts PDF/PNG/JPEG/WEBP up to 25 MiB; returns duplicate flag and document |
| OCR result | `GET /api/documents/{id}/ocr` | Returns status, extracted text and low-confidence field candidates; human review required |
| List documents | `GET /api/documents` | Server document metadata |
| List expenses | `GET /api/expenses` | Server expense records |
| List invoices | `GET /api/invoices` | Invoice records with customer name; Android caches issued/part-paid/paid records as income |
| Create reviewed expense | `POST /api/expenses` | JSON with supplier_name, description, category, expense_date, net_cents, vat_cents, gross_cents, payment_method, document_id and client_id |

The backend OCR path is server-side Tesseract configured with Dutch and English language packs. PDFs first use embedded text extraction; scanned PDFs fall back to rasterization and Tesseract. Images are sent directly to Tesseract. The candidate extractor marks confidence as low and review_required as true.

## Android flow

- Camera capture uses Android's camera activity and a FileProvider URI; document picker and ACTION_SEND imports support PDF/JPEG/PNG/WEBP.
- Each imported file is copied into app-private storage and recorded in Room before upload. If an image exceeds the server's size/pixel limits, a reduced JPEG upload copy is created while the full local original is retained for review.
- The Room outbox uses explicit states: PENDING_UPLOAD, OCR_PENDING, OCR_READY, EXPENSE_PENDING and COMPLETE.
- WorkManager requires network connectivity, retries transient failures and also runs a six-hour periodic refresh.
- The upload endpoint's SHA-256 duplicate detection prevents duplicate source-document rows.
- The expense endpoint now accepts a nullable client_id with a unique database index. The app uses its stable local receipt UUID as client_id. This makes expense retries idempotent even if the server committed a request but the Android client lost the response.
- The review form requires a human to confirm or correct the supplier, date, category, gross total, VAT and payment method. Net is calculated as gross minus VAT and validated before the expense is queued.
- Server documents, expenses and issued invoices are cached in Room and shown on the Income & expenses page.

## Database migration

Schema version is advanced to 4. Existing expense rows are preserved; the migration adds nullable `client_id` and creates a partial unique index for non-null values. Existing expenses do not receive fabricated client IDs.

## Scope boundary

The current API does not expose a general incremental synchronization feed, per-record revision numbers, deletion tombstones or conflict-resolution protocol. The Android implementation therefore synchronizes the receipt/document and income/expense slice only. Do not extend the same last-write-wins approach to customers, vehicles, jobs, inventory or invoices until server-side revisions and conflict behavior are specified.
