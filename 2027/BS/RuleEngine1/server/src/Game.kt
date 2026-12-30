// 🤖 AI 生成: 対戦 1 局の進行 (人と PC の対戦、または PC 同士の自動進行)
import engine.Json
import engine.Value
import engine.toJson
import kotlin.random.Random
import kotlin.time.TimeMark
import kotlin.time.TimeSource

/** {text, nums} の {0} {1} … を nums の値で置き換えた文字 */
private fun plainText(t: Any?): String {
    val m = t as? Map<*, *> ?: return ""
    var s = m["text"] as? String ?: return ""
    val nums = m["nums"] as? List<*> ?: emptyList<Any?>()
    for (i in nums.indices) s = s.replace("{$i}", nums[i].toString())
    return s
}

/** 盤面 view の中の、表向きで id が同じカードの表示名 (無ければ null) */
private fun cardNameIn(view: Any?, id: Long): String? {
    val sides = (view as? Map<*, *>)?.get("sides") as? List<*> ?: return null
    for (side in sides) {
        val zones = (side as? Map<*, *>)?.get("zones") as? List<*> ?: continue
        for (zone in zones) {
            val items = (zone as? Map<*, *>)?.get("items") as? List<*> ?: continue
            for (item in items) {
                val m = item as? Map<*, *> ?: continue
                if ((m["id"] as? Number)?.toLong() == id && m["face"] == true) return plainText(m["label"])
            }
        }
    }
    return null
}

/**
 * 選択肢の表示 desc ({label: {text, nums}, item}) の表示名にある {card} を、item のカードの名前に置き換えたもの。
 * 名前は、盤面 view にある表向きのカードの表示名から取る (ルールの中では文字をつなげられないため、ここで差し込む)。
 * {card} が無ければ desc をそのまま返す。カードが見つからない時は「カード」にする。
 */
private fun withCardName(desc: Any?, view: Any?): Any? {
    val d = desc as? Map<*, *> ?: return desc
    val label = d["label"] as? Map<*, *> ?: return desc
    val text = label["text"] as? String ?: return desc
    if (!text.contains("{card}")) return desc
    val id = (d["item"] as? Number)?.toLong() ?: -1L
    val name = (if (id < 0) null else cardNameIn(view, id)) ?: "カード"
    val newLabel = LinkedHashMap<String, Any?>()
    for ((k, v) in label) newLabel[k.toString()] = v
    newLabel["text"] = text.replace("{card}", name)
    val out = LinkedHashMap<String, Any?>()
    for ((k, v) in d) out[k.toString()] = v
    out["label"] = newLabel
    return out
}

/** 自動進行で選ばれた 1 手ぶんの記録。label は選択肢の表示名 ({text, nums})、value は選んだ席から見た評価値 */
private class Move(val seat: Int, val label: Any?, val value: Double)

/**
 * watch が false (人と PC の対戦): 席 0 が人、席 1 が PC。
 * watch が true (PC 同士の自動進行): 両方の席が PC。人の操作は受け付けない。
 *   決着したら nextMs ミリ秒おいて、次の対戦を自分で始める (エラーで止まった時は始めない)。
 * PC は評価値 (学習したパラメータから計算。search の指定で先読みする) が最大の選択肢を選ぶ。同点は無作為。
 * 同一局面になる選択肢 (配信の "repeat": true) と、評価値が今の局面より上がらないコアの移動など (配信の "noGain": true) は、PC は選ばない。人は選べる。
 * 人の選択肢にも同じ方法で評価値を付けて配信する。自動進行では、選ぶ番の席の選択肢と評価値、選ばれた手の一覧も配信する。
 * 配信する選択肢と手の表示名にある {card} は、対応するカードの名前に置き換える (withCardName)。
 */
