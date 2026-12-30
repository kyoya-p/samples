// 🤖 AI生成 (Claude Opus 5.6): 送信間隔の決定 (サーバ指示・端末の熱・電池・通信失敗)
package jp.local.bscouter

class Pacer(private val now: () -> Long) {
    @Volatile var serverIntervalMs = 100L
    @Volatile var thermal = 0            // PowerManager.THERMAL_STATUS_* (3 = SEVERE)
    @Volatile var battery = 100
    @Volatile var charging = true
    private var next = 0L
    private var failures = 0

    fun intervalMs(): Long {
        var ms = serverIntervalMs.coerceIn(33, 5_000)
        if (thermal >= 4) ms = maxOf(ms, 1_000) else if (thermal >= 3) ms = maxOf(ms, 333)
        if (battery <= 15 && !charging) ms = maxOf(ms, 200)
        return ms
    }

    /** 今のフレームを送るか。true を返した時点で次の予定時刻を進める。遅れは 250ms まで取り戻す。 */
    @Synchronized fun take(): Boolean {
        val t = now()
        if (t < next) return false
        if (next == 0L || t - next > 1_000) next = t      // 開始直後・長い中断の後はまとめ送りしない
        next = maxOf(next + intervalMs(), t - 250)
        return true
    }

    @Synchronized fun ok() { failures = 0 }

    /** 失敗のたびに待ち時間を倍にする (最大 8 秒)。 */
    @Synchronized fun failed(): Long {
        failures++
        val wait = (500L shl (failures - 1).coerceAtMost(4)).coerceAtMost(8_000)
        next = now() + wait
        return wait
    }
}
