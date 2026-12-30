package com.bsscouter.camera

import android.graphics.ImageFormat
import android.graphics.Rect
import android.graphics.YuvImage
import androidx.camera.core.ImageProxy
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString.Companion.toByteString
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.abs

data class StreamAck(
    val isStill: Boolean,  // 🤖 AI 追記 (2026-12-28): スチル結果判定
    val detectedCount: Int,
    val recognizedCount: Int,
    val rttMs: Float,
    val recommendedFps: Float,
    val recommendedQuality: Int,
    val requestKeyframe: Boolean,
    val summaryText: String,
)

/**
 * Streams fixed-point camera frames to BSCardScouter /ws/camera with:
 * - Single-in-flight backpressure (no OOM buffering)
 * - Lightweight Y-plane subsampled motion diff to skip redundant static frames
 * - Server-driven adaptive FPS, JPEG quality, and automatic high-res keyframe trigger
 */
class FrameStreamer(
    private val client: OkHttpClient,
    private val onAck: (StreamAck) -> Unit,
    private val onConnectionState: (String) -> Unit,
    private val onRemoteStillRequest: (String?) -> Unit = {},  // 🤖 AI 追記 (2026-12-28): PC側スチル撮影指示
    private val onModeChanged: (String) -> Unit = {},          // 🤖 AI 追記 (2026-12-28): ライブ/スチル切替通知
) {
    private var ws: WebSocket? = null
    private val connected = AtomicBoolean(false)
    private val inFlight = AtomicBoolean(false)

    @Volatile var targetFps: Float = 10f
    @Volatile var jpegQuality: Int = 78
    @Volatile var lastSendTimeMs: Long = 0L
    @Volatile var lastRttMs: Float = 0f

    val droppedFrames = AtomicInteger(0)
    val skippedMotionFrames = AtomicInteger(0)
    val sentFrames = AtomicInteger(0)

    private var prevLumaSample: ByteArray? = null

    fun connect(serverBaseUrl: String, cameraToken: String) {
        disconnect()
        val wsUrl = serverBaseUrl.trimEnd('/')
            .replaceFirst("^https://".toRegex(), "wss://")
            .replaceFirst("^http://".toRegex(), "ws://") + "/ws/camera"

        val reqBuilder = Request.Builder().url(wsUrl)
        if (cameraToken.isNotBlank()) {
            reqBuilder.header("Authorization", "Bearer $cameraToken")
        }
        onConnectionState("Connecting...")
        ws = client.newWebSocket(reqBuilder.build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                connected.set(true)
                inFlight.set(false)
                onConnectionState("Streaming (WS)")
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                try {
                    val obj = JSONObject(text)
                    val msgType = obj.optString("type")
                    // 🤖 AI 追記 (2026-12-28): PC側スチル指示・モード切替通知処理
                    if (msgType == "capture_still") {
                        onRemoteStillRequest(obj.optString("request_id", "").ifBlank { null })
                        return
                    }
                    if (msgType == "mode_changed") {
                        onModeChanged(obj.optString("mode", "live"))
                        return
                    }
                    if (msgType == "ack" || msgType == "still_ack") {
                        inFlight.set(false)
                        val rtt = (System.currentTimeMillis() - lastSendTimeMs).coerceAtLeast(0).toFloat()
                        lastRttMs = rtt
                        val hints = obj.optJSONObject("client_hints")
                        val recFps = hints?.optDouble("recommended_fps", targetFps.toDouble())?.toFloat() ?: targetFps
                        val recQ = hints?.optInt("recommended_quality", jpegQuality) ?: jpegQuality
                        val needKf = hints?.optBoolean("request_keyframe", false) ?: false
                        jpegQuality = recQ.coerceIn(55, 92)

                        val cardsArr = obj.optJSONArray("cards")
                        val sb = StringBuilder()
                        if (cardsArr != null) {
                            for (i in 0 until cardsArr.length()) {
                                val c = cardsArr.getJSONObject(i)
                                if (sb.isNotEmpty()) sb.append(" ")
                                // 🤖 AI 修正 (2026-12-28): UNK統一表記 + カード名表示
                                val cardNo = c.optString("cardNo", "").ifBlank {
                                    c.optString("card_no", "").ifBlank { "UNK" }
                                }
                                val cardName = c.optString("cardName", c.optString("card_name", ""))
                                sb.append("#").append(c.optInt("index")).append(":").append(cardNo)
                                if (cardName.isNotBlank()) sb.append("(").append(cardName).append(")")
                            }
                        }
                        onAck(
                            StreamAck(
                                isStill = (msgType == "still_ack"),
                                detectedCount = obj.optInt("detected_count", 0),
                                recognizedCount = obj.optInt("recognized_count", 0),
                                rttMs = rtt,
                                recommendedFps = recFps,
                                recommendedQuality = recQ,
                                requestKeyframe = needKf,
                                summaryText = sb.toString(),
                            )
                        )
                    }
                } catch (_: Exception) {
                    inFlight.set(false)
                }
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                connected.set(false)
                inFlight.set(false)
                onConnectionState("Closed ($code)")
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                connected.set(false)
                inFlight.set(false)
                onConnectionState("Error: ${t.message ?: "disconnected"}")
            }
        })
    }

    fun disconnect() {
        connected.set(false)
        inFlight.set(false)
        ws?.close(1000, "stopped")
        ws = null
        onConnectionState("Idle")
    }

    fun sendKeyframeBytes(jpegBytes: ByteArray) {
        val sock = ws ?: return
        if (!connected.get()) return
        sock.send("""{"type":"keyframe_next"}""")
        lastSendTimeMs = System.currentTimeMillis()
        inFlight.set(true)
        sock.send(jpegBytes.toByteString(0, jpegBytes.size))
        sentFrames.incrementAndGet()
    }

    // 🤖 AI 追記 (2026-12-28): スチルボタン撮影送信用 still_next & ライブ復帰通知 resume_live
    fun sendStillBytes(jpegBytes: ByteArray, requestId: String? = null) {
        val sock = ws ?: return
        if (!connected.get()) return
        val hdr = JSONObject().apply {
            put("type", "still_next")
            if (!requestId.isNullOrBlank()) put("request_id", requestId)
        }
        sock.send(hdr.toString())
        lastSendTimeMs = System.currentTimeMillis()
        inFlight.set(true)
        sock.send(jpegBytes.toByteString(0, jpegBytes.size))
        sentFrames.incrementAndGet()
    }

    fun sendResumeLive() {
        val sock = ws ?: return
        if (!connected.get()) return
        sock.send("""{"type":"resume_live"}""")
    }

    fun maybeSendFrame(image: ImageProxy, effectiveMaxFps: Float) {
        if (!connected.get()) return
        val now = System.currentTimeMillis()
        val minIntervalMs = (1000f / effectiveMaxFps.coerceIn(1f, 15f)).toLong()
        if ((now - lastSendTimeMs) < minIntervalMs) return
        if (inFlight.get()) {
            droppedFrames.incrementAndGet()
            return
        }

        // Fast Y-plane 64-point luma change check (saves battery/Wi-Fi when scene is static)
        val yBuf = image.planes[0].buffer
        val sample = ByteArray(64)
        val step = (yBuf.remaining() / 64).coerceAtLeast(1)
        for (i in 0 until 64) {
            sample[i] = yBuf.get((i * step).coerceAtMost(yBuf.limit() - 1))
        }
        val prev = prevLumaSample
        if (prev != null && sentFrames.get() % 5 != 0) {
            var diff = 0
            for (i in 0 until 64) {
                diff += abs((sample[i].toInt() and 0xFF) - (prev[i].toInt() and 0xFF))
            }
            if (diff / 64.0 < 4.0) {
                skippedMotionFrames.incrementAndGet()
                return
            }
        }
        prevLumaSample = sample

        val jpeg = yuv420ToJpeg(image, jpegQuality) ?: return
        lastSendTimeMs = now
        inFlight.set(true)
        ws?.send(jpeg.toByteString(0, jpeg.size))
        sentFrames.incrementAndGet()
    }

    private fun yuv420ToJpeg(image: ImageProxy, quality: Int): ByteArray? {
        if (image.format != ImageFormat.YUV_420_888) return null
        val yBuffer = image.planes[0].buffer
        val uBuffer = image.planes[1].buffer
        val vBuffer = image.planes[2].buffer
        val ySize = yBuffer.remaining()
        val uSize = uBuffer.remaining()
        val vSize = vBuffer.remaining()
        val nv21 = ByteArray(ySize + uSize + vSize)
        yBuffer.get(nv21, 0, ySize)
        vBuffer.get(nv21, ySize, vSize)
        uBuffer.get(nv21, ySize + vSize, uSize)
        val yuv = YuvImage(nv21, ImageFormat.NV21, image.width, image.height, null)
        val out = ByteArrayOutputStream()
        yuv.compressToJpeg(Rect(0, 0, image.width, image.height), quality, out)
        return out.toByteArray()
    }
}