class Game(
    private val host: RuleHost,
    private val model: Model?,
    private val aiDelayMs: Int,
    private val search: SearchOptions,
    val watch: Boolean = false,
    private val nextMs: Int = 5000
) {
    /** 人の席 (自動進行では -1 = 人の席なし) */
    val humanSeat = if (watch) -1 else 0
    var gameNo = 0
        private set
    var version = 0
        private set
    private var state: Value? = null
    private var actor = -1
    private var winner = -1
    private var scored: List<Scored> = emptyList()
    /** 今の局面を、選ぶ番の席から見た評価値 (先読みなし)。選ぶ番が無ければ null */
    private var now: Double? = null
    private var error: String? = null
    private var aiStart: TimeMark? = null
    private var endedAt: TimeMark? = null
    private val moves = ArrayList<Move>()
    private var cachedVersion = -1
    private var cachedJson = ""

    val aiPending: Boolean get() = aiStart != null

    fun newGame(seed: Long?) {
        gameNo++
        error = null
        moves.clear()
        try {
            enter(host.initial(seed ?: Random.nextLong(1L shl 30)))
        } catch (e: Exception) {
            fail(e)
        }
    }

    /** 人の選択。成功なら null、失敗なら理由 */
    fun choose(atVersion: Int, index: Int): String? {
        if (watch) return "PC 同士の自動進行では操作できない"
        if (atVersion != version) return "盤面が更新されている"
        if (actor != humanSeat) return "選ぶ番ではない"
        if (index < 0 || index >= scored.size) return "選択肢の番号が範囲外"
        try {
            enter(scored[index].next)
        } catch (e: Exception) {
            fail(e)
        }
        return null
    }

    /**
     * PC の番なら、待ち時間が過ぎた時点で 1 手進める。
     * 自動進行で決着済みなら、待ち時間が過ぎた時点で次の対戦を始める。局面が変わったら true
     */
    fun tick(): Boolean {
        val start = aiStart
        if (start == null) {
            val ended = endedAt ?: return false
            if (ended.elapsedNow().inWholeMilliseconds < nextMs) return false
            newGame(null)
            return true
        }
        if (start.elapsedNow().inWholeMilliseconds < aiDelayMs) return false
        try {
            val pick = scored[bestIndex(scored) { Random.nextDouble() }]
            if (watch) {
                val s = state
                if (s != null) {
                    val desc = withCardName(toJson(host.describe(s, pick.choice)), watchView(s)) as? Map<*, *>
                    moves.add(Move(actor, desc?.get("label"), pick.value))
                }
            }
            enter(pick.next)
        } catch (e: Exception) {
            fail(e)
        }
        return true
    }

    private fun enter(next: Value) {
        state = next
        actor = host.actor(next)
        winner = host.winner(next)
        scored = emptyList()   // 次の行がエラーになった時に、前の局面の選択肢を残さない
        now = null
        now = if (actor >= 0) currentValue(host, model, next) else null
        scored = searchChoices(host, model, next, search, humanSeat) { Random.nextLong(1L shl 30) }
        aiStart = if (actor >= 0 && actor != humanSeat && scored.isNotEmpty()) TimeSource.Monotonic.markNow() else null
        // 自動進行: 選ぶ手が無くなったら (決着など)、次の対戦までの待ち時間を計り始める
        endedAt = if (watch && aiStart == null) TimeSource.Monotonic.markNow() else null
        version++
    }

    private fun fail(e: Exception) {
        error = e.message ?: "エラー"
        aiStart = null
        endedAt = null
        version++
    }

    /**
     * 自動進行の表示用の盤面。席 1 の側 (sides[1]) は席 1 から見た内容、それ以外は席 0 から見た内容にする
     * (どちらの席の手札も、持ち主から見た形で出る)。ルールの view は、sides を席の順に並べる約束。
     */
    private fun watchView(s: Value): Any? {
        val v0 = toJson(host.view(s, 0))
        val m0 = v0 as? Map<*, *> ?: return v0
        val sides0 = m0["sides"] as? List<*> ?: return v0
        val sides1 = (toJson(host.view(s, 1)) as? Map<*, *>)?.get("sides") as? List<*> ?: return v0
        val out = LinkedHashMap<String, Any?>()
        for ((k, v) in m0) out[k.toString()] = v
        out["sides"] = sides0.indices.map { if (it == 1 && it < sides1.size) sides1[it] else sides0[it] }
        return out
    }

    /**
     * 画面へ配信する内容。人と PC の対戦では人の席から見た盤面と、人の番の選択肢。now は、選択肢を出す時の、今の局面の評価値 (先読みなし)。
     * 自動進行では watchView の盤面、選ぶ番の席の選択肢、加えて "watch": true と
     * "moves": [{"seat": 選んだ席, "label": 選択肢の表示名, "value": 選んだ席から見た評価値}] (その対戦で選ばれた手。古い順)
     */
    fun snapshotJson(): String {
        if (cachedVersion == version) return cachedJson
        val j = LinkedHashMap<String, Any?>()
        j["game"] = gameNo
        j["version"] = version
        j["seat"] = humanSeat
        j["actor"] = actor
        j["winner"] = winner
        j["over"] = actor < 0
        var err = error
        val s = state
        var view: Any? = null
        var choices: List<Any?> = emptyList()
        if (s != null) {
            try {
                view = if (watch) watchView(s) else toJson(host.view(s, humanSeat))
                if (actor >= 0 && (watch || actor == humanSeat)) {
                    choices = scored.indices.map { i ->
                        val c = LinkedHashMap<String, Any?>()
                        c["index"] = i
                        c["desc"] = withCardName(toJson(host.describe(s, scored[i].choice)), view)
                        c["value"] = scored[i].value
                        c["repeat"] = scored[i].repeat
                        c["noGain"] = scored[i].noGain
                        c
                    }
                }
            } catch (e: Exception) {
                err = err ?: (e.message ?: "エラー")
            }
        }
        j["view"] = view
        j["choices"] = choices
        j["now"] = if (choices.isEmpty()) null else now
        j["error"] = err
        if (watch) {
            j["watch"] = true
            j["moves"] = moves.map {
                val m = LinkedHashMap<String, Any?>()
                m["seat"] = it.seat
                m["label"] = it.label
                m["value"] = it.value
                m
            }
        }
        cachedJson = Json.stringify(j)
        cachedVersion = version
        return cachedJson
    }
}
