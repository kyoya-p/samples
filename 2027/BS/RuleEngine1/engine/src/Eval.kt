// 🤖 AI 生成: Quint の中間表現 (quint compile --target json の出力) を評価する
package engine

/** 局所変数の並び。v は Value か Thunk */
class Env(val v: Any?, val up: Env?)

/** val の束縛は使われた時に 1 回だけ評価 */
class Thunk(private var node: Node?, private var env: Env?) {
    private var value: Value? = null

    fun force(): Value {
        val c = value
        if (c != null) return c
        val r = node!!.eval(env)
        value = r
        node = null
        env = null
        return r
    }
}

fun interface Node {
    fun eval(env: Env?): Value
}

private class Scope(val name: String, val up: Scope?)

private fun hops(scope: Scope?, name: String): Int {
    var s = scope
    var n = 0
    while (s != null) {
        if (s.name == name) return n
        s = s.up
        n++
    }
    return -1
}

private class Closure(private val arity: Int, private val body: Node, private val env: Env?) : FunV() {
    override fun call(args: List<Value>): Value {
        if (args.size != arity) throw EvalError("引数の数が違う (期待 $arity, 実際 ${args.size})")
        var e = env
        for (a in args) e = Env(a, e)
        return body.eval(e)
    }

    override fun call1(a: Value): Value {
        if (arity != 1) return call(listOf(a))
        return body.eval(Env(a, env))
    }

    override fun call2(a: Value, b: Value): Value {
        if (arity != 2) return call(listOf(a, b))
        return body.eval(Env(b, Env(a, env)))
    }
}

private fun interface F1 {
    fun f(a: Value): Value
}

private fun interface F2 {
    fun f(a: Value, b: Value): Value
}

private fun interface F3 {
    fun f(a: Value, b: Value, c: Value): Value
}

private fun interface FN {
    fun f(a: List<Value>): Value
}

private class FieldNode(private val r: Node, private val name: String) : Node {
    private var hint = 0

    override fun eval(env: Env?): Value {
        val v = r.eval(env)
        val rec = v as? RecV ?: throw EvalError("レコードではない: ${show(v)}")
        val names = rec.names
        val h = hint
        if (h < names.size && names[h] == name) return rec.vals[h]
        for (i in names.indices) {
            if (names[i] == name) {
                hint = i
                return rec.vals[i]
            }
        }
        throw EvalError("項目 $name が無い: ${show(v)}")
    }
}

private fun int(v: Value): Long = (v as? IntV)?.v ?: throw EvalError("整数ではない: ${show(v)}")
private fun bool(v: Value): Boolean = (v as? BoolV)?.v ?: throw EvalError("真偽値ではない: ${show(v)}")
private fun str(v: Value): String = (v as? StrV)?.v ?: throw EvalError("文字列ではない: ${show(v)}")
private fun list(v: Value): List<Value> = (v as? ListV)?.items ?: throw EvalError("リストではない: ${show(v)}")
private fun set(v: Value): List<Value> = (v as? SetV)?.items ?: throw EvalError("集合ではない: ${show(v)}")
private fun map(v: Value): MapV = v as? MapV ?: throw EvalError("写像ではない: ${show(v)}")
private fun fn(v: Value): FunV = v as? FunV ?: throw EvalError("演算子ではない: ${show(v)}")

private fun overflow(): Nothing = throw EvalError("整数が 64 bit の範囲を超えた")

private fun addExact(a: Long, b: Long): Long {
    val r = a + b
    if (((a xor r) and (b xor r)) < 0) overflow()
    return r
}

private fun subExact(a: Long, b: Long): Long {
    val r = a - b
    if (((a xor b) and (a xor r)) < 0) overflow()
    return r
}

private fun mulExact(a: Long, b: Long): Long {
    val r = a * b
    val ax = if (a < 0) -a else a
    val bx = if (b < 0) -b else b
    if (((ax or bx) ushr 31) != 0L) {
        if ((b != 0L && r / b != a) || (a == Long.MIN_VALUE && b == -1L)) overflow()
    }
    return r
}

