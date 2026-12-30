// 🤖 AI 生成: 学習したパラメータと、そこからの評価値の計算
import engine.EvalError
import engine.Json
import engine.Value
import kotlin.math.exp

/** 学習したパラメータ。kind で計算方法が決まる */
abstract class Model(val rule: String, val meta: Map<String, Any?>) {
    abstract val kind: String

    /** 決着していない局面 s を席 seat から見た評価値 (その席が勝つ見込み。0〜1) */
    abstract fun value(host: RuleHost, s: Value, seat: Int): Double

    /** 保存する内容 (rule / kind / meta 以外) */
    abstract fun body(): Map<String, Any?>

    abstract fun withMeta(meta: Map<String, Any?>): Model

    fun summary(): String {
        val vs = meta["vsRandom"] as? Map<*, *>
        return "kind=$kind games=${meta["games"]} vsRandom=${vs?.get("wins")}/${vs?.get("games")}"
    }
}

/**
 * 札の集まりを入力にするニューラルネットワーク (kind = "set")。入力はルールの encode。
 */
class SetModel(rule: String, val net: SetNet, meta: Map<String, Any?>) : Model(rule, meta) {
    override val kind: String get() = "set"

    override fun value(host: RuleHost, s: Value, seat: Int): Double {
        val sh = host.shape ?: throw EvalError("ルールに encode / encodeShape の定義が無い")
        if (!sh.same(net.shape)) throw EvalError("パラメータの入力の大きさがルールの encodeShape と違う")
        return net.predict(host.encode(s, seat))
    }

    override fun body(): Map<String, Any?> = linkedMapOf(
        "shape" to net.shape.toJson(),
        "hidden" to net.hidden.toLong(),
        "hidden2" to net.hidden2.toLong(),
        "pool" to (if (net.useMax) "sum+max" else "sum"),
        "numMean" to net.numMean.toList(),
        "numStd" to net.numStd.toList(),
        "globalMean" to net.globalMean.toList(),
        "globalStd" to net.globalStd.toList(),
        "zoneScale" to net.zoneScale.toList(),
        "weights" to net.w.toList()
    )

    override fun withMeta(meta: Map<String, Any?>): Model = SetModel(rule, net, meta)
}

/**
 * ロジスティック回帰 (kind = "linear")。入力はルールの features。比較用。
 * weights[0] は定数項、weights[i] は features の i 番目 (1 始まり) の重み。
 * 評価値 = 1 / (1 + exp(-Σ weights[i] * x[i]))
 */
class LinearModel(rule: String, val weights: DoubleArray, meta: Map<String, Any?>) : Model(rule, meta) {
    override val kind: String get() = "linear"

    fun predict(x: DoubleArray): Double {
        if (x.size != weights.size) {
            throw EvalError("features の個数 (${x.size - 1}) がパラメータ (${weights.size - 1}) と違う")
        }
        var z = 0.0
        for (i in x.indices) z += weights[i] * x[i]
        return 1.0 / (1.0 + exp(-z))
    }

    override fun value(host: RuleHost, s: Value, seat: Int): Double {
        if (!host.hasFeatures) throw EvalError("ルールに features の定義が無い")
        return predict(host.features(s, seat))
    }

    override fun body(): Map<String, Any?> = linkedMapOf("weights" to weights.toList())

    override fun withMeta(meta: Map<String, Any?>): Model = LinearModel(rule, weights, meta)
}

/**
 * パラメータなし (kind = "none")。学習に使える局面が 1 つも無かった時に train が書き出す。
 * 評価値は、決着していない局面すべて 0.5 (パラメータを渡さない時と同じ)。
 */
class NoneModel(rule: String, meta: Map<String, Any?>) : Model(rule, meta) {
    override val kind: String get() = "none"

    override fun value(host: RuleHost, s: Value, seat: Int): Double = 0.5

    override fun body(): Map<String, Any?> = emptyMap()

    override fun withMeta(meta: Map<String, Any?>): Model = NoneModel(rule, meta)
}

/** 選択肢と、選んだ後の局面と、評価値 */
class Scored(val choice: Value, val next: Value, val value: Double)

/**
 * 局面 s を席 seat から見た評価値。
 * 決着済みなら勝ち 1 / 負け 0 / 引き分け 0.5。それ以外は学習したパラメータから計算 (無ければ 0.5)。
 */
fun valueOf(host: RuleHost, model: Model?, s: Value, seat: Int): Double {
    if (host.actor(s) < 0) {
        val w = host.winner(s)
        return if (w == seat) 1.0 else if (w < 0) 0.5 else 0.0
    }
    if (model == null) return 0.5
    return model.value(host, s, seat)
}

/** 局面 s の選択肢それぞれに評価値を付ける (選ぶ番の席から見た、選んだ後の局面の評価値) */
fun scoreChoices(host: RuleHost, model: Model?, s: Value): List<Scored> {
    val seat = host.actor(s)
    if (seat < 0) return emptyList()
    return host.choices(s).map { c ->
        val n = host.next(s, c)
        Scored(c, n, valueOf(host, model, n, seat))
    }
}

