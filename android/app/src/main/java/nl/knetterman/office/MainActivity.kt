package nl.knetterman.office

import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Bundle
import android.provider.OpenableColumns
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import nl.knetterman.office.data.OfficeDatabase
import nl.knetterman.office.data.FinancialRecord
import nl.knetterman.office.data.ReceiptRecord
import nl.knetterman.office.network.OfficeApi
import nl.knetterman.office.security.SecureSessionStore
import nl.knetterman.office.sync.OfficeSync
import org.json.JSONObject
import java.io.File
import java.math.BigDecimal
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.UUID

private val Ink = Color(0xFF101820)
private val Panel = Color(0xFF1A2731)
private val Gold = Color(0xFFD7A84C)


class MainActivity : ComponentActivity() {
    private var captureFile: File? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        OfficeSync.schedulePeriodic(this)
        val database = OfficeDatabase.get(this)
        val session = SecureSessionStore(this)
        if (!session.token().isNullOrBlank()) OfficeSync.enqueue(this)
        val shared = sharedUri(intent)
        setContent {
            MaterialTheme(colorScheme = darkColorScheme(primary = Gold, background = Ink, surface = Panel, onPrimary = Ink, onSurface = Color.White)) {
                OfficeApp(this, database, session, shared)
            }
        }
    }

    private fun sharedUri(source: android.content.Intent?): Uri? {
        if (source?.action != android.content.Intent.ACTION_SEND) return null
        return source.getParcelableExtra(android.content.Intent.EXTRA_STREAM)
    }

    fun newCaptureUri(): Uri {
        val directory = File(filesDir, "receipts").apply { mkdirs() }
        captureFile = File(directory, "receipt-" + UUID.randomUUID() + ".jpg")
        return FileProvider.getUriForFile(this, packageName + ".fileprovider", captureFile!!)
    }

    fun capturedFile(): File? = captureFile

    fun prepareImageForUpload(file: File, mimeType: String): Pair<File, String> {
        if (mimeType.lowercase() !in setOf("image/jpeg", "image/jpg", "image/png", "image/webp")) return file to mimeType
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.absolutePath, bounds)
        val pixels = bounds.outWidth.toLong() * bounds.outHeight.toLong()
        if (pixels <= 40_000_000L && file.length() <= 25L * 1024L * 1024L) return file to mimeType
        require(bounds.outWidth > 0 && bounds.outHeight > 0) { "Android could not read this image." }
        var sample = 1
        while ((bounds.outWidth.toLong() / sample) * (bounds.outHeight.toLong() / sample) > 20_000_000L) sample *= 2
        val bitmap = BitmapFactory.decodeFile(file.absolutePath, BitmapFactory.Options().apply { inSampleSize = sample })
            ?: throw IllegalStateException("Android could not prepare this image for upload.")
        val optimized = File(file.parentFile, "scan-" + UUID.randomUUID() + ".jpg")
        try {
            var quality = 88
            do {
                optimized.outputStream().use { output ->
                    check(bitmap.compress(android.graphics.Bitmap.CompressFormat.JPEG, quality, output)) {
                        "Could not compress the receipt image."
                    }
                }
                quality -= 10
            } while (optimized.length() > 25L * 1024L * 1024L && quality >= 68)
            require(optimized.length() <= 25L * 1024L * 1024L) { "This image is too large to upload, even after optimization." }
            return optimized to "image/jpeg"
        } catch (e: Exception) {
            optimized.delete()
            throw e
        } finally { bitmap.recycle() }
    }

    fun openReceipt(filePath: String, mimeType: String) {
        val file = File(filePath)
        require(file.isFile) { "The original receipt is not stored on this device." }
        val uri = FileProvider.getUriForFile(this, packageName + ".fileprovider", file)
        val localMime = when (file.extension.lowercase()) {
            "pdf" -> "application/pdf"
            "png" -> "image/png"
            "webp" -> "image/webp"
            "jpg", "jpeg" -> "image/jpeg"
            else -> mimeType
        }
        val view = android.content.Intent(android.content.Intent.ACTION_VIEW).setDataAndType(uri, localMime)
            .addFlags(android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION)
        startActivity(android.content.Intent.createChooser(view, "Open receipt"))
    }

    fun copyUriToPrivateFile(uri: Uri): Triple<File, String, String> {
        val name = displayName(uri) ?: "receipt-" + UUID.randomUUID()
        val safeName = name.substringAfterLast('/').replace(Regex("[^A-Za-z0-9._-]"), "_").take(100)
        val mime = contentResolver.getType(uri) ?: when {
            safeName.endsWith(".pdf", true) -> "application/pdf"
            safeName.endsWith(".png", true) -> "image/png"
            safeName.endsWith(".webp", true) -> "image/webp"
            else -> "image/jpeg"
        }
        require(mime.lowercase() in setOf("application/pdf", "image/jpeg", "image/jpg", "image/png", "image/webp")) {
            "Only PDF, JPEG, PNG and WEBP receipts are supported."
        }
        val extension = when (mime.lowercase()) {
            "application/pdf" -> ".pdf"
            "image/png" -> ".png"
            "image/webp" -> ".webp"
            "image/jpeg", "image/jpg" -> ".jpg"
            else -> if (safeName.contains(".")) safeName.substringAfterLast('.', "jpg").let { ".$it" } else ".jpg"
        }
        val directory = File(filesDir, "receipts").apply { mkdirs() }
        val displayName = safeName.substringBeforeLast('.', safeName) + extension
        val destination = File(directory, UUID.randomUUID().toString() + extension)
        contentResolver.openInputStream(uri).use { input ->
            requireNotNull(input) { "Android could not open the selected document." }
            destination.outputStream().use { output -> input.copyTo(output) }
        }
        return Triple(destination, mime, displayName)
    }

    private fun displayName(uri: Uri): String? {
        return contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) cursor.getString(0) else null
        }
    }
}