private fun divExact(a: Long, b: Long): Long {
    if (b == 0L) throw EvalError("0 で割った")
    if (a == Long.MIN_VALUE && b == -1L) overflow()
    return a / b
}

private fun modExact(a: Long, b: Long): Long {
    if (b == 0L) throw EvalError("0 で割った")
    if (b == -1L) return 0L
    return a % b
}

private fun powExact(base: Long, exp: Long): Long {
    if (exp < 0) throw EvalError("i^j は j < 0 で未定義")
    if (base == 0L && exp == 0L) throw EvalError("0^0 は未定義")
    var result = 1L
    var b = base
    var e = exp
    while (e > 0) {
        if ((e and 1L) == 1L) result = mulExact(result, b)
        e = e shr 1
        if (e > 0) b = mulExact(b, b)
    }
    return result
}

private fun unionSorted(a: List<Value>, b: List<Value>): List<Value> {
    if (a.isEmpty()) return b
    if (b.isEmpty()) return a
    val out = ArrayList<Value>(a.size + b.size)
    var i = 0
    var j = 0
    while (i < a.size && j < b.size) {
        val c = cmp(a[i], b[j])
        if (c < 0) {
            out.add(a[i++])
        } else if (c > 0) {
            out.add(b[j++])
        } else {
            out.add(a[i])
            i++
            j++
        }
    }
    while (i < a.size) out.add(a[i++])
    while (j < b.size) out.add(b[j++])
    return out
}

private const val SIZE_LIMIT = 1_000_000L

private fun tooBig(what: String): Nothing = throw EvalError("$what の要素数が上限 ($SIZE_LIMIT) を超える")

private fun crossProduct(sets: List<List<Value>>): List<Value> {
    var total = 1L
    for (s in sets) {
        total *= s.size
        if (total > SIZE_LIMIT) tooBig("tuples")
    }
    var acc: List<List<Value>> = listOf(emptyList())
    for (s in sets) {
        val next = ArrayList<List<Value>>(acc.size * s.size)
        for (prefix in acc) for (x in s) next.add(prefix + x)
        acc = next
    }
    return acc.map { TupV(it) }
}

