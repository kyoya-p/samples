// 🤖 AI生成 (Claude Opus 5.6): 認識App との通信。Android 依存が無く、PC 上の単体テストから実サーバに接続できる
package jp.local.bscouter

import org.json.JSONObject
import java.io.IOException
import java.net.URL
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager

data class CardResult(val slot: Int, val no: String?, val name: String, val status: String, val quad: FloatArray) {
    /** 🤖 AI 追記 (2026-12-29): 画面に出す cardNo。識別不可は UNK (app.md) */
    val label get() = no ?: if (status == "pending") "識別中" else "UNK"
}

data class FrameReply(
    val cards: List<CardResult>, val intervalMs: Long, val throttle: String?, val wantStill: Boolean,
    val width: Int, val height: Int, val dropped: Boolean, val command: JSONObject,
    val shot: Int = 0,      // 🤖 AI 追記 (2026-12-29): PC 画面のスチル要求の番号 (0 = 自動撮影)
)

class AuthException(message: String) : IOException(message)

class ServerClient(private val pair: PairInfo, private val cameraId: String) {
    /** 自己署名証明書のため、認証局ではなく QR で受け取った指紋との一致だけを信頼の根拠にする。 */
    private val pinned = object : X509TrustManager {
        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) = throw CertificateException("未対応")
        override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
            val leaf = chain.firstOrNull() ?: throw CertificateException("証明書なし")
            leaf.checkValidity()
            val fp = MessageDigest.getInstance("SHA-256").digest(leaf.encoded).joinToString("") { "%02x".format(it) }
            if (fp != pair.fingerprint) throw CertificateException("証明書の指紋が QR と違う")
        }
    }
    private val sockets = SSLContext.getInstance("TLS").apply { init(null, arrayOf(pinned), SecureRandom()) }.socketFactory

    fun post(path: String, body: ByteArray, type: String = "image/jpeg", readTimeoutMs: Int = 15_000): JSONObject {
        val c = URL("https", pair.host, pair.port, path).openConnection() as HttpsURLConnection
        c.sslSocketFactory = sockets
        c.setHostnameVerifier { host, _ -> host == pair.host }      // 本人確認は上の指紋照合で完了している
        c.requestMethod = "POST"
        c.connectTimeout = 4_000
        c.readTimeout = readTimeoutMs
        c.doOutput = true
        c.setFixedLengthStreamingMode(body.size)
        c.setRequestProperty("Content-Type", type)
        c.setRequestProperty("Authorization", "Bearer ${pair.token}")
        c.outputStream.use { it.write(body) }
        val code = c.responseCode
        val text = (if (code < 400) c.inputStream else c.errorStream)?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
        if (code == 401 || code == 403) throw AuthException("接続トークンが無効")
        if (code != 200) throw IOException("HTTP $code ${text.take(120)}")
        return JSONObject(text)
    }

    fun sendFrame(jpeg: ByteArray): FrameReply = parse(post("/api/frame?cam=$cameraId&still_ok=1", jpeg))

    // 🤖 AI 修正 (2026-12-29): PC 画面のスチル要求の番号を返す
    fun sendStill(jpeg: ByteArray, shot: Int = 0): JSONObject = post("/api/still?cam=$cameraId&shot=$shot", jpeg, readTimeoutMs = 60_000)

    fun sendTelemetry(json: JSONObject): JSONObject =
        post("/api/telemetry?cam=$cameraId", json.toString().toByteArray(), "application/json")

    companion object {
        fun parse(j: JSONObject): FrameReply {
            val cs = j.getJSONArray("cards")
            val size = j.optJSONArray("size")
            return FrameReply(
                cards = (0 until cs.length()).map { i ->
                    val c = cs.getJSONObject(i); val q = c.getJSONArray("quad")
                    CardResult(c.getInt("slot"), if (c.isNull("no")) null else c.getString("no"), c.optString("name"), c.getString("status"),
                        FloatArray(8) { k -> q.getJSONArray(k / 2).getDouble(k % 2).toFloat() })
                },
                intervalMs = j.optLong("interval_ms", 100), throttle = if (j.isNull("throttle")) null else j.optString("throttle"),
                wantStill = j.optBoolean("want_still"), width = size?.getInt(0) ?: 0, height = size?.getInt(1) ?: 0,
                dropped = j.optBoolean("dropped"), command = j.optJSONObject("command") ?: JSONObject(),
                shot = j.optInt("shot"),      // 🤖 AI 追記 (2026-12-29)
            )
        }
    }
}
