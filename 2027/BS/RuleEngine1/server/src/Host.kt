// 🤖 AI 生成: ルール (Quint) の呼び出し口
import engine.BoolV
import engine.EvalError
import engine.IntV
import engine.Json
import engine.ListV
import engine.RecV
import engine.Rules
import engine.Value
import engine.recGet
import engine.show

/**
 * 評価値の入力の大きさ (ルールの encodeShape)。
 * 札 1 枚ぶんの入力は [cats の各分類の 1-of-N][sets の各分類の個数][nums] を並べた長さ dim の列。
 */
class Shape(val zones: Int, val cats: IntArray, val sets: IntArray, val nums: Int, val globals: Int) {
    val catOffset = IntArray(cats.size)
    val setOffset = IntArray(sets.size)
    val numOffset: Int
    val dim: Int

    init {
        var p = 0
        for (i in cats.indices) {
            catOffset[i] = p
            p += cats[i]
        }
        for (i in sets.indices) {
            setOffset[i] = p
            p += sets[i]
        }
        numOffset = p
        dim = p + nums
    }

    fun same(o: Shape): Boolean =
        zones == o.zones && nums == o.nums && globals == o.globals &&
            cats.contentEquals(o.cats) && sets.contentEquals(o.sets)

    fun toJson(): Map<String, Any?> = linkedMapOf(
        "zones" to zones.toLong(), "cats" to cats.map { it.toLong() }, "sets" to sets.map { it.toLong() },
        "nums" to nums.toLong(), "globals" to globals.toLong()
    )
}

/**
 * 局面 1 つぶんの評価値の入力 (ルールの encode の結果)。
 * 札 t について zone[t] が置き場、index[t] / value[t] が「入力の位置と値」の組 (値が 0 の分類の位置は持たない)。
 */
class Enc(val globals: DoubleArray, val zone: IntArray, val index: Array<IntArray>, val value: Array<DoubleArray>)

/** 札 1 枚ぶんの変換の結果 (置き場と、入力の位置と値の組) */
private class TokenInput(val shape: Shape, val zone: Int, val index: IntArray, val value: DoubleArray)

/** ルールが用意する定義 (initial / choices / nextState / actor / winner / repeated / needsGain / seen / encode / features / view / describe / determinize) を呼ぶ */
class RuleHost(val rules: Rules) {
    val name: String get() = rules.main
    val hasFeatures: Boolean = rules.has("features")
    val hasEncode: Boolean = rules.has("encode") && rules.has("encodeShape")
    val hasDeterminize: Boolean = rules.has("determinize")
    private val hasRepeated: Boolean = rules.has("repeated")
    private val hasNeedsGain: Boolean = rules.has("needsGain")
    private val hasSeen: Boolean = rules.has("seen")

    /** ルールが evaluationOnly = true を定義しているか (評価専用。人が操作する対戦では起動しない) */
    val evaluationOnly: Boolean by lazy {
        rules.has("evaluationOnly") && (rules.call("evaluationOnly", emptyList()) as? BoolV)?.v == true
    }

    /** encodeShape (定義が無ければ null) */
    val shape: Shape? by lazy { if (hasEncode) readShape() else null }

    fun initial(seed: Long): Value = rules.call("initial", listOf(IntV(seed)))

    fun choices(s: Value): List<Value> = items("choices", rules.call("choices", listOf(s)))

    fun next(s: Value, c: Value): Value = rules.call("nextState", listOf(s, c))

    fun actor(s: Value): Int = intOf("actor", rules.call("actor", listOf(s)))

    fun winner(s: Value): Int = intOf("winner", rules.call("winner", listOf(s)))

    /** 局面 s が、すでに現れた局面と同じか (同一局面)。ルールに repeated の定義が無ければ、どの局面も false */
    fun repeated(s: Value): Boolean {
        if (!hasRepeated) return false
        return ((rules.call("repeated", listOf(s)) as? BoolV) ?: throw EvalError("repeated が真偽値ではない")).v
    }

    /** 選択肢 c が、PC は評価値が今の局面より上がる時だけ選ぶものか。ルールに needsGain の定義が無ければ、どの選択肢も false */
    fun needsGain(c: Value): Boolean {
        if (!hasNeedsGain) return false
        return ((rules.call("needsGain", listOf(c)) as? BoolV) ?: throw EvalError("needsGain が真偽値ではない")).v
    }

    /** 局面 s を、選ぶ番の席が見終えた形にしたもの (今の局面の評価値は、これから計算する)。ルールに seen の定義が無ければ s のまま */
    fun seen(s: Value): Value = if (hasSeen) rules.call("seen", listOf(s)) else s

    /** 集計した数値の入力 (ロジスティック回帰用)。先頭は定数項 1.0 */
    fun features(s: Value, seat: Int): DoubleArray {
        val list = items("features", rules.call("features", listOf(s, IntV(seat.toLong()))))
        val x = DoubleArray(list.size + 1)
        x[0] = 1.0
        for (i in list.indices) x[i + 1] = intOf("features の要素", list[i]).toDouble()
        return x
    }