private fun builtin(op: String): Any? = when (op) {
    // 比較・論理
    "eq" -> F2 { a, b -> BoolV.of(cmp(a, b) == 0) }
    "neq" -> F2 { a, b -> BoolV.of(cmp(a, b) != 0) }
    "iff" -> F2 { a, b -> BoolV.of(bool(a) == bool(b)) }
    "not" -> F1 { a -> BoolV.of(!bool(a)) }
    // 整数
    "iadd" -> F2 { a, b -> IntV(addExact(int(a), int(b))) }
    "isub" -> F2 { a, b -> IntV(subExact(int(a), int(b))) }
    "imul" -> F2 { a, b -> IntV(mulExact(int(a), int(b))) }
    "idiv" -> F2 { a, b -> IntV(divExact(int(a), int(b))) }
    "imod" -> F2 { a, b -> IntV(modExact(int(a), int(b))) }
    "ipow" -> F2 { a, b -> IntV(powExact(int(a), int(b))) }
    "iuminus" -> F1 { a -> IntV(subExact(0L, int(a))) }
    "ilt" -> F2 { a, b -> BoolV.of(int(a) < int(b)) }
    "igt" -> F2 { a, b -> BoolV.of(int(a) > int(b)) }
    "ilte" -> F2 { a, b -> BoolV.of(int(a) <= int(b)) }
    "igte" -> F2 { a, b -> BoolV.of(int(a) >= int(b)) }
    // 集合
    "Set" -> FN { makeSet(it) }
    "exists" -> F2 { s, f ->
        val g = fn(f)
        var r = false
        for (x in set(s)) {
            if (bool(g.call1(x))) {
                r = true
                break
            }
        }
        BoolV.of(r)
    }
    "forall" -> F2 { s, f ->
        val g = fn(f)
        var r = true
        for (x in set(s)) {
            if (!bool(g.call1(x))) {
                r = false
                break
            }
        }
        BoolV.of(r)
    }
    "in" -> F2 { x, s -> BoolV.of(findSorted(set(s), x) >= 0) }
    "contains" -> F2 { s, x -> BoolV.of(findSorted(set(s), x) >= 0) }
    "union" -> F2 { a, b -> SetV(unionSorted(set(a), set(b))) }
    "intersect" -> F2 { a, b ->
        val y = set(b)
        SetV(set(a).filter { findSorted(y, it) >= 0 })
    }
    "exclude" -> F2 { a, b ->
        val y = set(b)
        SetV(set(a).filter { findSorted(y, it) < 0 })
    }
    "subseteq" -> F2 { a, b ->
        val y = set(b)
        BoolV.of(set(a).all { findSorted(y, it) >= 0 })
    }
    "filter" -> F2 { s, f ->
        val g = fn(f)
        SetV(set(s).filter { bool(g.call1(it)) })
    }
    "map" -> F2 { s, f ->
        val g = fn(f)
        makeSet(set(s).map { g.call1(it) })
    }
    "fold" -> F3 { s, init, f ->
        val g = fn(f)
        var acc = init
        for (x in set(s)) acc = g.call2(acc, x)
        acc
    }
    "powerset" -> F1 { s ->
        val items = set(s)
        if (items.size > 20) tooBig("powerset")
        val out = ArrayList<Value>(1 shl items.size)
        for (mask in 0 until (1 shl items.size)) {
            val sub = ArrayList<Value>()
            for (k in items.indices) if ((mask shr k) and 1 == 1) sub.add(items[k])
            out.add(SetV(sub))
        }
        makeSet(out)
    }
    "flatten" -> F1 { ss ->
        var acc: List<Value> = emptyList()
        for (x in set(ss)) acc = unionSorted(acc, set(x))
        SetV(acc)
    }
    "getOnlyElement" -> F1 { s ->
        val items = set(s)
        if (items.size != 1) throw EvalError("getOnlyElement: 要素数が ${items.size}")
        items[0]
    }
    "isFinite" -> F1 { s ->
        set(s)
        BoolV.T
    }
    "size" -> F1 { s -> IntV(set(s).size.toLong()) }
    "to" -> F2 { a, b ->
        val lo = int(a)
        val hi = int(b)
        if (hi < lo) {
            SetV(emptyList())
        } else {
            if (subExact(hi, lo) >= SIZE_LIMIT) tooBig("to")
            val out = ArrayList<Value>((hi - lo + 1).toInt())
            var x = lo
            while (x <= hi) {
                out.add(IntV(x))
                x++
            }
            SetV(out)
        }
    }
    "tuples" -> FN { args -> makeSet(crossProduct(args.map { set(it) })) }
    "allListsUpTo" -> F2 { s, n ->
        val items = set(s)
        val max = int(n)
        val out = ArrayList<Value>()
        var level: List<List<Value>> = listOf(emptyList())
        out.add(ListV(emptyList()))
        var len = 0L
        while (len < max) {
            val next = ArrayList<List<Value>>()
            for (prefix in level) for (x in items) next.add(prefix + x)
            if (out.size + next.size > SIZE_LIMIT) tooBig("allListsUpTo")
            for (l in next) out.add(ListV(l))
            level = next
            len++
            if (items.isEmpty()) break
        }
        makeSet(out)
    }
    // 写像
    "Map" -> FN { args ->
        val ks = ArrayList<Value>(args.size)
        val vs = ArrayList<Value>(args.size)
        for (p in args) {
            val t = p as? TupV ?: throw EvalError("Map の引数が組ではない: ${show(p)}")
            if (t.items.size != 2) throw EvalError("Map の引数が 2 要素の組ではない: ${show(p)}")
            ks.add(t.items[0])
            vs.add(t.items[1])
        }
        makeMap(ks, vs)
    }
    "get" -> F2 { m, k ->
        val mm = map(m)
        val i = findSorted(mm.keys, k)
        if (i < 0) throw EvalError("get: キー ${show(k)} が無い")
        mm.vals[i]
    }
    "keys" -> F1 { m -> SetV(map(m).keys) }
    "mapBy" -> F2 { s, f ->
        val g = fn(f)
        val items = set(s)
        MapV(items, items.map { g.call1(it) })
    }
    "setToMap" -> F1 { s ->
        val ks = ArrayList<Value>()
        val vs = ArrayList<Value>()
        for (p in set(s)) {
            val t = p as? TupV ?: throw EvalError("setToMap: 組ではない: ${show(p)}")
            ks.add(t.items[0])
            vs.add(t.items[1])
        }
        makeMap(ks, vs)
    }
    "setOfMaps" -> F2 { d, r ->
        val dom = set(d)
        val rng = set(r)
        var total = 1L
        for (k in dom) {
            total *= rng.size
            if (total > SIZE_LIMIT) tooBig("setOfMaps")
        }
        var acc: List<List<Value>> = listOf(emptyList())
        for (k in dom) {
            val next = ArrayList<List<Value>>(acc.size * rng.size)
            for (prefix in acc) for (x in rng) next.add(prefix + x)
            acc = next
        }
        makeSet(acc.map { MapV(dom, it) })
    }
    "set" -> F3 { m, k, v ->
        val mm = map(m)
        val i = findSorted(mm.keys, k)
        if (i < 0) throw EvalError("set: キー ${show(k)} が無い")
        val vs = ArrayList(mm.vals)
        vs[i] = v
        MapV(mm.keys, vs)
    }
    "setBy" -> F3 { m, k, f ->
        val mm = map(m)
        val i = findSorted(mm.keys, k)
        if (i < 0) throw EvalError("setBy: キー ${show(k)} が無い")
        val vs = ArrayList(mm.vals)
        vs[i] = fn(f).call1(mm.vals[i])
        MapV(mm.keys, vs)
    }
    "put" -> F3 { m, k, v ->
        val mm = map(m)
        val i = findSorted(mm.keys, k)
        if (i >= 0) {
            val vs = ArrayList(mm.vals)
            vs[i] = v
            MapV(mm.keys, vs)
        } else {
            val at = -(i + 1)
            val ks = ArrayList(mm.keys)
            val vs = ArrayList(mm.vals)
            ks.add(at, k)
            vs.add(at, v)
            MapV(ks, vs)
        }
    }
    // リスト
    "List" -> FN { ListV(it) }
    "append" -> F2 { l, x -> ListV(list(l) + x) }
    "concat" -> F2 { a, b -> ListV(list(a) + list(b)) }
    "head" -> F1 { l ->
        val items = list(l)
        if (items.isEmpty()) throw EvalError("head: 空のリスト")
        items[0]
    }
    "tail" -> F1 { l ->
        val items = list(l)
        if (items.isEmpty()) throw EvalError("tail: 空のリスト")
        ListV(items.subList(1, items.size).toList())
    }
    "length" -> F1 { l -> IntV(list(l).size.toLong()) }
    "nth" -> F2 { l, i ->
        val items = list(l)
        val k = int(i)
        if (k < 0 || k >= items.size) throw EvalError("nth($k): 範囲外 (長さ ${items.size})")
        items[k.toInt()]
    }
    "indices" -> F1 { l ->
        val n = list(l).size
        val out = ArrayList<Value>(n)
        for (k in 0 until n) out.add(IntV(k.toLong()))
        SetV(out)
    }
    "replaceAt" -> F3 { l, i, v ->
        val items = list(l)
        val k = int(i)
        if (k < 0 || k >= items.size) throw EvalError("replaceAt($k): 範囲外 (長さ ${items.size})")
        val out = ArrayList(items)
        out[k.toInt()] = v
        ListV(out)
    }
    "slice" -> F3 { l, a, b ->
        val items = list(l)
        val from = int(a)
        val to = int(b)
        if (from < 0 || to > items.size || from > to) {
            throw EvalError("slice(..., $from, $to): 範囲外 (長さ ${items.size})")
        }
        ListV(items.subList(from.toInt(), to.toInt()).toList())
    }
    "range" -> F2 { a, b ->
        val lo = int(a)
        val hi = int(b)
        if (hi <= lo) {
            ListV(emptyList())
        } else {
            if (subExact(hi, lo) > SIZE_LIMIT) tooBig("range")
            val out = ArrayList<Value>((hi - lo).toInt())
            var x = lo
            while (x < hi) {
                out.add(IntV(x))
                x++
            }
            ListV(out)
        }
    }
    "select" -> F2 { l, f ->
        val g = fn(f)
        ListV(list(l).filter { bool(g.call1(it)) })
    }
    "foldl" -> F3 { l, init, f ->
        val g = fn(f)
        var acc = init
        for (x in list(l)) acc = g.call2(acc, x)
        acc
    }
    // レコード・組・バリアント
    "Rec" -> FN { args ->
        val names = ArrayList<String>(args.size / 2)
        val vals = ArrayList<Value>(args.size / 2)
        var i = 0
        while (i + 1 < args.size) {
            names.add(str(args[i]))
            vals.add(args[i + 1])
            i += 2
        }
        makeRec(names, vals)
    }
    "field" -> F2 { r, n -> recGet(r, str(n)) }
    "fieldNames" -> F1 { r ->
        val rec = r as? RecV ?: throw EvalError("レコードではない: ${show(r)}")
        SetV(rec.names.map { StrV(it) })
    }
    "with" -> F3 { r, n, v ->
        val rec = r as? RecV ?: throw EvalError("レコードではない: ${show(r)}")
        val name = str(n)
        val i = rec.names.indexOf(name)
        if (i < 0) throw EvalError("項目 $name が無い: ${show(r)}")
        val vals = ArrayList(rec.vals)
        vals[i] = v
        RecV(rec.names, vals)
    }
    "Tup" -> FN { TupV(it) }
    "item" -> F2 { t, i ->
        val tup = t as? TupV ?: throw EvalError("組ではない: ${show(t)}")
        val k = int(i)
        if (k < 1 || k > tup.items.size) throw EvalError("item($k): 範囲外")
        tup.items[(k - 1).toInt()]
    }
    "variant" -> F2 { l, v -> VarV(str(l), v) }
    "q::debug" -> F2 { _, v -> v }
    else -> null
}

