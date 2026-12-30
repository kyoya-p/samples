// 🤖 AI 作成 (Claude Fable 5.2): 認識サーバとの WebSocket 接続 (送信・受信・再接続・返事待ちの管理)
package dev.bscs.core

import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString

class ScouterClient(
    private val info: ConnectInfo,
    private val listener: Listener,
    private val device: String = "",
    private val app: String = "android",
    baseClient: OkHttpClient? = null,
) {
    interface Listener {
        fun onOpen() {}
        fun onMessage(message: ServerMessage) {}
        /** 接続が切れた・つながらなかった。willRetry なら自動で再接続する。 */
        fun onClosed(reason: String, willRetry: Boolean) {}
    }

    private val client: OkHttpClient = PinnedTrust.configure(
        (baseClient?.newBuilder() ?: OkHttpClient.Builder())
            .connectTimeout(8, TimeUnit.SECONDS)
            .readTimeout(0, TimeUnit.SECONDS)
            .pingInterval(15, TimeUnit.SECONDS),
        info.pin,
    ).build()
    private val scheduler: ScheduledExecutorService = Executors.newSingleThreadScheduledExecutor { r ->
        Thread(r, "bscs-reconnect").apply { isDaemon = true }
    }
    private val seq = AtomicInteger(0)
    private val sentAt = ConcurrentHashMap<Int, Long>()
    @Volatile private var socket: WebSocket? = null
    @Volatile private var open = false
    @Volatile private var closedByUser = false
    @Volatile private var retry = 0
    private var pending: ScheduledFuture<*>? = null

    /** 直近の往復時間 (送信から結果の受信まで、ms)。まだなければ -1。 */
    @Volatile var roundTripMs: Long = -1
        private set

    /** 往復時間のならし平均 (ms)。まだなければ -1。 */
    @Volatile var roundTripAvgMs: Double = -1.0
        private set

    /** サーバからこのカメラが送信役に選ばれているか (別のカメラが後から接続すると false)。 */
    @Volatile var active: Boolean = true
        private set

    val connected: Boolean get() = open

    /** 返事を待っているフレームの数。古すぎるもの (3 秒超) は数えない。 */
    fun inFlight(nowMs: Long = System.currentTimeMillis()): Int {
        val it = sentAt.entries.iterator()
        while (it.hasNext()) if (nowMs - it.next().value > 3000) it.remove()
        return sentAt.size
    }

    fun connect() {
        closedByUser = false
        openSocket()
    }

    private fun openSocket() {
        if (closedByUser) return
        val request = Request.Builder().url(info.wsUrl(app, device)).build()
        socket = client.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                open = true
                retry = 0
                active = true
                sentAt.clear()
                sendJson(mapOf("type" to "hello", "app" to app, "device" to device, "version" to VERSION))
                listener.onOpen()
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                val message = Protocol.parse(text)
                if (message is ServerMessage.Result && message.mode == "live") {
                    val t = sentAt[message.seq.toInt()]
                    if (t != null) {
                        val rtt = System.currentTimeMillis() - t
                        roundTripMs = rtt
                        roundTripAvgMs = if (roundTripAvgMs < 0) rtt.toDouble() else roundTripAvgMs * 0.8 + rtt * 0.2
                    }
                    sentAt.keys.removeIf { it <= message.seq }
                }
                if (message is ServerMessage.Control && message.active != null) active = message.active
                listener.onMessage(message)
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                lost("切断 ($code)")
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                val why = when {
                    response?.code == 401 -> "接続トークンが違います (QR コードを読み直してください)"
                    response != null -> "サーバが応答 ${response.code} を返しました"
                    else -> t.message ?: t.javaClass.simpleName
                }
                // トークン違いは再試行しても直らない
                lost(why, retryable = response?.code != 401)
            }
        })
    }

    private fun lost(reason: String, retryable: Boolean = true) {
        open = false
        socket = null
        sentAt.clear()
        val willRetry = retryable && !closedByUser
        listener.onClosed(reason, willRetry)
        if (willRetry) {
            retry = minOf(retry + 1, 5)
            val delayMs = 500L shl (retry - 1)   // 0.5, 1, 2, 4, 8 秒
            synchronized(this) {
                pending?.cancel(false)
                pending = scheduler.schedule({ openSocket() }, delayMs, TimeUnit.MILLISECONDS)
            }
        }
    }

    /** フレームを送る。送れたら連番、送れない状態 (未接続・回線が詰まっている) なら -1。 */
    fun sendFrame(kind: Byte, jpeg: ByteArray, offset: Int = 0, length: Int = jpeg.size - offset): Int {
        val ws = socket ?: return -1
        if (!open) return -1
        if (kind == Protocol.FRAME_LIVE && ws.queueSize() > MAX_QUEUE_BYTES) return -1
        val n = seq.incrementAndGet()
        val now = System.currentTimeMillis()
        val message = Protocol.encodeFrame(kind, n, now, jpeg, offset, length)
        if (!ws.send(message.toByteString())) return -1
        if (kind == Protocol.FRAME_LIVE) sentAt[n] = now
        return n
    }

    fun sendJson(obj: Map<String, Any?>): Boolean = socket?.send(MiniJson.stringify(obj)) ?: false

    fun requestLive(): Boolean = sendJson(mapOf("type" to "mode", "mode" to "live"))

    /** 端末側の状態 (送信 fps・電池・温度など) を診断用にサーバへ伝える。 */
    fun sendStatus(status: Map<String, Any?>): Boolean = sendJson(mapOf<String, Any?>("type" to "status") + status)

    /** 端末側で起きた問題をサーバの診断ログへ残す (level: info / error)。 */
    fun sendLog(level: String, message: String): Boolean =
        sendJson(mapOf("type" to "log", "level" to level, "message" to message.take(900)))

    fun close() {
        closedByUser = true
        synchronized(this) { pending?.cancel(false) }
        socket?.close(1000, "bye")
        socket = null
        open = false
    }

    /** 使い終わったら呼ぶ (スレッドを片付ける)。 */
    fun shutdown() {
        close()
        scheduler.shutdownNow()
        client.dispatcher.executorService.shutdown()
        client.connectionPool.evictAll()
    }

    companion object {
        const val VERSION = "0.1.0"
        private const val MAX_QUEUE_BYTES = 1_500_000L

        @Suppress("unused")
        private fun ByteString.sizeLong(): Long = size.toLong()
    }
}
