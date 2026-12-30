// 🤖 AI 作成 (Claude Fable 5.2): 認識サーバとの 1 回の接続 (送るフレームの選別・JPEG 化・結果の受け取り)。カメラと画面には依存しない
package dev.bscs.camera

import dev.bscs.core.CameraConfig
import dev.bscs.core.CardResult
import dev.bscs.core.ConnectInfo
import dev.bscs.core.Luma
import dev.bscs.core.MotionDetector
import dev.bscs.core.Protocol
import dev.bscs.core.RateController
import dev.bscs.core.ScouterClient
import dev.bscs.core.ServerMessage
import java.nio.ByteBuffer
import kotlin.math.max
import kotlin.math.roundToInt

class Session(
    val info: ConnectInfo,
    device: String,
    private val ui: Ui,
    /** 画面のスレッドで実行させる。 */
    private val post: (Runnable) -> Unit,
) : ScouterClient.Listener {

    enum class Conn { CONNECTED, STANDBY, LOST, FAILED }

    /** 画面への通知 (すべて画面のスレッドで呼ばれる)。 */
    interface Ui {
        fun onConnection(state: Conn, detail: String)
        fun onModeChanged(mode: String, spec: String)
        fun onConfigChanged(config: CameraConfig)
        /** 重ね描きする結果。still なら、この端末が送ったスチル画像に対する結果。 */
        fun onCards(cards: List<CardResult>, still: Boolean)
        /** PC の確認画面でスチルボタンが押された。 */
        fun onStillRequested()
        fun onNotice(message: String)
    }

    val rate = RateController()
    private val motion = MotionDetector()
    private val encoder = FrameEncoder()
    private val client = ScouterClient(info, this, device = device, app = "android")
    private val thumb = ByteArray(256)
    private val sentTimes = LongArray(64)
    private var sentCount = 0
    private var stillCards: MutableList<CardResult> = mutableListOf()

    /** サーバのモード (live / still)。 */
    @Volatile var mode: String = "live"
        private set
    @Volatile var spec: String = ""
        private set

    /** この端末がスチル画像を表示している間は true (ライブの送信を止める)。 */
    @Volatile var frozen: Boolean = false

    /** 最後にライブの結果を受け取った時刻 (ms)。 */
    @Volatile var lastResultAt: Long = 0
        private set

    val connected: Boolean get() = client.connected
    val active: Boolean get() = client.active
    val roundTripMs: Double get() = client.roundTripAvgMs

    fun start() = client.connect()

    /** 画面を離れるとき: 通信を止める (再開は start)。 */
    fun stop() = client.close()

    fun release() {
        client.shutdown()
        encoder.release()
    }

    /** メモリ不足の通知を受けたとき: 作業用のメモリを手放す。 */
    fun trimMemory() = encoder.release()

    /**
     * カメラの 1 フレーム (RGBA、正立済み)。カメラのスレッドから毎フレーム呼ぶ。
     * 送信の条件 (接続中・ライブ・目標 fps・返事待ちの数) を満たすときだけ JPEG にして送る。送ったら true。
     */
    fun offerFrame(buffer: ByteBuffer, width: Int, height: Int, rowStride: Int, pixelStride: Int, nowMs: Long = System.currentTimeMillis()): Boolean {
        if (pixelStride != 4) return false
        if (!client.connected || !client.active || mode != "live" || frozen) return false
        rate.idle = motion.update(Luma.thumb16(buffer, width, height, rowStride, pixelStride, thumb), nowMs)
        if (!rate.shouldSend(nowMs, client.inFlight(nowMs))) return false
        val config = rate.config
        val jpeg = encoder.encode(buffer, width, height, rowStride, config.longSide, (config.jpegQuality * 100).roundToInt())
        if (client.sendFrame(Protocol.FRAME_LIVE, jpeg.data, 0, jpeg.length) < 0) return false
        rate.markSent(nowMs)
        synchronized(sentTimes) {
            sentTimes[sentCount % sentTimes.size] = nowMs
            sentCount++
        }
        return true
    }

    /** 直近 3 秒の送信レート (fps)。 */
    fun sendFps(nowMs: Long = System.currentTimeMillis()): Double = synchronized(sentTimes) {
        var n = 0
        var oldest = nowMs
        for (i in 0 until minOf(sentCount, sentTimes.size)) {
            val t = sentTimes[i]
            if (nowMs - t <= 3000) {
                n++
                if (t < oldest) oldest = t
            }
        }
        if (n < 2 || nowMs <= oldest) 0.0 else (n - 1) * 1000.0 / (nowMs - oldest)
    }

    /** スチル (JPEG) を送る。送れたら true。 */
    fun sendStill(jpeg: ByteArray): Boolean = client.sendFrame(Protocol.FRAME_STILL, jpeg) > 0

    /** スチル用の高画質カメラが使えない端末向け: ライブ用のフレームを縮小せずに JPEG にする。 */
    fun encodeStill(buffer: ByteBuffer, width: Int, height: Int, rowStride: Int): ByteArray {
        val jpeg = encoder.encode(buffer, width, height, rowStride, max(width, height), 92)
        return jpeg.data.copyOf(jpeg.length)
    }

    /** ライブへ戻る (サーバと PC の確認画面も戻る)。 */
    fun backToLive(): Boolean {
        frozen = false
        return client.requestLive()
    }

    fun reportStatus(status: Map<String, Any?>): Boolean = client.sendStatus(status)

    fun log(level: String, message: String): Boolean = client.sendLog(level, message)

    // ---- サーバからの通知 (通信のスレッドで呼ばれる)

    override fun onOpen() {
        motion.reset()
        post { ui.onConnection(Conn.CONNECTED, "") }
    }

    override fun onClosed(reason: String, willRetry: Boolean) {
        post { ui.onConnection(if (willRetry) Conn.LOST else Conn.FAILED, reason) }
    }

    override fun onMessage(message: ServerMessage) {
        when (message) {
            is ServerMessage.State -> {
                val changed = rate.config != message.config
                rate.config = message.config
                mode = message.mode
                spec = message.spec
                post {
                    if (changed) ui.onConfigChanged(message.config)
                    ui.onModeChanged(message.mode, message.spec)
                }
            }
            is ServerMessage.Result -> {
                if (message.mode == "live") {
                    if (frozen || mode != "live") return
                    lastResultAt = System.currentTimeMillis()
                    post { if (!frozen) ui.onCards(message.cards, false) }
                } else {
                    post {
                        stillCards = message.cards.toMutableList()
                        if (frozen) ui.onCards(stillCards.toList(), true)
                    }
                }
            }
            is ServerMessage.StillUpdate -> post {
                // 文字の読み取りなど、時間のかかる処理の結果が後から 1 枚ずつ届く
                if (message.index in stillCards.indices) {
                    stillCards[message.index] = message.card
                    if (frozen) ui.onCards(stillCards.toList(), true)
                }
            }
            is ServerMessage.Command -> if (message.action == "still") post { ui.onStillRequested() }
            is ServerMessage.Control -> {
                val active = message.active
                if (active != null) post { ui.onConnection(if (active) Conn.CONNECTED else Conn.STANDBY, message.message) }
            }
            is ServerMessage.Notice -> post { ui.onNotice(message.message) }
            is ServerMessage.StillDone, is ServerMessage.Unknown -> Unit
        }
    }
}