private fun builtinAsValue(b: Any): FunV = object : FunV() {
    override fun call(args: List<Value>): Value = when (b) {
        is F1 -> if (args.size == 1) b.f(args[0]) else throw EvalError("引数の数が違う")
        is F2 -> if (args.size == 2) b.f(args[0], args[1]) else throw EvalError("引数の数が違う")
        is F3 -> if (args.size == 3) b.f(args[0], args[1], args[2]) else throw EvalError("引数の数が違う")
        is FN -> b.f(args)
        else -> throw EvalError("演算子ではない")
    }
}

/**
 * ルール 1 件 (quint compile --target json の出力)。
 * 評価できるのは状態変数を使わない定義 (pure def / pure val など)。action などは対象外。
 * 集合の走査順はこの評価器では値の昇順。公式の評価器と順序が違うので、
 * 集合の fold は結果が順序に依らない書き方にすること。
 */
class Rules(ir: Any?) {
    val main: String
    private val decls = HashMap<String, Map<String, Any?>>()
    private val globals = HashMap<String, Global>()

    init {
        val root = ir as? Map<*, *> ?: throw EvalError("ルール JSON の形式が違う")
        val errors = root["errors"] as? List<*>
        if (errors != null && errors.isNotEmpty()) {
            throw EvalError("ルールにエラーがある: " + Json.stringify(errors))
        }
        val modules = root["modules"] as? List<*> ?: throw EvalError("ルール JSON に modules が無い")
        val mainName = root["main"] as? String
        val found = modules.firstOrNull { (it as? Map<*, *>)?.get("name") == mainName } ?: modules.lastOrNull()
        val module = found as? Map<*, *> ?: throw EvalError("ルール JSON にモジュールが無い")
        main = module["name"] as? String ?: ""
        for (d in module["declarations"] as? List<*> ?: emptyList<Any?>()) {
            @Suppress("UNCHECKED_CAST")
            val m = d as? Map<String, Any?> ?: continue
            val name = m["name"] as? String ?: continue
            if (m["kind"] == "def") decls[name] = m
        }
    }