    /** 札ごとの入力 (集合を入力にする NN 用)。encodeShape に収まらない値はエラー */
    fun encode(s: Value, seat: Int): Enc {
        val sh = shape ?: throw EvalError("ルールに encode / encodeShape の定義が無い")
        val r = rules.call("encode", listOf(s, IntV(seat.toLong())))
        val gs = items("encode の globals", recGet(r, "globals"))
        if (gs.size != sh.globals) throw EvalError("encode の globals の個数 (${gs.size}) が encodeShape (${sh.globals}) と違う")
        val globals = DoubleArray(gs.size) { intOf("globals の要素", gs[it]).toDouble() }
        val tokens = items("encode の tokens", recGet(r, "tokens"))
        val zone = IntArray(tokens.size)
        val index = ArrayList<IntArray>(tokens.size)
        val value = ArrayList<DoubleArray>(tokens.size)
        for (t in tokens.indices) {
            // ルールの表から取り出した (何度も出てくる) 札は、最初の 1 回だけ変換して、同じ配列を使い回す。
            // 学習のデータも同じ配列を指すので、覚えておく局面が多くてもメモリーが増えない
            val rec = tokens[t] as? RecV
            val kept = rec?.memo as? TokenInput
            val x = if (kept != null && kept.shape === sh) kept else tokenInput(tokens[t], sh)
            rec?.memo = x
            zone[t] = x.zone
            index.add(x.index)
            value.add(x.value)
        }
        return Enc(globals, zone, index.toTypedArray(), value.toTypedArray())
    }

    /** 札 1 枚ぶんの変換。encodeShape に収まらない値はエラー */
    private fun tokenInput(tok: Value, sh: Shape): TokenInput {
        val z = intOf("zone", recGet(tok, "zone"))
        if (z < 0 || z >= sh.zones) throw EvalError("zone ($z) が encodeShape の範囲外")
        val cats = items("cats", recGet(tok, "cats"))
        val sets = items("sets", recGet(tok, "sets"))
        val nums = items("nums", recGet(tok, "nums"))
        if (cats.size != sh.cats.size || sets.size != sh.sets.size || nums.size != sh.nums) {
            throw EvalError("cats / sets / nums の個数が encodeShape と違う")
        }
        val setItems = sets.map { items("sets の要素", it) }
        var count = cats.size + nums.size
        for (l in setItems) count += l.size
        val idx = IntArray(count)
        val vals = DoubleArray(count)
        var p = 0
        for (i in cats.indices) {
            val c = intOf("cats の要素", cats[i])
            if (c < 0 || c >= sh.cats[i]) throw EvalError("cats[$i] ($c) が encodeShape の範囲外")
            idx[p] = sh.catOffset[i] + c
            vals[p++] = 1.0
        }
        for (i in setItems.indices) {
            for (x in setItems[i]) {
                val c = intOf("sets の要素", x)
                if (c < 0 || c >= sh.sets[i]) throw EvalError("sets[$i] ($c) が encodeShape の範囲外")
                idx[p] = sh.setOffset[i] + c
                vals[p++] = 1.0
            }
        }
        for (i in nums.indices) {
            idx[p] = sh.numOffset + i
            vals[p++] = intOf("nums の要素", nums[i]).toDouble()
        }
        return TokenInput(sh, z, idx, vals)
    }

    /** 席 seat から見えない部分を並べ直した局面 (2 手以上の先読み用) */
    fun determinize(s: Value, seat: Int, seed: Long): Value =
        rules.call("determinize", listOf(s, IntV(seat.toLong()), IntV(seed)))

    fun view(s: Value, viewer: Int): Value = rules.call("view", listOf(s, IntV(viewer.toLong())))

    fun describe(s: Value, c: Value): Value = rules.call("describe", listOf(s, c))

    private fun readShape(): Shape {
        val r = rules.call("encodeShape", emptyList())
        fun ints(name: String): IntArray {
            val l = items("encodeShape の $name", recGet(r, name))
            return IntArray(l.size) { intOf("encodeShape の $name", l[it]) }
        }
        val sh = Shape(
            intOf("encodeShape の zones", recGet(r, "zones")), ints("cats"), ints("sets"),
            intOf("encodeShape の nums", recGet(r, "nums")), intOf("encodeShape の globals", recGet(r, "globals"))
        )
        if (sh.zones < 1 || sh.nums < 0 || sh.globals < 0 || sh.cats.any { it < 1 } || sh.sets.any { it < 1 }) {
            throw EvalError("encodeShape の値が不正")
        }
        return sh
    }

    private fun items(what: String, v: Value): List<Value> =
        (v as? ListV)?.items ?: throw EvalError("$what がリストではない: ${show(v)}")

    private fun intOf(what: String, v: Value): Int =
        ((v as? IntV) ?: throw EvalError("$what が整数ではない: ${show(v)}")).v.toInt()
}

fun loadRules(path: String): RuleHost {
    val text = readTextFile(path) ?: throw EvalError("ルールが読めない: $path")
    val host = RuleHost(Rules(Json.parse(text)))
    for (need in listOf("initial", "choices", "nextState", "actor", "winner")) {
        if (!host.rules.has(need)) throw EvalError("ルールに $need の定義が無い: $path")
    }
    return host
}
