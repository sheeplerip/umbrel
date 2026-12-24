package nl.knetterman.office.sync

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import nl.knetterman.office.data.OfficeDatabase
import nl.knetterman.office.data.FinancialRecord
import nl.knetterman.office.data.ReceiptRecord
import nl.knetterman.office.network.OfficeApi
import nl.knetterman.office.security.SecureSessionStore
import org.json.JSONObject
import java.io.File
import java.util.concurrent.TimeUnit

class OfficeSyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val session = SecureSessionStore(applicationContext)
        val baseUrl = session.serverUrl()
        val token = session.token()
        if (baseUrl.isBlank() || token.isNullOrBlank()) return Result.success()

        val dao = OfficeDatabase.get(applicationContext).receipts()
        val api = OfficeApi(baseUrl, token)
        return try {
            for (initial in dao.pending()) {
                var receipt = initial
                if (receipt.remoteId == null) {
                    val file = File(receipt.uploadPath ?: receipt.localPath)
                    if (!file.isFile) throw IllegalStateException("Local receipt file is missing: " + receipt.fileName)
                    val uploaded = api.uploadDocument(file, receipt.mimeType, "receipt", receipt.fileName)
                    val document = uploaded.optJSONObject("document") ?: throw IllegalStateException("Server did not return a document")
                    val uploadedId = document.getString("id")
                    val existing = dao.byRemoteId(uploadedId)
                    if (existing != null && existing.localId != receipt.localId) {
                        val merged = if (existing.expensePayload == null && receipt.expensePayload != null && existing.syncState != "COMPLETE") {
                            existing.copy(expensePayload = receipt.expensePayload, syncState = "EXPENSE_PENDING")
                        } else existing
                        dao.upsert(merged)
                        dao.deleteByLocalId(receipt.localId)
                        File(receipt.localPath).delete()
                        receipt.uploadPath?.let { if (it != receipt.localPath) File(it).delete() }
                        receipt = merged
                    } else {
                        dao.markUploaded(receipt.localId, uploadedId)
                        receipt.uploadPath?.let { if (it != receipt.localPath) File(it).delete() }
                        receipt = dao.byLocalId(receipt.localId) ?: receipt
                    }
                }

                if (receipt.syncState == "OCR_PENDING") {
                    val result = api.documentOcr(receipt.remoteId!!)
                    val extraction = result.optJSONObject("extraction") ?: JSONObject()
                    val fields = extraction.optJSONObject("fields") ?: JSONObject()
                    dao.saveOcr(
                        receipt.localId,
                        result.optString("status", "unavailable"),
                        extraction.optString("text", ""),
                        fields.optString("supplier_candidate", ""),
                        fields.optString("date_candidate", ""),
                        fields.optString("total_candidate", ""),
                        fields.optString("vat_candidate", "")
                    )
                    receipt = dao.byLocalId(receipt.localId) ?: receipt
                }

                receipt = dao.byLocalId(receipt.localId) ?: receipt
                if (receipt.syncState == "EXPENSE_PENDING" && receipt.expensePayload != null) {
                    val payload = JSONObject(receipt.expensePayload)
                        .put("document_id", receipt.remoteId)
                        .put("client_id", receipt.localId)
                    api.createExpense(payload)
                    receipt = receipt.copy(syncState = "COMPLETE", lastError = null, expensePayload = null)
                    dao.upsert(receipt)
                }
            }

            // Refresh the server document index so documents uploaded from the web dashboard
            // also appear in the Android archive. Original files remain on the server.
            val remoteDocs = api.documents()
            for (i in 0 until remoteDocs.length()) {
                val remote = remoteDocs.getJSONObject(i)
                val remoteId = remote.optString("id")
                if (remoteId.isBlank()) continue
                val documentType = remote.optString("document_type", "other")
                if (documentType !in setOf("receipt", "supplier_invoice")) continue
                if (dao.byRemoteId(remoteId) == null) {
                    val originalName = remote.optString("original_name", "receipt-" + remoteId)
                    val mimeType = remote.optString("mime_type", "application/octet-stream")
                    val extension = when (mimeType.lowercase()) {
                        "application/pdf" -> ".pdf"
                        "image/png" -> ".png"
                        "image/webp" -> ".webp"
                        else -> ".jpg"
                    }
                    val localFile = File(applicationContext.filesDir, "receipts/server-" + remoteId + extension)
                    api.downloadDocument(remoteId, localFile)
                    val ocr = api.documentOcr(remoteId)
                    val extraction = ocr.optJSONObject("extraction") ?: JSONObject()
                    val fields = extraction.optJSONObject("fields") ?: JSONObject()
                    dao.upsert(
                        ReceiptRecord(
                            localId = "server-" + remoteId,
                            remoteId = remoteId,
                            fileName = originalName,
                            localPath = localFile.absolutePath,
                            mimeType = mimeType,
                            createdAt = remote.optString("created_at", ""),
                            syncState = "SERVER_DOCUMENT",
                            ocrStatus = ocr.optString("status", remote.optString("ocr_status", "")),
                            ocrText = extraction.optString("text", ""),
                            supplierCandidate = fields.optString("supplier_candidate", ""),
                            dateCandidate = fields.optString("date_candidate", ""),
                            totalCandidate = fields.optString("total_candidate", ""),
                            vatCandidate = fields.optString("vat_candidate", ""),
                            lastError = null
                        )
                    )
                }
            }
            val financialDao = OfficeDatabase.get(applicationContext).financials()
            val remoteExpenses = api.expenses()
            for (i in 0 until remoteExpenses.length()) {
                val item = remoteExpenses.getJSONObject(i)
                val id = item.optString("id")
                if (id.isBlank()) continue
                financialDao.upsert(
                    FinancialRecord(
                        localId = "expense-" + id,
                        remoteId = id,
                        kind = "expense",
                        title = item.optString("description", "Expense"),
                        amountCents = item.optInt("gross_cents"),
                        recordDate = item.optString("expense_date", ""),
                        counterparty = item.optString("supplier_name", ""),
                        status = item.optString("payment_status", "paid")
                    )
                )
            }
            val remoteInvoices = api.invoices()
            for (i in 0 until remoteInvoices.length()) {
                val item = remoteInvoices.getJSONObject(i)
                val id = item.optString("id")
                val status = item.optString("status")
                if (id.isBlank() || status == "draft") continue
                financialDao.upsert(
                    FinancialRecord(
                        localId = "invoice-" + id,
                        remoteId = id,
                        kind = "income",
                        title = "Invoice " + item.optString("number", id.take(8)),
                        amountCents = item.optInt("gross_cents"),
                        recordDate = item.optString("issue_date", item.optString("created_at", "")),
                        counterparty = item.optString("customer_name", ""),
                        status = status
                    )
                )
            }

            Result.success()
        } catch (e: Exception) {
            // Keep the durable outbox entry unchanged. WorkManager retries when connected.
            val message = e.message ?: e.javaClass.simpleName
            for (receipt in dao.pending()) dao.upsert(receipt.copy(lastError = message.take(240)))
            if (runAttemptCount < 8) Result.retry() else Result.failure()
        }
    }
}

object OfficeSync {
    private val connected = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

    fun enqueue(context: Context) {
        val request = OneTimeWorkRequestBuilder<OfficeSyncWorker>().setConstraints(connected).build()
        WorkManager.getInstance(context).enqueueUniqueWork("office-receipt-sync", ExistingWorkPolicy.APPEND_OR_REPLACE, request)
    }

    fun schedulePeriodic(context: Context) {
        val request = PeriodicWorkRequestBuilder<OfficeSyncWorker>(6, TimeUnit.HOURS)
            .setConstraints(connected)
            .build()
        WorkManager.getInstance(context).enqueueUniquePeriodicWork(
            "office-periodic-sync", ExistingPeriodicWorkPolicy.KEEP, request
        )
    }
}
