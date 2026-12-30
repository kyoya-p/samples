// 🤖 AI 作成 (Claude Fable 5.2): 速度の検査で使う、PC の混み具合の確認 (認識サーバの診断 API から読む)
// 同じ内容を core/src/test/kotlin/dev/bscs/core/LoadGate.kt にも置いている (試験コードはモジュール間で共有していないため)
package dev.bscs.camera

import dev.bscs.core.MiniJson
import java.net.HttpURLConnection
import java.net.URI

/**
 * この PC はほかの作業と共用で、ほかの処理が CPU を使い切っていることがある。そのあいだは速さを確かめられないので、
 * 速度の検査は、静かになるのを少し待ってから測り、目標に届かなければ 3 回まで測る。
 * 測った区間は標準出力に書く。目標に届かなかったときに「PC が混んでいたか」は、呼び出し側 (tests/test_android.py) が
 * 区間ごとの CPU 使用率から判定する (Gradle を直接実行した場合は、届かなければそのまま失敗になる)。
 */
internal class LoadGate(private val http: String) {
    /** 直近 2 秒の、認識サーバ以外が使った CPU の割合 (%, 全コアの合計を 100 とする)。読めなければ null。 */
    fun othersPct(): Double? = try {
        val conn = URI("$http/api/diag/summary").toURL().openConnection() as HttpURLConnection
        conn.connectTimeout = 3000
        conn.readTimeout = 5000
        val body = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
        val load = (MiniJson.parseObject(body)["system"] as? Map<*, *>)?.get("load") as? Map<*, *>
        val rows = (load?.get("history") as? List<*>).orEmpty().takeLast(2).mapNotNull { it as? List<*> }
        if (rows.size < 2) null else rows.maxOf { (it[1] as Double) - (it[2] as Double) }
    } catch (e: Exception) {
        null
    }

    /** ほかの処理が静かになる (QUIET_PCT 未満) まで待つ。最長 maxWaitMs。待つあいだ pump を 0.1 秒ごとに呼ぶ。 */
    fun waitQuiet(maxWaitMs: Long = 40_000, pump: () -> Unit = {}) {
        val end = System.currentTimeMillis() + maxWaitMs
        while (true) {
            repeat(10) { pump(); Thread.sleep(100) }
            val others = othersPct() ?: return                      // 測れない環境では待たない
            if (others < QUIET_PCT || System.currentTimeMillis() >= end) return
        }
    }

    companion object {
        const val QUIET_PCT = 30.0
        /** 速度の目標に届かなかった失敗の目印 (tests/test_android.py が、混み具合を見て扱いを決める)。 */
        const val SPEED_MARK = "[速度]"

        /** 測った区間を記録する (時刻は epoch ミリ秒)。 */
        fun report(test: String, attempt: Int, startMs: Long, endMs: Long, reached: Boolean) =
            println("speed-window: test=$test attempt=$attempt start=$startMs end=$endMs reached=$reached")
    }
}
