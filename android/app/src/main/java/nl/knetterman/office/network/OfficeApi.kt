package nl.knetterman.office.network

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.util.UUID

class OfficeApi(private val baseUrl: String, private val token: String? = null) {
    private fun connection(path: String, method: String, contentType: String? = null): HttpURLConnection {
        return (URL(baseUrl.trimEnd('/') + path).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 15000
            readTimeout = 120000
            setRequestProperty("Accept", "application/json")
            if (!token.isNullOrBlank()) setRequestProperty("Authorization", "Bearer " + token)
            if (contentType != null) { doOutput = true; setRequestProperty("Content-Type", contentType) }
        }
    }
    private fun readJson(c: HttpURLConnection): JSONObject {
        val code = c.responseCode
        val stream = if (code in 200..299) c.inputStream else c.errorStream
        val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
        if (code !in 200..299) {
            val message = try { JSONObject(body).optString("detail").ifBlank { "HTTP " + code } }
                catch (_: Exception) { "HTTP " + code + ": " + body }
            throw OfficeApiException(code, message)
        }
        if (body.isBlank()) return JSONObject()
        return try {
            JSONObject(body)
        } catch (_: Exception) {
            val contentType = c.contentType ?: "unknown content type"
            val preview = body.replace(Regex("\\s+"), " ").take(180)
            throw OfficeApiException(code, "The server returned an unexpected response ($contentType). Check the Umbrel app address and proxy login settings. Response: $preview")
        }
    }
    fun login(username: String, password: String): JSONObject {
        val c = connection("/api/auth/login", "POST", "application/json; charset=utf-8")
        return try {
            c.outputStream.use { it.write(JSONObject().put("username", username).put("password", password).toString().toByteArray(Charsets.UTF_8)) }
            readJson(c)
        } finally { c.disconnect() }
    }
    fun exchangePairingCode(code: String): JSONObject {
        val c = connection("/api/auth/pairing/exchange", "POST", "application/json; charset=utf-8")
        return try {
            c.outputStream.use {
                it.write(JSONObject().put("code", code.trim().uppercase()).toString().toByteArray(Charsets.UTF_8))
            }
            readJson(c)
        } finally { c.disconnect() }
    }

    fun logout() {
        val c = connection("/api/auth/logout", "POST")
        try {
            val code = c.responseCode
            if (code !in 200..299) throw OfficeApiException(code, "Could not revoke the Office session (HTTP " + code + ")")
        } finally { c.disconnect() }
    }

    fun uploadDocument(file: File, mimeType: String, documentType: String = "receipt", originalName: String = file.name): JSONObject {
        val boundary = "Office-" + UUID.randomUUID().toString().replace("-", "")
        val c = connection("/api/documents", "POST", "multipart/form-data; boundary=" + boundary)
        return try {
            c.setChunkedStreamingMode(64 * 1024)
            c.outputStream.buffered().use { out ->
                fun text(value: String) = out.write(value.toByteArray(Charsets.UTF_8))
                text("--" + boundary + "\r\nContent-Disposition: form-data; name=\"document_type\"\r\n\r\n" + documentType + "\r\n")
                text("--" + boundary + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"" + originalName.replace("\"", "") + "\"\r\nContent-Type: " + mimeType + "\r\n\r\n")
                file.inputStream().use { it.copyTo(out) }
                text("\r\n--" + boundary + "--\r\n")
            }
            readJson(c)
        } finally { c.disconnect() }
    }
    fun documentOcr(documentId: String): JSONObject {
        val c = connection("/api/documents/" + URLEncoder.encode(documentId, "UTF-8") + "/ocr", "GET")
        return try { readJson(c) } finally { c.disconnect() }
    }
    fun documents(): JSONArray {
        val c = connection("/api/documents", "GET")
        return try {
            val code = c.responseCode
            val stream = if (code in 200..299) c.inputStream else c.errorStream
            val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) throw OfficeApiException(code, "Could not refresh documents (HTTP " + code + ")")
            JSONArray(body)
        } finally { c.disconnect() }
    }
    fun downloadDocument(documentId: String, destination: File) {
        val c = connection("/api/documents/" + URLEncoder.encode(documentId, "UTF-8") + "/download", "GET")
        try {
            val code = c.responseCode
            if (code !in 200..299) {
                val body = c.errorStream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
                throw OfficeApiException(code, "Could not download original document: " + body.take(200))
            }
            destination.parentFile?.mkdirs()
            var total = 0L
            c.inputStream.use { input ->
                destination.outputStream().use { output ->
                    val buffer = ByteArray(32 * 1024)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        total += count
                        if (total > 25L * 1024L * 1024L) throw IllegalStateException("Server document exceeds the 25 MiB local cache limit")
                        output.write(buffer, 0, count)
                    }
                }
            }
        } catch (e: Exception) {
            destination.delete()
            throw e
        } finally { c.disconnect() }
    }

    fun expenses(): JSONArray = getArray("/api/expenses")
    fun invoices(): JSONArray = getArray("/api/invoices")

    private fun getArray(path: String): JSONArray {
        val c = connection(path, "GET")
        return try {
            val code = c.responseCode
            val stream = if (code in 200..299) c.inputStream else c.errorStream
            val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) throw OfficeApiException(code, "Could not refresh " + path + " (HTTP " + code + ")")
            JSONArray(body)
        } finally { c.disconnect() }
    }

    fun createExpense(payload: JSONObject): JSONObject {
        val c = connection("/api/expenses", "POST", "application/json; charset=utf-8")
        return try { c.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }; readJson(c) }
        finally { c.disconnect() }
    }
    companion object {
        fun normalizeBaseUrl(value: String): String {
            val clean = value.trim().trimEnd('/')
            require(clean.startsWith("https://") || clean.startsWith("http://")) {
                "Enter a complete server address beginning with https:// or http://"
            }
            require(!clean.endsWith("/api")) { "Enter the app address only; do not add /api." }
            return clean
        }
    }
}
class OfficeApiException(val statusCode: Int, message: String) : Exception(message)
