// 🤖 AI 生成: 公式の Quint シミュレータが出したトレースと、この評価器の結果の突き合わせ
import engine.IntV
import engine.Json
import engine.Value
import engine.firstDiff
import engine.fromJson

/**
 * dir 内の *.itf.json (quint run --mbt --out-itf の出力) を読み、各状態について次を比べる:
 *   先頭の状態       initial(seed) と st
 *   2 番目以降       nextState(前の st, choices(前の st)[i]) と st (選択なしの時は前の st と同じ)
 *   observe がある時 observe(st) と obs
 * 戻り値は食い違いの件数 (比較が 0 件なら 1)
 */
fun runCheck(irPath: String, dir: String): Int {
    val host = loadRules(irPath)
    val files = listDir(dir).filter { it.endsWith(".itf.json") }
    var states = 0
    var comparisons = 0
    var mismatches = 0
    var finished = 0
    var longest = 0

    fun compare(where: String, mine: () -> Value, official: Value) {
        comparisons++
        val diff = try {
            firstDiff(mine(), official)
        } catch (e: Exception) {
            "評価エラー: ${e.message}"
        }
        if (diff != null) {
            mismatches++
            if (mismatches <= 5) println("MISMATCH $where  $diff")
        }
    }

    for (name in files) {
        val text = readTextFile("$dir/$name")
        val itf = (if (text == null) null else Json.parse(text)) as? Map<*, *>
        val list = itf?.get("states") as? List<*>
        if (list == null) {
            println("MISMATCH $name: トレースが読めない")
            mismatches++
            continue
        }
        var prev: Value? = null
        var end = -1
        for (k in list.indices) {
            val st = list[k] as Map<*, *>
            val cur = fromJson(st["st"])
            val picks = st["mbt::nondetPicks"] as? Map<*, *>
            fun pick(key: String): Long? {
                val p = picks?.get(key) as? Map<*, *> ?: return null
                if (p["tag"] != "Some") return null
                return (fromJson(p["value"]) as? IntV)?.v
            }
            val before = prev
            if (before == null) {
                val seed = pick("seed")
                if (seed != null) compare("$name[0] initial($seed)", { host.initial(seed) }, cur)
            } else {
                val i = pick("i")
                if (i != null) {
                    compare("$name[$k] nextState(choice $i)", { host.next(before, host.choices(before)[i.toInt()]) }, cur)
                } else {
                    compare("$name[$k] 変化なし", { before }, cur)
                }
            }
            if (host.rules.has("observe") && st.containsKey("obs")) {
                compare("$name[$k] observe", { host.rules.call("observe", listOf(cur)) }, fromJson(st["obs"]))
            }
            if (end < 0 && host.actor(cur) < 0) end = k
            prev = cur
            states++
        }
        if (end >= 0) {
            finished++
            if (end > longest) longest = end
        }
    }
    println(
        "check ${host.name}: traces=${files.size} states=$states comparisons=$comparisons " +
            "mismatches=$mismatches finished=$finished longest=$longest"
    )
    return if (comparisons == 0) 1 else mismatches
}