@Composable
private fun OfficeApp(
    activity: MainActivity,
    database: OfficeDatabase,
    session: SecureSessionStore,
    initialSharedUri: Uri?
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val receipts by database.receipts().observeAll().collectAsState(initial = emptyList())
    val financials by database.financials().observeAll().collectAsState(initial = emptyList())
    var loggedIn by remember { mutableStateOf(!session.token().isNullOrBlank()) }
    var page by remember { mutableStateOf("overview") }
    var selectedSection by remember { mutableStateOf("Overview") }
    var selectedReceipt by remember { mutableStateOf<ReceiptRecord?>(null) }
    var showCaptureOptions by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf("") }

    fun addFile(file: File, mime: String, displayName: String = file.name) {
        scope.launch {
            try {
                val prepared = withContext(Dispatchers.IO) { activity.prepareImageForUpload(file, mime) }
                val uploadFile = prepared.first
                if (uploadFile.length() > 25L * 1024L * 1024L) {
                    if (uploadFile != file) uploadFile.delete()
                    message = "This file exceeds the server's 25 MiB upload limit."
                    return@launch
                }
                val uploadName = if (prepared.second != mime) displayName.substringBeforeLast('.', displayName) + ".jpg" else displayName
                val record = ReceiptRecord(
                    localId = UUID.randomUUID().toString(),
                    remoteId = null,
                    fileName = uploadName,
                    localPath = file.absolutePath,
                    uploadPath = uploadFile.absolutePath,
                    mimeType = prepared.second,
                    createdAt = java.time.Instant.now().toString(),
                    syncState = "PENDING_UPLOAD"
                )
                database.receipts().upsert(record)
                OfficeSync.enqueue(context)
                page = "income-expenses"
                message = "Receipt saved on this device. It will upload when a connection is available."
            } catch (e: Exception) {
                message = e.message ?: "Could not prepare receipt for upload."
            }
        }
    }

    LaunchedEffect(initialSharedUri, loggedIn) {
        if (initialSharedUri != null && loggedIn) {
            busy = true
            try {
                val copied = withContext(Dispatchers.IO) { activity.copyUriToPrivateFile(initialSharedUri) }
                addFile(copied.first, copied.second, copied.third)
            } catch (e: Exception) { message = e.message ?: "Could not import shared document." }
            finally { busy = false }
        }
    }

    val cameraLauncher = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { success ->
        if (success) activity.capturedFile()?.let { addFile(it, "image/jpeg") }
        else message = "Camera capture was cancelled."
    }
    val documentLauncher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            scope.launch {
                busy = true
                try {
                    val copied = withContext(Dispatchers.IO) { activity.copyUriToPrivateFile(uri) }
                    addFile(copied.first, copied.second, copied.third)
                } catch (e: Exception) { message = e.message ?: "Could not import file." }
                finally { busy = false }
            }
        }
    }

    if (!loggedIn) {
        LoginScreen(session, onLoggedIn = {
            loggedIn = true
            OfficeSync.enqueue(context)
        })
        return
    }

    Surface(Modifier.fillMaxSize(), color = Ink) {
        Column(Modifier.fillMaxSize().padding(20.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Surface(color = Gold, shape = RoundedCornerShape(12.dp), modifier = Modifier.size(44.dp)) {
                        Box(contentAlignment = Alignment.Center) {
                            Text("KO", color = Ink, fontWeight = FontWeight.Black)
                        }
                    }
                    Column {
                        Text("Knetterman's Office", fontSize = 21.sp, fontWeight = FontWeight.Bold, color = Color.White)
                        Text("BUSINESS ADMINISTRATION", fontSize = 10.sp, color = Gold, letterSpacing = 2.sp)
                    }
                }
                Spacer(Modifier.weight(1f))
                TextButton(onClick = {
                    scope.launch {
                        val token = session.token()
                        if (!token.isNullOrBlank()) {
                            withContext(Dispatchers.IO) {
                                runCatching { OfficeApi(session.serverUrl(), token).logout() }
                            }
                        }
                        session.clearToken()
                        loggedIn = false
                        page = "overview"
                        selectedSection = "Overview"
                    }
                }) { Text("Sign out") }
            }
            Spacer(Modifier.height(28.dp))
            when (page) {
                "income-expenses" -> {
                    if (selectedReceipt != null) {
                        ReceiptReviewScreen(
                            receipt = selectedReceipt!!,
                            onBack = { selectedReceipt = null },
                            onOpenOriginal = { activity.openReceipt(selectedReceipt!!.localPath, selectedReceipt!!.mimeType) },
                            onSave = { updated ->
                                scope.launch {
                                    database.receipts().upsert(updated)
                                    selectedReceipt = null
                                    OfficeSync.enqueue(context)
                                    message = "Expense queued. It will sync safely when the server is reachable."
                                }
                            }
                        )
                    } else {
                        IncomeExpensesScreen(
                            receipts = receipts,
                            financials = financials,
                            message = message,
                            busy = busy,
                            onBack = { page = "overview"; selectedSection = "Overview"; message = "" },
                            onScan = { showCaptureOptions = true },
                            onSync = { OfficeSync.enqueue(context); message = "Synchronization requested." },
                            onReview = { selectedReceipt = it }
                        )
                    }
                }
                else -> OverviewScreen(selectedSection = selectedSection, onSelect = { section ->
                    if (section == "Income & expenses") {
                        page = "income-expenses"
                        selectedSection = section
                        message = ""
                    } else selectedSection = section
                })
            }
        }
    }




    if (showCaptureOptions) {
        AlertDialog(
            onDismissRequest = { showCaptureOptions = false },
            title = { Text("Add receipt") },
            text = { Text("Take a photo with the camera or choose an existing image or PDF.") },
            confirmButton = {
                TextButton(onClick = {
                    showCaptureOptions = false
                    cameraLauncher.launch(activity.newCaptureUri())
                }) { Text("Use camera") }
            },
            dismissButton = {
                TextButton(onClick = {
                    showCaptureOptions = false
                    documentLauncher.launch(arrayOf("image/jpeg", "image/png", "image/webp", "application/pdf"))
                }) { Text("Choose file") }
            }
        )
    }
}


