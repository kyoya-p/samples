package com.bscardscouter.app

import android.graphics.RectF
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.security.MessageDigest
import java.security.cert.X509Certificate
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager

data class RecognitionPayload(
    val imageWidth: Int,
    val imageHeight: Int,
    val mode: String, // 🤖 撮影モード (live / still)
    val fps: Float,
    val detectMs: Float,
    val inferMsPerCard: Float,
    val requestStill: Boolean, // 🤖 サーバ側リモートスチル要求通知
    val cards: List<CardOverlayItem>,
)

/**
 * HTTP/HTTPS client with Bearer token auth and optional exact SHA-256 certificate pinning
 * for offline LAN self-signed TLS (port 8503). Never silently trusts arbitrary certs.
 */
class RecognitionClient(private val expectedSha256Hex: String = "") {

    private val client: OkHttpClient = buildClient(expectedSha256Hex)

    private fun buildClient(pinHex: String): OkHttpClient {
        val builder = OkHttpClient.Builder()
            .connectTimeout(3, TimeUnit.SECONDS)
            .readTimeout(6, TimeUnit.SECONDS)
            .writeTimeout(4, TimeUnit.SECONDS)

        val normalizedPin = pinHex.replace(":", "").trim().lowercase()
        if (normalizedPin.length == 64) {
            val tm = object : X509TrustManager {
                override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) {}
                override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
                    val leaf = chain.firstOrNull() ?: throw SecurityException("Empty cert chain")
                    val digest = MessageDigest.getInstance("SHA-256").digest(leaf.encoded)
                    val hex = digest.joinToString("") { "%02x".format(it) }
                    if (hex != normalizedPin) {
                        throw SecurityException("Server TLS fingerprint mismatch: $hex")
                    }
                }
                override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
            }
            val sslCtx = SSLContext.getInstance("TLS")
            sslCtx.init(null, arrayOf(tm), null)
            builder.sslSocketFactory(sslCtx.socketFactory, tm)
            builder.hostnameVerifier { _, _ -> true } // safe strictly because leaf cert SHA-256 is pinned above
        }
        return builder.build()
    }

    suspend fun uploadFrame(
        baseUrl: String,
        token: String,
        jpegBytes: ByteArray,
        isStill: Boolean = false,
    ): RecognitionPayload = withContext(Dispatchers.IO) {
        val path = if (isStill) "/api/recognize/image?include_overlay=false" else "/api/recognize/frame?include_overlay=false&from_camera=true"
        val body = MultipartBody.Builder()
            .setType(MultipartBody.FORM)
            .addFormDataPart("file", if (isStill) "still.jpg" else "frame.jpg", jpegBytes.toRequestBody("image/jpeg".toMediaType()))
            .build()
        val reqBuilder = Request.Builder()
            .url("${baseUrl.trimEnd('/')}$path")
            .post(body)
        if (token.isNotBlank()) {
            reqBuilder.addHeader("Authorization", "Bearer $token")
        }
        client.newCall(reqBuilder.build()).execute().use { resp ->
            if (!resp.isSuccessful) {
                throw IllegalStateException("HTTP ${resp.code}: ${resp.message}")
            }
            val remoteStill = resp.header("X-Request-Still") == "1" // 🤖 リモートスチル要求
            val json = JSONObject(resp.body?.string() ?: "{}")
            val arr = json.optJSONArray("cards")
            val cards = mutableListOf<CardOverlayItem>()
            if (arr != null) {
                for (i in 0 until arr.length()) {
                    val c = arr.getJSONObject(i)
                    val bboxArr = c.getJSONArray("bbox")
                    val x = bboxArr.getDouble(0).toFloat()
                    val y = bboxArr.getDouble(1).toFloat()
                    val w = bboxArr.getDouble(2).toFloat()
                    val h = bboxArr.getDouble(3).toFloat()
                    val quadArr = c.getJSONArray("quad")
                    val quad = (0 until quadArr.length()).map { qi ->
                        val p = quadArr.getJSONArray(qi)
                        Pair(p.getDouble(0).toFloat(), p.getDouble(1).toFloat())
                    }
                    cards.add(
                        CardOverlayItem(
                            index = c.optInt("index", i + 1),
                            cardNo = c.optString("card_no", "UNK"), // 🤖 UNK統一
                            cardName = c.optString("card_name", ""),
                            confidence = c.optDouble("confidence", 0.0).toFloat(),
                            quad = quad,
                            bbox = RectF(x, y, x + w, y + h),
                        ),
                    )
                }
            }
            RecognitionPayload(
                imageWidth = json.optInt("image_width", 1),
                imageHeight = json.optInt("image_height", 1),
                mode = json.optString("mode", if (isStill) "still" else "live"),
                fps = json.optDouble("estimated_fps", 0.0).toFloat(),
                detectMs = json.optDouble("detect_ms", 0.0).toFloat(),
                inferMsPerCard = json.optDouble("infer_ms_per_card", 0.0).toFloat(),
                requestStill = remoteStill,
                cards = cards,
            )
        }
    }
}
