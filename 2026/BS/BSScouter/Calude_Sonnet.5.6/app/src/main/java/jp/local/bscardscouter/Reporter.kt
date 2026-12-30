// 🤖 AI 生成
package jp.local.bscardscouter

import android.graphics.Bitmap
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.net.HttpURLConnection
import java.net.URI

/** 認識結果をテスト Web サーバへ送信 (デバッグ版のみ通信権限あり) */
object Reporter {
    private const val IMAGE_WIDTH = 720

    /** 画像の外部流出を防ぐため、送信先は PC 側 (エミュレータのホスト、adb reverse) に限定 */
    fun allowed(url: String): Boolean =
        runCatching { URI(url).let { it.scheme == "http" && it.host in setOf("10.0.2.2", "127.0.0.1") } }.getOrDefault(false)

    /** 同期送信。戻り値は HTTP ステータス */
    fun post(url: String, frame: Bitmap, cards: List<TrackedCard>): Int {
        require(allowed(url)) { "not allowed: $url" }
        val scaled = Bitmap.createScaledBitmap(frame, IMAGE_WIDTH, frame.height * IMAGE_WIDTH / frame.width, true)
        val jpeg = ByteArrayOutputStream().also { scaled.compress(Bitmap.CompressFormat.JPEG, 80, it) }
        val body = JSONObject()
            .put("width", scaled.width)
            .put("height", scaled.height)
            .put("image", Base64.encodeToString(jpeg.toByteArray(), Base64.NO_WRAP))
            .put("cards", JSONArray(cards.map { card ->
                JSONObject()
                    .put("id", card.id)
                    .put("cardNo", card.cardNo ?: if (card.tried) "?" else "…")
                    .put("points", JSONArray(card.quad.points.map { JSONArray(listOf(it.x.toDouble(), it.y.toDouble())) }))
            }))
            .toString().toByteArray()
        val connection = URI(url).toURL().openConnection() as HttpURLConnection
        return try {
            connection.connectTimeout = 3000
            connection.readTimeout = 3000
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/json")
            connection.setFixedLengthStreamingMode(body.size)
            connection.outputStream.use { it.write(body) }
            connection.responseCode
        } finally {
            connection.disconnect()
        }
    }
}