    fun has(name: String): Boolean = decls.containsKey(name)

    fun arity(name: String): Int {
        val g = global(name)
        g.ensure()
        return g.arity
    }

    fun call(name: String, args: List<Value>): Value = global(name).call(args)

    private fun global(name: String): Global {
        val g = globals[name]
        if (g != null) return g
        val d = decls[name] ?: throw EvalError("定義が無い: $name")
        val n = Global(name, d)
        globals[name] = n
        return n
    }

    private inner class Global(val name: String, val decl: Map<String, Any?>) {
        var arity = -1
        private var node: Node? = null
        private var value: Value? = null
        private var busy = false
        private var asFun: FunV? = null

        @Suppress("UNCHECKED_CAST")
        fun ensure() {
            if (node != null) return
            if (busy) throw EvalError("定義が循環している: $name")
            busy = true
            try {
                val q = decl["qualifier"] as? String ?: ""
                if (q == "action" || q == "temporal" || q == "run" || q == "nondet") {
                    throw EvalError("評価の対象外の定義 ($q): $name")
                }
                val ex = decl["expr"] as? Map<String, Any?> ?: throw EvalError("定義に式が無い: $name")
                if (ex["kind"] == "lambda") {
                    var sc: Scope? = null
                    val ps = paramNames(ex)
                    for (p in ps) sc = Scope(p, sc)
                    val body = compile(ex["expr"] as Map<String, Any?>, sc)
                    arity = ps.size
                    node = body
                } else {
                    val body = compile(ex, null)
                    arity = 0
                    node = body
                }
            } finally {
                busy = false
            }
        }

        fun call(args: List<Value>): Value {
            ensure()
            if (args.size != arity) throw EvalError("$name の引数の数が違う (期待 $arity, 実際 ${args.size})")
            if (arity == 0) return constant()
            var e: Env? = null
            for (a in args) e = Env(a, e)
            return node!!.eval(e)
        }

        fun call1(a: Value): Value {
            ensure()
            if (arity != 1) return call(listOf(a))
            return node!!.eval(Env(a, null))
        }

        fun call2(a: Value, b: Value): Value {
            ensure()
            if (arity != 2) return call(listOf(a, b))
            return node!!.eval(Env(b, Env(a, null)))
        }

        fun constant(): Value {
            ensure()
            val c = value
            if (c != null) return c
            val r = node!!.eval(null)
            value = r
            return r
        }

        fun asValue(): Value {
            ensure()
            if (arity == 0) return constant()
            var f = asFun
            if (f == null) {
                val g = this
                f = object : FunV() {
                    override fun call(args: List<Value>): Value = g.call(args)
                    override fun call1(a: Value): Value = g.call1(a)
                    override fun call2(a: Value, b: Value): Value = g.call2(a, b)
                }
                asFun = f
            }
            return f
        }
    }

