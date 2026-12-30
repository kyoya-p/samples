// 🤖[AI 生成 (Claude)]
package jp.bsscouter.core

/** 端末の熱状態 (Android の PowerManager.THERMAL_STATUS_* に対応する粗い区分) */
enum class Thermal { NORMAL, MODERATE, SEVERE, CRITICAL }

/**
 * 送信間隔の制御。サーバの推奨値を基準に、電池残量と発熱で間引く。
 * 同時に送る要求は 1 つだけなので、処理が遅い時は自然にフレームが捨てられる。
 */
class FramePacer(private val targetIntervalMs: Long = 100) {
    var powerSave = true
    var serverSuggestedMs: Long = targetIntervalMs
    var batteryPercent = 100
    var charging = false
    var thermal = Thermal.NORMAL
    private var lastSentAt = Long.MIN_VALUE / 2

    fun intervalMs(): Long {
        var interval = if (powerSave) maxOf(targetIntervalMs, serverSuggestedMs) else targetIntervalMs
        if (powerSave && !charging && batteryPercent < 20) interval = maxOf(interval, 500)
        interval = when (thermal) {
            Thermal.NORMAL -> interval
            Thermal.MODERATE -> maxOf(interval, 200)
            Thermal.SEVERE -> maxOf(interval, 500)
            Thermal.CRITICAL -> maxOf(interval, 2000)
        }
        return interval
    }

    /** true を返した時は送信時刻を記録する */
    fun tryAcquire(nowMs: Long): Boolean {
        if (nowMs - lastSentAt < intervalMs()) return false
        lastSentAt = nowMs
        return true
    }
}
