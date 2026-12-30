// 🤖 AI 作成 (Claude Fable 5.2): 認識サーバとのやり取りの形式 (フレームの包み方・接続 URL・サーバからの通知)
package dev.bscs.core

import java.net.URI
import java.net.URLDecoder
import java.net.URLEncoder
import java.nio.ByteBuffer

/** サーバがカメラへ伝える送信条件 (welcome / state の camera 項目)。 */
data class CameraConfig(
    val longSide: Int = 960,
    val fps: Double = 10.0,
    val idleFps: Double = 2.0,
    val jpegQuality: Double = 0.72,
    val stillLongSide: Int = 4096,
    val maxInFlight: Int = 2,
)

/** 1 枚のカードの認識結果 (重ね描き用)。quad は 0〜1 に正規化した 4 点 (x0,y0,...,x3,y3)。 */
data class CardResult(
    val id: Int,
    val quad: FloatArray?,
    val cardNo: String,
    val name: String,
    val state: String,
    val score: Double,
    val guess: String?,
    val pending: List<String>,
) {
    val confirmed: Boolean get() = state == "confirmed"

    /** 画面に出す 2 行 (cardNo とカード名)。未確定なら UNK。 */
    fun label(): Pair<String, String> = when {
        confirmed -> cardNo to name
        state == "pending" -> "UNK" to (if (guess != null) "照合中 ($guess?)" else "照合中")
        else -> "UNK" to (if (pending.isNotEmpty()) "読み取り中" else "")
    }
}

sealed class ServerMessage {
    data class State(val mode: String, val spec: String, val config: CameraConfig, val welcome: Boolean) : ServerMessage()
    data class Result(val mode: String, val seq: Long, val stillId: String?, val cards: List<CardResult>, val totalMs: Double) : ServerMessage()
    data class StillUpdate(val stillId: String, val index: Int, val card: CardResult) : ServerMessage()
    data class StillDone(val stillId: String) : ServerMessage()
    data class Command(val action: String) : ServerMessage()
    data class Control(val active: Boolean?, val message: String) : ServerMessage()
    data class Notice(val level: String, val message: String) : ServerMessage()
    data class Unknown(val type: String) : ServerMessage()
}

object Protocol {
    const val FRAME_LIVE: Byte = 0x46   // 'F'
    const val FRAME_STILL: Byte = 0x53  // 'S'
    const val HEADER_SIZE = 13

    /** フレームを包む: [種別 1][連番 4][撮影時刻 ms 8][JPEG]。数値はビッグエンディアン。 */
    fun encodeFrame(kind: Byte, seq: Int, timestampMs: Long, jpeg: ByteArray, offset: Int = 0, length: Int = jpeg.size - offset): ByteArray {
        require(kind == FRAME_LIVE || kind == FRAME_STILL) { "種別は F か S" }
        require(offset >= 0 && length >= 0 && offset + length <= jpeg.size) { "範囲が不正" }
        val out = ByteArray(HEADER_SIZE + length)
        ByteBuffer.wrap(out).put(kind).putInt(seq).putLong(timestampMs)
        System.arraycopy(jpeg, offset, out, HEADER_SIZE, length)
        return out
    }

    fun parse(text: String): ServerMessage {
        val obj = try { MiniJson.parseObject(text) } catch (e: JsonException) { return ServerMessage.Unknown("invalid") }
        return when (val type = obj["type"] as? String ?: "") {
            "welcome", "state" -> ServerMessage.State(
                mode = obj["mode"] as? String ?: "live",
                spec = obj["spec"] as? String ?: "",
                config = parseConfig(obj["camera"]),
                welcome = type == "welcome",
            )
            "result" -> ServerMessage.Result(
                mode = obj["mode"] as? String ?: "live",
                seq = (obj["seq"] as? Double)?.toLong() ?: -1L,
                stillId = obj["stillId"] as? String,
                cards = (obj["cards"] as? List<*>).orEmpty().mapNotNull { parseCard(it) },
                totalMs = obj["totalMs"] as? Double ?: 0.0,
            )
            "stillUpdate" -> {
                val card = parseCard(obj["card"]) ?: return ServerMessage.Unknown(type)
                ServerMessage.StillUpdate(obj["stillId"] as? String ?: "", (obj["index"] as? Double)?.toInt() ?: -1, card)
            }
            "stillDone" -> ServerMessage.StillDone(obj["stillId"] as? String ?: "")
            "command" -> ServerMessage.Command(obj["action"] as? String ?: "")
            "control" -> ServerMessage.Control(obj["active"] as? Boolean, obj["message"] as? String ?: "")
            "notice" -> ServerMessage.Notice(obj["level"] as? String ?: "info", obj["message"] as? String ?: "")
            else -> ServerMessage.Unknown(type)
        }
    }

