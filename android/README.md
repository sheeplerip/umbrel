# Knetterman's Office — standalone expense scanner 0.5.0

JDK 17 · Android SDK 35 · AGP 8.9.3 · Gradle 8.11.1 · Kotlin 2.0.21.
Open the android directory in Android Studio.

## Workflow
1. Start a session.
2. Photograph as many receipts as required. Review/save each receipt, then capture the next.
3. Import images or PDFs as needed (PDF scanning supports up to 10 pages).
4. Finish the session and export an Excel workbook (.xlsx) or CSV.
5. Expenses are sorted by transaction date; undated records follow dated entries.

## Extraction
On-device ML Kit OCR extracts text. The offline parser proposes supplier, date, subtotal, VAT, total, currency, payment method and expense category. It recognizes Dutch and English total labels and EU/US decimal conventions, and flags missing or inconsistent amounts. Supplier/category corrections are remembered locally. The workbook contains an Expenses sheet and Category summary sheet.

## Privacy
No login, network permission, cloud OCR or Umbrel dependency. Original scans are stored in app-private files/receipts/ and readable JSON Lines records in files/receipts.txt. Verify OCR results against the original receipt. This is a test build, not certified bookkeeping software.