    private fun paramNames(lambda: Map<String, Any?>): List<String> {
        val ps = lambda["params"] as? List<*> ?: emptyList<Any?>()
        return ps.map { (it as Map<*, *>)["name"] as String }
    }

    private fun fail(message: String): Node = Node { throw EvalError(message) }

    private fun local(h: Int): Node = when (h) {
        0 -> Node { env ->
            val x = env!!.v
            if (x is Thunk) x.force() else x as Value
        }
        1 -> Node { env ->
            val x = env!!.up!!.v
            if (x is Thunk) x.force() else x as Value
        }
        else -> Node { env ->
            var e = env
            var i = h
            while (i > 0) {
                e = e!!.up
                i--
            }
            val x = e!!.v
            if (x is Thunk) x.force() else x as Value
        }
    }

    @Suppress("UNCHECKED_CAST")
    private fun compile(e: Map<String, Any?>, scope: Scope?): Node {
        when (e["kind"]) {
            "int" -> {
                val v = e["value"] as? Long ?: throw EvalError("整数が 64 bit の範囲外: ${e["value"]}")
                val c = IntV(v)
                return Node { c }
            }
            "bool" -> {
                val c = BoolV.of(e["value"] as Boolean)
                return Node { c }
            }
            "str" -> {
                val c = StrV(e["value"] as String)
                return Node { c }
            }
            "name" -> return compileName(e["name"] as String, scope)
            "app" -> return compileApp(e["opcode"] as String, e["args"] as List<Map<String, Any?>>, scope)
            "lambda" -> {
                var sc = scope
                val ps = paramNames(e)
                for (p in ps) sc = Scope(p, sc)
                val body = compile(e["expr"] as Map<String, Any?>, sc)
                val n = ps.size
                return Node { env -> Closure(n, body, env) }
            }
            "let" -> {
                val od = e["opdef"] as Map<String, Any?>
                val name = od["name"] as String
                val oe = od["expr"] as Map<String, Any?>
                val body = compile(e["expr"] as Map<String, Any?>, Scope(name, scope))
                if (od["qualifier"] == "nondet") return fail("nondet は評価の対象外: $name")
                val d = compile(oe, scope)
                return if (oe["kind"] == "lambda") {
                    Node { env -> body.eval(Env(d.eval(env), env)) }
                } else {
                    Node { env -> body.eval(Env(Thunk(d, env), env)) }
                }
            }
            else -> throw EvalError("未対応の式: ${e["kind"]}")
        }
    }