/** 評価値が最大の選択肢の番号。同点は pick01 (0 以上 1 未満の乱数) で選ぶ */
fun bestIndex(scored: List<Scored>, pick01: () -> Double): Int {
    var best = -1.0
    var count = 0
    var chosen = -1
    for (i in scored.indices) {
        val v = scored[i].value
        if (v > best + 1e-12) {
            best = v
            count = 1
            chosen = i
        } else if (v >= best - 1e-12) {
            count++
            if (pick01() * count < 1.0) chosen = i
        }
    }
    return chosen
}

private val RESERVED = setOf(
    "rule", "kind", "weights", "shape", "hidden", "hidden2", "pool", "numMean", "numStd", "globalMean", "globalStd",
    "zoneScale"
)

private fun doubles(j: Map<*, *>, name: String, path: String): DoubleArray {
    val l = j[name] as? List<*> ?: throw EvalError("パラメータに $name が無い: $path")
    return DoubleArray(l.size) { ((l[it] as? Number) ?: throw EvalError("$name が数値ではない: $path")).toDouble() }
}

private fun ints(j: Map<*, *>, name: String, path: String): IntArray {
    val l = j[name] as? List<*> ?: throw EvalError("パラメータに $name が無い: $path")
    return IntArray(l.size) { ((l[it] as? Number) ?: throw EvalError("$name が数値ではない: $path")).toInt() }
}

private fun int(j: Map<*, *>, name: String, path: String): Int =
    ((j[name] as? Number) ?: throw EvalError("パラメータに $name が無い: $path")).toInt()

private fun copyInto(from: DoubleArray, to: DoubleArray, name: String, path: String) {
    if (from.size != to.size) throw EvalError("$name の個数 (${from.size}) が期待 (${to.size}) と違う: $path")
    from.copyInto(to)
}

fun loadModel(path: String, host: RuleHost): Model {
    val text = readTextFile(path) ?: throw EvalError("パラメータが読めない: $path")
    val j = Json.parse(text) as? Map<*, *> ?: throw EvalError("パラメータの形式が違う: $path")
    val rule = j["rule"] as? String ?: ""
    if (rule != host.name) throw EvalError("パラメータの対象ルール ($rule) が違う (ルールは ${host.name})")
    val meta = LinkedHashMap<String, Any?>()
    for ((k, v) in j) if (k is String && k !in RESERVED) meta[k] = v
    when (val kind = j["kind"] as? String ?: "linear") {
        "linear" -> return LinearModel(rule, doubles(j, "weights", path), meta)
        "none" -> return NoneModel(rule, meta)
        "set" -> {
            val sj = j["shape"] as? Map<*, *> ?: throw EvalError("パラメータに shape が無い: $path")
            val shape = Shape(int(sj, "zones", path), ints(sj, "cats", path), ints(sj, "sets", path), int(sj, "nums", path), int(sj, "globals", path))
            val current = host.shape ?: throw EvalError("ルールに encode / encodeShape の定義が無い")
            if (!shape.same(current)) throw EvalError("パラメータの入力の大きさがルールの encodeShape と違う: $path")
            val hidden = int(j, "hidden", path)
            val hidden2 = int(j, "hidden2", path)
            if (hidden < 1 || hidden > 1024 || hidden2 < 1 || hidden2 > 1024) throw EvalError("hidden の値が不正: $path")
            val pool = j["pool"] as? String ?: "sum"
            if (pool != "sum" && pool != "sum+max") throw EvalError("pool ($pool) が不明: $path")
            val net = SetNet(current, hidden, hidden2, pool == "sum+max")
            copyInto(doubles(j, "weights", path), net.w, "weights", path)
            copyInto(doubles(j, "numMean", path), net.numMean, "numMean", path)
            copyInto(doubles(j, "numStd", path), net.numStd, "numStd", path)
            copyInto(doubles(j, "globalMean", path), net.globalMean, "globalMean", path)
            copyInto(doubles(j, "globalStd", path), net.globalStd, "globalStd", path)
            copyInto(doubles(j, "zoneScale", path), net.zoneScale, "zoneScale", path)
            if (net.numStd.any { it <= 0.0 } || net.globalStd.any { it <= 0.0 } || net.zoneScale.any { it <= 0.0 }) {
                throw EvalError("numStd / globalStd / zoneScale に 0 以下の値がある: $path")
            }
            return SetModel(rule, net, meta)
        }
        else -> throw EvalError("パラメータの kind ($kind) が不明: $path")
    }
}

fun saveModel(path: String, model: Model): Boolean {
    val j = LinkedHashMap<String, Any?>()
    j["rule"] = model.rule
    j["kind"] = model.kind
    for ((k, v) in model.meta) j[k] = v
    for ((k, v) in model.body()) j[k] = v
    return writeFileBytes(path, (Json.stringify(j) + "\n").encodeToByteArray())
}
