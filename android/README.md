# Knetterman's Office — standalone Android receipt scanner

This Android app is intentionally independent from the Umbrel server.

## Build
- JDK 17
- Android SDK Platform 35
- Android Gradle Plugin 8.9.3
- Gradle 8.11.1
- Kotlin 2.0.21

Open this `android` directory in Android Studio and run the app.

## Receipt workflow
1. Open Income & expenses.
2. Take a receipt photo or import an image/PDF (also accepts Android shares).
3. On-device ML Kit text recognition extracts text without uploading anything. For PDFs, up to 10 pages are rendered and scanned.
4. Review the extracted text and manually verify/edit supplier, date, total, VAT, category, payment method and notes.
5. Save. The original scan remains in the app-private `files/receipts/` directory and the record is stored as one readable JSON record per line in `files/receipts.txt`.

There is no sign-in, pairing, token, network permission, server API, Umbrel dependency, Room database or background sync. Receipt data remains on this device. OCR is a helper only: verify all values before relying on them. This is a development/testing build, not certified bookkeeping software.