@Composable
private fun LoginScreen(session: SecureSessionStore, onLoggedIn: () -> Unit) {
    var server by remember { mutableStateOf(session.serverUrl()) }
    var pairingCode by remember { mutableStateOf("") }
    var error by remember { mutableStateOf("") }
    var loading by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    Surface(Modifier.fillMaxSize(), color = Ink) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp), verticalArrangement = Arrangement.Center) {
            Text("Connect to your Office server", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(8.dp))
            Text("First open Knetterman's Office in your Umbrel browser. In the account menu choose Pair phone, then enter the one-time code shown there.")
            Spacer(Modifier.height(16.dp))
            OutlinedTextField(server, { server = it }, Modifier.fillMaxWidth(), label = { Text("Umbrel address") }, singleLine = true)
            OutlinedTextField(pairingCode, { pairingCode = it.filter { ch -> ch.isLetterOrDigit() }.take(10).uppercase() }, Modifier.fillMaxWidth(), label = { Text("One-time pairing code") }, singleLine = true)
            if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
            Spacer(Modifier.height(12.dp))
            Button(
                enabled = !loading && server.isNotBlank() && pairingCode.length == 10,
                onClick = {
                    scope.launch {
                        loading = true
                        error = ""
                        try {
                            val base = OfficeApi.normalizeBaseUrl(server)
                            val result = withContext(Dispatchers.IO) { OfficeApi(base).exchangePairingCode(pairingCode) }
                            val token = result.getString("access_token")
                            session.saveServerUrl(base)
                            session.saveToken(token)
                            onLoggedIn()
                        } catch (e: Exception) { error = e.message ?: "Could not pair this phone." }
                        finally { loading = false }
                    }
                },
                modifier = Modifier.fillMaxWidth()
            ) {
                if (loading) CircularProgressIndicator() else Text("Pair this phone")
            }
        }
    }
}
@Composable
private fun OverviewScreen(selectedSection: String, onSelect: (String) -> Unit) {
    Column(Modifier.fillMaxSize()) {
        Text("Overview", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold, color = Color.White)
        Spacer(Modifier.height(20.dp))
        listOf("Overview", "Customers", "Scooters", "Income & expenses", "Reports", "Settings").forEach { item ->
            NavigationButton(item, selectedSection == item) { onSelect(item) }
        }
        Spacer(Modifier.height(20.dp))
        Card(
            colors = CardDefaults.cardColors(containerColor = Panel),
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(Modifier.padding(18.dp)) {
                Text(selectedSection, color = Gold, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(8.dp))
                Text(
                    if (selectedSection == "Overview") "Your private administration workspace is ready."
                    else "This section is part of the planned application workflow and will be enabled in a later development increment.",
                    color = Color.White
                )
            }
        }
        Spacer(Modifier.weight(1f))
        Text("Development build 0.2.0 · Not for statutory bookkeeping", color = Color.Gray, fontSize = 11.sp)
    }
}

