// 🤖 AI 作成 (Claude Fable 5.2): 送信フレームレートの制御 (目標 fps・動きなし時の間引き・発熱と電池残量への配慮・渋滞の回避)
package dev.bscs.core

/**
 * いつフレームを送るかを決める。
 *  - 通常はサーバ指定の fps (既定 10)
 *  - 画面に動きがない間は idleFps まで落とす
 *  - 端末が熱い / 電池が少ないときは上限を下げる
 *  - サーバの返事待ちが maxInFlight 枚に達したら送らない (遅れを溜めない)
 */
class RateController(var config: CameraConfig = CameraConfig()) {
    /** Android の PowerManager.THERMAL_STATUS_* と同じ値 (0 なし, 1 軽度, 2 中度, 3 重度, 4 以上は危険)。 */
    var thermalStatus: Int = 0
    var batteryFraction: Double? = null
    var charging: Boolean = false
    /** 端末が省電力モード (バッテリーセーバー) か。 */
    var powerSave: Boolean = false
    /** OS からメモリ不足を知らされた直後か (しばらく送信を控えめにする)。 */
    var lowMemory: Boolean = false
    var idle: Boolean = false
    private var lastSentMs: Long = Long.MIN_VALUE

    fun effectiveFps(): Double {
        var fps = config.fps
        when {
            thermalStatus >= 3 -> fps = minOf(fps, 2.0)
            thermalStatus == 2 -> fps = minOf(fps, 5.0)
        }
        val battery = batteryFraction
        if (battery != null && !charging && battery < 0.15) fps = minOf(fps, 5.0)
        if (powerSave && !charging) fps = minOf(fps, 5.0)
        if (lowMemory) fps = minOf(fps, 5.0)
        if (idle) fps = minOf(fps, config.idleFps)
        return maxOf(fps, 0.2)
    }

    /** 省電力の理由 (画面表示用)。通常なら空。 */
    fun throttleReason(): String = when {
        thermalStatus >= 3 -> "高温のため低速"
        thermalStatus == 2 -> "発熱のため減速"
        batteryFraction?.let { !charging && it < 0.15 } == true -> "電池残量が少ないため減速"
        powerSave && !charging -> "省電力モードのため減速"
        lowMemory -> "メモリ不足のため減速"
        idle -> "動きなし (省電力)"
        else -> ""
    }

    fun shouldSend(nowMs: Long, inFlight: Int): Boolean {
        if (inFlight >= config.maxInFlight) return false
        if (lastSentMs == Long.MIN_VALUE) return true
        // 端末のフレーム間隔のゆらぎで 1 枚ずつ取りこぼさないよう、間隔に 1 割の余裕を持たせる
        return nowMs - lastSentMs >= (1000.0 / effectiveFps()) * 0.9
    }

    fun markSent(nowMs: Long) {
        lastSentMs = nowMs
    }
}

/**
 * 16x16 の濃淡画像を前回と比べ、変化のない状態が続いたら「動きなし」と判定する。
 * 全体の平均の差が threshold を超えるか、cellDelta を超えて変わったマスが cellCount 個以上あれば「変化あり」
 * (カード 1 枚を置いただけの小さな変化も拾うため)。
 */
class MotionDetector(
    private val threshold: Double = 2.5,
    private val idleAfterMs: Long = 2000,
    private val cellDelta: Int = 16,
    private val cellCount: Int = 3,
) {
    private var last: ByteArray? = null
    private var lastChangeMs: Long = 0
    var idle: Boolean = false
        private set

    fun update(thumb: ByteArray, nowMs: Long): Boolean {
        val prev = last
        var changed = true
        if (prev != null && prev.size == thumb.size && thumb.isNotEmpty()) {
            var sum = 0L
            var cells = 0
            for (i in thumb.indices) {
                val d = Math.abs((thumb[i].toInt() and 0xff) - (prev[i].toInt() and 0xff))
                sum += d
                if (d > cellDelta) cells++
            }
            changed = sum.toDouble() / thumb.size > threshold || cells >= cellCount
        }
        if (prev == null || prev.size != thumb.size) last = thumb.copyOf() else System.arraycopy(thumb, 0, prev, 0, thumb.size)
        if (changed) {
            lastChangeMs = nowMs
            idle = false
        } else if (nowMs - lastChangeMs > idleAfterMs) {
            idle = true
        }
        return idle
    }

    fun reset() {
        last = null
        idle = false
    }
}

/** 画像を画面へ「全体が収まるように」表示したときの位置合わせ (重ね描きの座標変換)。 */
object OverlayMath {
    /** 戻り値: (左, 上, 幅, 高さ)。 */
    fun fitCenter(viewW: Float, viewH: Float, imageW: Float, imageH: Float): FloatArray {
        if (viewW <= 0f || viewH <= 0f || imageW <= 0f || imageH <= 0f) return floatArrayOf(0f, 0f, viewW, viewH)
        val scale = minOf(viewW / imageW, viewH / imageH)
        val w = imageW * scale
        val h = imageH * scale
        return floatArrayOf((viewW - w) / 2f, (viewH - h) / 2f, w, h)
    }

    /** 0〜1 の 4 点 (x0,y0,..) を表示領域の座標へ移す。 */
    fun mapQuad(quad: FloatArray, rect: FloatArray): FloatArray {
        val out = FloatArray(quad.size)
        for (i in quad.indices step 2) {
            out[i] = rect[0] + quad[i] * rect[2]
            out[i + 1] = rect[1] + quad[i + 1] * rect[3]
        }
        return out
    }
}
