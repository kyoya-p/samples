// 🤖[AI 生成 (Claude)]
package jp.bsscouter.core

import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.net.URLEncoder
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.X509TrustManager

data class Card(
    val index: Int,
    val trackId: Int,
    val quad: List<Pair<Float, Float>>,
    val cardNo: String?,
    val confidence: Double,
    val status: String,
) {
    /** サーバの overlay.py と同じ表記 */
    val label: String
        get() = when {
            cardNo != null -> "$index $cardNo" + if (status == "tentative") "?" else ""
            status == "pending" -> "$index ..."
            else -> "$index ?"
        }
}

data class FrameResult(
    val seq: Int,
    val width: Int,
    val height: Int,
    val cards: List<Card>,
    val needHires: Boolean,
    val suggestedIntervalMs: Long,
    val serverMs: Double,
)

data class HiresResult(val detected: Int, val matched: Int, val queued: Int)

class ServerError(val status: Int, message: String) : IOException("HTTP $status: $message")

fun normalizeFingerprint(text: String): String? {
    val hex = text.replace(":", "").replace(" ", "").uppercase()
    return hex.takeIf { it.length == 64 && it.all { c -> c in '0'..'9' || c in 'A'..'F' } }
}

fun parseFrameResult(json: String): FrameResult {
    val root = JSONObject(json)
    val list = root.getJSONArray("cards")
    val cards = (0 until list.length()).map { i ->
        val c = list.getJSONObject(i)
        val quad = c.getJSONArray("quad")
        Card(
            index = c.getInt("index"),
            trackId = c.getInt("track_id"),
            quad = (0 until quad.length()).map { k ->
                val p = quad.getJSONArray(k)
                p.getDouble(0).toFloat() to p.getDouble(1).toFloat()
            },
            cardNo = if (c.isNull("card_no")) null else c.getString("card_no"),
            confidence = c.optDouble("confidence", 0.0),
            status = c.getString("status"),
        )
    }
    return FrameResult(
        seq = root.getInt("seq"),
        width = root.getInt("width"),
        height = root.getInt("height"),
        cards = cards,
        needHires = root.optBoolean("need_hires"),
        suggestedIntervalMs = root.optLong("suggested_interval_ms", 100),
        serverMs = root.optJSONObject("timing")?.optDouble("total_ms", 0.0) ?: 0.0,
    )
}

/**
 * 認識サーバとの通信。HTTPS は自己署名証明書を SHA-256 指紋で固定して検証する
 * (指紋を空にした場合は端末標準の証明書検証)。
 */
class ScoutClient(
    baseUrl: String,
    private val token: String,
    private val cameraId: String,
    fingerprint: String = "",
    private val timeoutMs: Int = 15_000,
) {
    private val base = baseUrl.trim().trimEnd('/')
    private val pinned: String? = fingerprint.takeIf { it.isNotBlank() }?.let {
        requireNotNull(normalizeFingerprint(it)) { "証明書の指紋は 16 進 64 桁です" }
    }
    private val socketFactory: SSLSocketFactory? = pinned?.let(::pinnedFactory)

    init {
        require(base.startsWith("http://") || base.startsWith("https://")) { "URL は http:// か https://" }
        require(cameraId.matches(Regex("[A-Za-z0-9_-]{1,32}"))) { "カメラ名は英数字・_・- の 32 文字以内" }
    }

    fun sendFrame(jpeg: ByteArray): FrameResult =
        parseFrameResult(post("/api/v1/frames?camera=${encode(cameraId)}", jpeg, "image/jpeg"))

    fun sendHires(jpeg: ByteArray): HiresResult {
        val r = JSONObject(post("/api/v1/frames?camera=${encode(cameraId)}&kind=hires", jpeg, "image/jpeg"))
        return HiresResult(r.getInt("detected"), r.getInt("matched"), r.getInt("queued"))
    }

    fun sendStatus(values: Map<String, Any>) {
        val body = JSONObject(values + ("camera" to cameraId)).toString().toByteArray(Charsets.UTF_8)
        post("/api/v1/diag/client", body, "application/json")
    }

    private fun encode(v: String) = URLEncoder.encode(v, "UTF-8")

    private fun post(path: String, body: ByteArray, type: String): String {
        val connection = URI(base + path).toURL().openConnection() as HttpURLConnection
        if (connection is HttpsURLConnection && socketFactory != null) {
            connection.sslSocketFactory = socketFactory
            // 指紋が一致する証明書だけを通すので、宛先名の照合は指紋の照合で代える
            connection.setHostnameVerifier { _, session ->
                sha256((session.peerCertificates.first() as X509Certificate).encoded) == pinned
            }
        }
        connection.requestMethod = "POST"
        connection.connectTimeout = timeoutMs
        connection.readTimeout = timeoutMs
        connection.doOutput = true
        connection.instanceFollowRedirects = false
        connection.setRequestProperty("Content-Type", type)
        if (token.isNotBlank()) connection.setRequestProperty("Authorization", "Bearer ${token.trim()}")
        connection.setFixedLengthStreamingMode(body.size)
        connection.outputStream.use { it.write(body) }
        val status = connection.responseCode
        val stream = if (status in 200..299) connection.inputStream else connection.errorStream
        val text = stream?.bufferedReader()?.use { it.readText() }.orEmpty()
        if (status !in 200..299) throw ServerError(status, text.take(200))
        return text
    }

    private fun pinnedFactory(expected: String): SSLSocketFactory {
        val trust = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<out X509Certificate>, authType: String) =
                throw CertificateException("使わない")

            override fun checkServerTrusted(chain: Array<out X509Certificate>, authType: String) {
                if (chain.isEmpty() || sha256(chain[0].encoded) != expected) {
                    throw CertificateException("サーバ証明書の指紋が一致しません")
                }
                chain[0].checkValidity()
            }

            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        }
        val context = SSLContext.getInstance("TLS")
        context.init(null, arrayOf(trust), null)
        return context.socketFactory
    }

    private fun sha256(data: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02X".format(it.toInt() and 0xFF) }
}
