// 🤖 AI生成 (Claude Opus 5.6): 接続情報 (PC 側の QR に含まれる bscouter://pair?...)
package jp.local.bscouter

import java.net.InetAddress
import java.net.URI
import java.net.URLDecoder

data class PairInfo(val host: String, val port: Int, val token: String, val fingerprint: String) {
    fun toUri() = "bscouter://pair?h=$host&p=$port&t=${java.net.URLEncoder.encode(token, "UTF-8")}&fp=$fingerprint"

    companion object {
        /** 形式が違うもの、LAN 以外の宛先は拒否 (映像を外部へ送らせる偽リンクへの対策)。 */
        fun parse(text: String): PairInfo? = runCatching {
            val u = URI(text.trim())
            require(u.scheme == "bscouter" && u.host == "pair")
            val q = u.rawQuery.split("&").associate { it.substringBefore("=") to URLDecoder.decode(it.substringAfter("=", ""), "UTF-8") }
            val host = q.getValue("h")
            require(host.matches(Regex("""\d{1,3}(\.\d{1,3}){3}""")))
            val a = InetAddress.getByName(host)
            require(a.isSiteLocalAddress || a.isLoopbackAddress || a.isLinkLocalAddress)
            val fp = q.getValue("fp").lowercase()
            require(fp.matches(Regex("[0-9a-f]{64}")))
            val port = q.getValue("p").toInt()
            require(port in 1..65535 && q.getValue("t").length >= 16)
            PairInfo(host, port, q.getValue("t"), fp)
        }.getOrNull()
    }
}
