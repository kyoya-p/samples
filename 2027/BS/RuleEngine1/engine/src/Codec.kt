// 🤖 AI 生成: Quint の値と JSON の相互変換 (Quint のトレース形式 ITF と同じ表し方)
package engine

/**
 * 整数 → 数値 / 真偽 → true・false / 文字列 → 文字列 / リスト → 配列 / レコード → オブジェクト
 * 組 → {"#tup":[...]} / 集合 → {"#set":[...]} / 写像 → {"#map":[[キー,値],...]}
 * バリアント → {"tag":"名前","value":値}
 */
fun toJson(v: Value): Any? = when (v) {
    is IntV -> v.v
    is BoolV -> v.v
    is StrV -> v.v
    is ListV -> v.items.map { toJson(it) }
    is TupV -> mapOf("#tup" to v.items.map { toJson(it) })
    is SetV -> mapOf("#set" to v.items.map { toJson(it) })
    is MapV -> mapOf("#map" to v.keys.indices.map { listOf(toJson(v.keys[it]), toJson(v.vals[it])) })
    is RecV -> {
        val m = LinkedHashMap<String, Any?>()
        for (i in v.names.indices) m[v.names[i]] = toJson(v.vals[i])
        m
    }
    is VarV -> {
        val m = LinkedHashMap<String, Any?>()
        m["tag"] = v.label
        m["value"] = toJson(v.value)
        m
    }
    is FunV -> throw EvalError("演算子は JSON にできない")
}

/**
 * toJson の逆。整数は {"#bigint":"123"} の形も受け付ける。
 * キーが tag (文字列) と value の 2 つだけのオブジェクトはバリアントとして読む。
 */
fun fromJson(j: Any?): Value = when (j) {
    is Long -> IntV(j)
    is Int -> IntV(j.toLong())
    is Boolean -> BoolV.of(j)
    is String -> StrV(j)
    is Double -> {
        if (j != kotlin.math.floor(j) || j < -9.0e15 || j > 9.0e15) throw EvalError("整数ではない数値: $j")
        IntV(j.toLong())
    }
    is List<*> -> ListV(j.map { fromJson(it) })
    is Map<*, *> -> fromJsonObject(j)
    else -> throw EvalError("値にできない JSON (null)")
}

private fun fromJsonObject(j: Map<*, *>): Value {
    if (j.size == 1) {
        val k = j.keys.first()
        val x = j[k]
        when (k) {
            "#bigint" -> return IntV((x as? String)?.toLongOrNull() ?: throw EvalError("#bigint が 64 bit の範囲外: $x"))
            "#tup" -> return TupV((x as? List<*> ?: throw EvalError("#tup が配列ではない")).map { fromJson(it) })
            "#set" -> return makeSet((x as? List<*> ?: throw EvalError("#set が配列ではない")).map { fromJson(it) })
            "#map" -> {
                val pairs = x as? List<*> ?: throw EvalError("#map が配列ではない")
                val ks = ArrayList<Value>(pairs.size)
                val vs = ArrayList<Value>(pairs.size)
                for (p in pairs) {
                    val kv = p as? List<*> ?: throw EvalError("#map の要素が配列ではない")
                    if (kv.size != 2) throw EvalError("#map の要素が [キー, 値] ではない")
                    ks.add(fromJson(kv[0]))
                    vs.add(fromJson(kv[1]))
                }
                return makeMap(ks, vs)
            }
        }
    }
    if (j.size == 2 && j["tag"] is String && j.containsKey("value")) {
        return VarV(j["tag"] as String, fromJson(j["value"]))
    }
    val names = ArrayList<String>(j.size)
    val vals = ArrayList<Value>(j.size)
    for ((k, x) in j) {
        names.add(k as? String ?: throw EvalError("オブジェクトのキーが文字列ではない"))
        vals.add(fromJson(x))
    }
    return makeRec(names, vals)
}