@Composable
private fun NavigationButton(label: String, active: Boolean, onClick: () -> Unit) {
    TextButton(
        onClick = onClick,
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(10.dp),
        colors = androidx.compose.material3.ButtonDefaults.textButtonColors(
            containerColor = if (active) Panel else Color.Transparent,
            contentColor = Color.White
        )
    ) {
        Text(label, modifier = Modifier.fillMaxWidth(), fontWeight = if (active) FontWeight.Bold else FontWeight.Normal)
    }
}

@Composable
private fun IncomeExpensesScreen(
    receipts: List<ReceiptRecord>,
    financials: List<FinancialRecord>,
    message: String,
    busy: Boolean,
    onBack: () -> Unit,
    onScan: () -> Unit,
    onSync: () -> Unit,
    onReview: (ReceiptRecord) -> Unit
) {
    Column(Modifier.fillMaxSize()) {
        TextButton(onClick = onBack) { Text("← Overview") }
        Text("Income & expenses", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(8.dp))
        Text("Capture a receipt. The original is kept on this device until it has synchronized with your private Office server.")
        Spacer(Modifier.height(16.dp))
        Button(onClick = onScan, modifier = Modifier.fillMaxWidth()) { Text("Scan receipt") }
        OutlinedButton(onClick = onSync, modifier = Modifier.fillMaxWidth()) { Text("Sync now") }
        if (busy) CircularProgressIndicator()
        if (message.isNotBlank()) Text(message, style = MaterialTheme.typography.bodySmall)
        Spacer(Modifier.height(12.dp))
        LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            item { Text("Income and expenses", fontWeight = FontWeight.Bold) }
            if (financials.isEmpty()) {
                item { Text("No synchronized transactions yet.", style = MaterialTheme.typography.bodySmall) }
            } else {
                items(financials, key = { it.localId }) { record ->
                    Card(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(12.dp)) {
                            Text(record.title, fontWeight = FontWeight.SemiBold)
                            Text(record.counterparty + " · " + record.recordDate, style = MaterialTheme.typography.bodySmall)
                            Text((if (record.kind == "income") "Income" else "Expense") + " · " + moneyLabel(record.amountCents) + " · " + record.status)
                        }
                    }
                }
            }
            item { Spacer(Modifier.height(8.dp)); Text("Receipts", fontWeight = FontWeight.Bold) }
            if (receipts.isEmpty()) {
                item { Text("No receipts yet.", style = MaterialTheme.typography.bodySmall) }
            } else {
                items(receipts, key = { it.localId }) { receipt ->
                    Card(Modifier.fillMaxWidth().clickable { onReview(receipt) }) {
                        Column(Modifier.padding(12.dp)) {
                            Text(receipt.fileName, fontWeight = FontWeight.SemiBold)
                            Text(statusLabel(receipt), style = MaterialTheme.typography.bodySmall)
                            if (!receipt.lastError.isNullOrBlank()) Text(receipt.lastError, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                        }
                    }
                }
            }
        }
        Text("Transactions are cached locally and refreshed from the server during synchronization. Income comes from issued invoices; expenses can be created from reviewed receipts.", style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
private fun ReceiptReviewScreen(
    receipt: ReceiptRecord,
    onBack: () -> Unit,
    onOpenOriginal: () -> Unit,
    onSave: (ReceiptRecord) -> Unit
) {
    var supplier by remember(receipt.localId) { mutableStateOf(receipt.supplierCandidate) }
    var description by remember(receipt.localId) { mutableStateOf("Receipt / supplier invoice") }
    var category by remember(receipt.localId) { mutableStateOf("other") }
    var expenseDate by remember(receipt.localId) { mutableStateOf(normalizeDate(receipt.dateCandidate)) }
    var gross by remember(receipt.localId) { mutableStateOf(receipt.totalCandidate) }
    var vat by remember(receipt.localId) { mutableStateOf(receipt.vatCandidate) }
    var payment by remember(receipt.localId) { mutableStateOf("other") }
    var error by remember(receipt.localId) { mutableStateOf("") }
    val editable = receipt.syncState !in setOf("COMPLETE", "EXPENSE_PENDING")
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        TextButton(onClick = onBack) { Text("← Income & expenses") }
        Text("Review receipt", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
        Text(receipt.fileName, style = MaterialTheme.typography.bodySmall)
        if (receipt.localPath.isNotBlank()) OutlinedButton(onClick = onOpenOriginal, modifier = Modifier.fillMaxWidth()) { Text("Open original receipt") }
        Spacer(Modifier.height(8.dp))
        Text("OCR suggestions must be checked against the original receipt. No expense is created automatically.")
        Text("OCR status: " + (receipt.ocrStatus.ifBlank { "waiting for upload" }))
        if (receipt.ocrText.isNotBlank()) {
            Text("Extracted text", fontWeight = FontWeight.SemiBold)
            Text(receipt.ocrText.take(1800), style = MaterialTheme.typography.bodySmall)
        }
        Spacer(Modifier.height(12.dp))
        OutlinedTextField(supplier, { supplier = it }, Modifier.fillMaxWidth(), enabled = editable, label = { Text("Supplier") })
        OutlinedTextField(description, { description = it }, Modifier.fillMaxWidth(), enabled = editable, label = { Text("Description") })
        OutlinedTextField(category, { category = it }, Modifier.fillMaxWidth(), enabled = editable, label = { Text("Expense category") })
        OutlinedTextField(expenseDate, { expenseDate = it }, Modifier.fillMaxWidth(), enabled = editable, label = { Text("Expense date (YYYY-MM-DD)") })
        OutlinedTextField(gross, { gross = it }, Modifier.fillMaxWidth(), enabled = editable, label = { Text("Gross total (€)") })
        OutlinedTextField(vat, { vat = it }, Modifier.fillMaxWidth(), enabled = editable, label = { Text("VAT amount (€)") })
        OutlinedTextField(payment, { payment = it }, Modifier.fillMaxWidth(), enabled = editable, label = { Text("Payment method: cash, card, bank_transfer or other") })
        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
        Spacer(Modifier.height(12.dp))
        if (!editable) {
            Text(
                if (receipt.syncState == "COMPLETE") "An expense has already been created for this receipt. Edit that expense in the Office administration instead of submitting it again."
                else "This expense is already queued for synchronization. Wait for the sync result before making another submission.",
                style = MaterialTheme.typography.bodySmall
            )
        } else {
            Button(onClick = {
                try {
                    val grossCents = euroCents(gross)
                    val vatCents = euroCents(vat.ifBlank { "0" })
                    require(grossCents >= vatCents) { "Gross total must be at least the VAT amount." }
                    require(expenseDate.matches(Regex("\\d{4}-\\d{2}-\\d{2}"))) { "Enter the date as YYYY-MM-DD." }
                    LocalDate.parse(expenseDate)
                    require(description.isNotBlank()) { "Enter a description." }
                    require(category.isNotBlank()) { "Enter an expense category." }
                    require(payment in setOf("cash", "card", "bank_transfer", "other")) { "Choose cash, card, bank_transfer or other." }
                    val payload = JSONObject()
                        .put("client_id", receipt.localId)
                        .put("supplier_name", supplier)
                        .put("description", description)
                        .put("category", category)
                        .put("expense_date", expenseDate)
                        .put("net_cents", grossCents - vatCents)
                        .put("vat_cents", vatCents)
                        .put("gross_cents", grossCents)
                        .put("payment_method", payment)
                        .put("payment_status", "paid")
                    onSave(receipt.copy(syncState = "EXPENSE_PENDING", expensePayload = payload.toString(), lastError = null))
                } catch (e: Exception) { error = e.message ?: "Check the entered values." }
            }, modifier = Modifier.fillMaxWidth()) { Text("Save reviewed expense and sync") }
        }
        Spacer(Modifier.height(12.dp))
        Text("Original document is retained on the server and linked to the expense.", style = MaterialTheme.typography.bodySmall)
    }
}

private fun moneyLabel(cents: Int): String =
    java.text.NumberFormat.getCurrencyInstance(java.util.Locale("nl", "NL")).format(cents / 100.0)

private fun statusLabel(receipt: ReceiptRecord): String = when (receipt.syncState) {
    "PENDING_UPLOAD" -> "Waiting to upload"
    "OCR_PENDING" -> "Uploaded · extracting text"
    "OCR_READY" -> "Uploaded · ready for review"
    "EXPENSE_PENDING" -> "Expense waiting to synchronize"
    "COMPLETE" -> "Expense synchronized"
    "SERVER_DOCUMENT" -> "Stored on server"
    else -> receipt.syncState
}

private fun normalizeDate(value: String): String {
    if (value.matches(Regex("\\d{4}-\\d{2}-\\d{2}"))) return value
    val patterns = listOf("d/M/yyyy", "d-M-yyyy", "d.M.yyyy", "d/M/yy", "d-M-yy", "d.M.yy")
    for (pattern in patterns) {
        try { return LocalDate.parse(value.trim(), DateTimeFormatter.ofPattern(pattern)).toString() }
        catch (_: Exception) { }
    }
    return LocalDate.now().toString()
}

private fun euroCents(value: String): Int {
    val cleaned = value.trim().replace("€", "").replace("EUR", "", ignoreCase = true).replace(" ", "")
    require(cleaned.isNotBlank()) { "Enter an amount." }
    val normalized = when {
        cleaned.contains(',') && cleaned.contains('.') -> {
            if (cleaned.lastIndexOf(',') > cleaned.lastIndexOf('.')) cleaned.replace(".", "").replace(',', '.')
            else cleaned.replace(",", "")
        }
        cleaned.contains(',') -> cleaned.replace(',', '.')
        else -> cleaned
    }
    return BigDecimal(normalized).movePointRight(2).setScale(0, java.math.RoundingMode.HALF_UP).intValueExact()
}