    private fun compileName(name: String, scope: Scope?): Node {
        val h = hops(scope, name)
        if (h >= 0) return local(h)
        if (decls.containsKey(name)) {
            val g = global(name)
            return Node { g.asValue() }
        }
        if (name == "Bool") {
            val c = SetV(listOf(BoolV.F, BoolV.T))
            return Node { c }
        }
        val b = builtin(name)
        if (b != null) {
            val f = builtinAsValue(b)
            return Node { f }
        }
        return fail("評価できない名前 (状態変数など): $name")
    }

    @Suppress("UNCHECKED_CAST")
    private fun compileApp(op: String, args: List<Map<String, Any?>>, scope: Scope?): Node {
        // 局所の演算子 (演算子を受け取る引数、let の def)
        val h = hops(scope, op)
        if (h >= 0) {
            val callee = local(h)
            val nodes = args.map { compile(it, scope) }
            return Node { env ->
                val f = callee.eval(env) as? FunV ?: throw EvalError("$op は演算子ではない")
                f.call(nodes.map { it.eval(env) })
            }
        }
        // ルールで定義した演算子
        if (decls.containsKey(op)) {
            val g = global(op)
            val nodes = args.map { compile(it, scope) }
            return when (nodes.size) {
                0 -> Node { g.constant() }
                1 -> {
                    val a = nodes[0]
                    Node { env -> g.call1(a.eval(env)) }
                }
                2 -> {
                    val a = nodes[0]
                    val b = nodes[1]
                    Node { env -> g.call2(a.eval(env), b.eval(env)) }
                }
                else -> Node { env -> g.call(nodes.map { it.eval(env) }) }
            }
        }
        // 引数を必要な分だけ評価する演算
        when (op) {
            "and" -> {
                val nodes = args.map { compile(it, scope) }
                return Node { env ->
                    var r = true
                    for (n in nodes) {
                        if (!bool(n.eval(env))) {
                            r = false
                            break
                        }
                    }
                    BoolV.of(r)
                }
            }
            "or" -> {
                val nodes = args.map { compile(it, scope) }
                return Node { env ->
                    var r = false
                    for (n in nodes) {
                        if (bool(n.eval(env))) {
                            r = true
                            break
                        }
                    }
                    BoolV.of(r)
                }
            }
            "implies" -> {
                if (args.size != 2) return fail("implies の引数の数が違う")
                val a = compile(args[0], scope)
                val b = compile(args[1], scope)
                return Node { env -> if (!bool(a.eval(env))) BoolV.T else BoolV.of(bool(b.eval(env))) }
            }
            "ite" -> {
                if (args.size != 3) return fail("if の引数の数が違う")
                val c = compile(args[0], scope)
                val t = compile(args[1], scope)
                val f = compile(args[2], scope)
                return Node { env -> if (bool(c.eval(env))) t.eval(env) else f.eval(env) }
            }
            "matchVariant" -> return compileMatch(args, scope)
            "field" -> {
                if (args.size == 2 && args[1]["kind"] == "str") {
                    return FieldNode(compile(args[0], scope), args[1]["value"] as String)
                }
            }
        }
        // 引数をすべて評価してから適用する演算
        val b = builtin(op) ?: return fail("未対応の演算: $op")
        val nodes = args.map { compile(it, scope) }
        when (b) {
            is F1 -> {
                if (nodes.size != 1) return fail("$op の引数の数が違う")
                val a0 = nodes[0]
                return Node { env -> b.f(a0.eval(env)) }
            }
            is F2 -> {
                if (nodes.size != 2) return fail("$op の引数の数が違う")
                val a0 = nodes[0]
                val a1 = nodes[1]
                return Node { env -> b.f(a0.eval(env), a1.eval(env)) }
            }
            is F3 -> {
                if (nodes.size != 3) return fail("$op の引数の数が違う")
                val a0 = nodes[0]
                val a1 = nodes[1]
                val a2 = nodes[2]
                return Node { env -> b.f(a0.eval(env), a1.eval(env), a2.eval(env)) }
            }
            is FN -> return Node { env -> b.f(nodes.map { it.eval(env) }) }
            else -> return fail("未対応の演算: $op")
        }
    }