    private fun parseConfig(raw: Any?): CameraConfig {
        val m = raw as? Map<*, *> ?: return CameraConfig()
        val d = CameraConfig()
        return CameraConfig(
            longSide = ((m["longSide"] as? Double)?.toInt() ?: d.longSide).coerceIn(160, 4096),
            fps = ((m["fps"] as? Double) ?: d.fps).coerceIn(0.5, 30.0),
            idleFps = ((m["idleFps"] as? Double) ?: d.idleFps).coerceIn(0.2, 30.0),
            jpegQuality = ((m["jpegQuality"] as? Double) ?: d.jpegQuality).coerceIn(0.3, 0.95),
            stillLongSide = ((m["stillLongSide"] as? Double)?.toInt() ?: d.stillLongSide).coerceIn(640, 8192),
            maxInFlight = ((m["maxInFlight"] as? Double)?.toInt() ?: d.maxInFlight).coerceIn(1, 8),
        )
    }

    private fun parseCard(raw: Any?): CardResult? {
        val m = raw as? Map<*, *> ?: return null
        var quad: FloatArray? = null
        val points = m["quad"] as? List<*>
        if (points != null && points.size == 4) {
            val arr = FloatArray(8)
            var ok = true
            for ((i, p) in points.withIndex()) {
                val xy = p as? List<*>
                val x = (xy?.getOrNull(0) as? Double)
                val y = (xy?.getOrNull(1) as? Double)
                if (x == null || y == null) { ok = false; break }
                arr[i * 2] = x.toFloat()
                arr[i * 2 + 1] = y.toFloat()
            }
            if (ok) quad = arr
        }
        return CardResult(
            id = (m["id"] as? Double)?.toInt() ?: -1,
            quad = quad,
            cardNo = m["cardNo"] as? String ?: "UNK",
            name = m["name"] as? String ?: "",
            state = m["state"] as? String ?: "unknown",
            score = m["score"] as? Double ?: 0.0,
            guess = m["guess"] as? String,
            pending = (m["pending"] as? List<*>).orEmpty().mapNotNull { it as? String },
        )
    }
}

/**
 * 接続先。PC の確認 UI に出る QR の中身から作る。
 *   https://<PC のアドレス>:<ポート>/cam#token=<接続トークン>&fp=<証明書の公開鍵ピン>
 */
data class ConnectInfo(val host: String, val port: Int, val token: String, val pin: String?) {

    fun wsUrl(app: String = "android", device: String = ""): String {
        val h = if (host.contains(':') && !host.startsWith("[")) "[$host]" else host
        return "wss://$h:$port/ws?role=camera&token=${enc(token)}&app=${enc(app)}&device=${enc(device)}"
    }

    fun httpsBase(): String {
        val h = if (host.contains(':') && !host.startsWith("[")) "[$host]" else host
        return "https://$h:$port"
    }

    /**
     * 接続先が自分の端末か同じ LAN の中か (プライベートアドレス・リンクローカル・.local の名前)。
     * カメラ映像をインターネット上の相手へ送らないための確認に使う。名前解決は行わない。
     */
    fun isLocalAddress(): Boolean {
        val h = host.lowercase().trim('[', ']')
        val v4 = Regex("^(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})$").matchEntire(h)
        if (v4 != null) {
            val o = v4.groupValues.drop(1).map { it.toInt() }
            if (o.any { it > 255 }) return false
            return o[0] == 10 || o[0] == 127 || (o[0] == 172 && o[1] in 16..31) || (o[0] == 192 && o[1] == 168) || (o[0] == 169 && o[1] == 254)
        }
        if (h.contains(':')) {
            if (h == "::1") return true
            val first = h.substringBefore(':').toIntOrNull(16) ?: return false
            return (first and 0xfe00) == 0xfc00 || (first and 0xffc0) == 0xfe80   // fc00::/7, fe80::/10
        }
        return h == "localhost" || h.endsWith(".local")
    }

    companion object {
        private fun enc(s: String) = URLEncoder.encode(s, "UTF-8")

        private fun params(s: String?): Map<String, String> {
            if (s.isNullOrEmpty()) return emptyMap()
            val out = HashMap<String, String>()
            for (part in s.split('&')) {
                val i = part.indexOf('=')
                if (i <= 0) continue
                out[part.substring(0, i)] = try { URLDecoder.decode(part.substring(i + 1), "UTF-8") } catch (e: IllegalArgumentException) { continue }
            }
            return out
        }

        /** QR の文字列を読む。形式が違う・トークンがない・https 以外なら null。 */
        fun parse(text: String): ConnectInfo? {
            val uri = try { URI(text.trim()) } catch (e: Exception) { return null }
            val scheme = uri.scheme?.lowercase() ?: return null
            if (scheme == "https") {
                val host = uri.host ?: return null
                val p = params(uri.rawFragment)
                val token = p["token"]?.takeIf { it.length >= 16 } ?: return null
                val port = if (uri.port > 0) uri.port else 443
                return ConnectInfo(host.trim('[', ']'), port, token, p["fp"]?.takeIf { it.isNotEmpty() })
            }
            if (scheme == "bscs" && uri.host == "connect") {
                val p = params(uri.rawQuery)
                val host = p["host"]?.takeIf { it.isNotEmpty() } ?: return null
                val token = p["token"]?.takeIf { it.length >= 16 } ?: return null
                val port = p["port"]?.toIntOrNull()?.takeIf { it in 1..65535 } ?: return null
                return ConnectInfo(host, port, token, p["fp"]?.takeIf { it.isNotEmpty() })
            }
            return null
        }
    }
}
