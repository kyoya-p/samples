// 🤖 AI 作成 (Claude Fable 5.2): 接続情報 (QR の中身) の保存。アプリ専用の領域に置き、バックアップには含めない (マニフェストで除外)
package dev.bscs.camera

import android.content.Context
import dev.bscs.core.ConnectInfo

class ConnectionStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("connection", Context.MODE_PRIVATE)

    /** 保存してある接続先。なければ (または形式が壊れていれば) null。 */
    fun load(): ConnectInfo? = prefs.getString(KEY, null)?.let { accept(it) }

    fun save(text: String) {
        prefs.edit().putString(KEY, text.trim()).apply()
    }

    fun clear() {
        prefs.edit().clear().apply()
    }

    companion object {
        private const val KEY = "url"

        /** 接続先として受け入れる条件: 形式が正しい・LAN 内のアドレス・証明書のピンつき。 */
        fun accept(text: String): ConnectInfo? {
            val info = ConnectInfo.parse(text) ?: return null
            return if (info.isLocalAddress() && !info.pin.isNullOrEmpty()) info else null
        }
    }
}