    @Suppress("UNCHECKED_CAST")
    private fun compileMatch(args: List<Map<String, Any?>>, scope: Scope?): Node {
        if (args.isEmpty() || args.size % 2 == 0) return fail("match の形式が違う")
        val scrutinee = compile(args[0], scope)
        val n = (args.size - 1) / 2
        val labels = ArrayList<String>(n)
        val bodies = ArrayList<Node>(n)
        for (i in 0 until n) {
            val le = args[1 + 2 * i]
            val ce = args[2 + 2 * i]
            labels.add(le["value"] as? String ?: return fail("match のラベルが文字列ではない"))
            val ps = if (ce["kind"] == "lambda") paramNames(ce) else emptyList()
            if (ps.size == 1) {
                bodies.add(compile(ce["expr"] as Map<String, Any?>, Scope(ps[0], scope)))
            } else {
                // ラムダ以外 (演算子の名前など) は値にしてから適用
                val f = compile(ce, Scope("", scope))
                bodies.add(Node { env -> fn(f.eval(env)).call1(env!!.v as Value) })
            }
        }
        return Node { env ->
            val v = scrutinee.eval(env)
            val variant = v as? VarV ?: throw EvalError("match の対象がバリアントではない: ${show(v)}")
            var k = labels.indexOf(variant.label)
            if (k < 0) k = labels.indexOf("_")
            if (k < 0) throw EvalError("match に該当する場合が無い: ${variant.label}")
            bodies[k].eval(Env(variant.value, env))
        }
    }
}
