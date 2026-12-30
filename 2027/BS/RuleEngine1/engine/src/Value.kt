// 🤖 AI 生成: Quint の値と、その順序・集合・写像・レコードの組み立て
package engine

class EvalError(message: String) : Exception(message)

sealed class Value

/** 整数は 64 bit。範囲を超える計算は EvalError */
class IntV(val v: Long) : Value()

class BoolV private constructor(val v: Boolean) : Value() {
    companion object {
        val T = BoolV(true)
        val F = BoolV(false)
        fun of(b: Boolean): BoolV = if (b) T else F
    }
}

class StrV(val v: String) : Value()

class ListV(val items: List<Value>) : Value()

class TupV(val items: List<Value>) : Value()

/** 要素は cmp の昇順で重複なし */
class SetV(val items: List<Value>) : Value()

/** キーは cmp の昇順で重複なし */
class MapV(val keys: List<Value>, val vals: List<Value>) : Value()

/** 項目名は昇順 */
// memo は、この値から作ったものの控え (値の比較には使わない。サーバーが、同じ札の入力の変換を 1 回で済ませるために使う)
class RecV(val names: List<String>, val vals: List<Value>, var memo: Any? = null) : Value()

class VarV(val label: String, val value: Value) : Value()

/** 演算子 (ラムダ・定義済み演算子)。データとしては持てない */
abstract class FunV : Value() {
    abstract fun call(args: List<Value>): Value
    open fun call1(a: Value): Value = call(listOf(a))
    open fun call2(a: Value, b: Value): Value = call(listOf(a, b))
}

private fun rank(v: Value): Int = when (v) {
    is BoolV -> 0
    is IntV -> 1
    is StrV -> 2
    is ListV -> 3
    is TupV -> 4
    is SetV -> 5
    is MapV -> 6
    is RecV -> 7
    is VarV -> 8
    is FunV -> 9
}

private fun cmpAll(x: List<Value>, y: List<Value>): Int {
    val n = if (x.size < y.size) x.size else y.size
    for (i in 0 until n) {
        val c = cmp(x[i], y[i])
        if (c != 0) return c
    }
    return x.size.compareTo(y.size)
}

private fun cmpNames(x: List<String>, y: List<String>): Int {
    val n = if (x.size < y.size) x.size else y.size
    for (i in 0 until n) {
        val c = x[i].compareTo(y[i])
        if (c != 0) return c
    }
    return x.size.compareTo(y.size)
}

/** 値の全順序。0 なら等しい */
fun cmp(a: Value, b: Value): Int {
    if (a === b) return 0
    when (a) {
        is IntV -> if (b is IntV) return a.v.compareTo(b.v)
        is BoolV -> if (b is BoolV) return a.v.compareTo(b.v)
        is StrV -> if (b is StrV) return a.v.compareTo(b.v)
        is ListV -> if (b is ListV) return cmpAll(a.items, b.items)
        is TupV -> if (b is TupV) return cmpAll(a.items, b.items)
        is SetV -> if (b is SetV) return cmpAll(a.items, b.items)
        is MapV -> if (b is MapV) {
            val c = cmpAll(a.keys, b.keys)
            return if (c != 0) c else cmpAll(a.vals, b.vals)
        }
        is RecV -> if (b is RecV) {
            val c = cmpNames(a.names, b.names)
            return if (c != 0) c else cmpAll(a.vals, b.vals)
        }
        is VarV -> if (b is VarV) {
            val c = a.label.compareTo(b.label)
            return if (c != 0) c else cmp(a.value, b.value)
        }
        is FunV -> throw EvalError("演算子どうしは比べられない")
    }
    return rank(a).compareTo(rank(b))
}

val VALUE_ORDER: Comparator<Value> = Comparator { a, b -> cmp(a, b) }

fun makeSet(items: List<Value>): SetV {
    if (items.size <= 1) return SetV(items)
    val sorted = items.sortedWith(VALUE_ORDER)
    val out = ArrayList<Value>(sorted.size)
    for (x in sorted) {
        if (out.isEmpty() || cmp(out[out.size - 1], x) != 0) out.add(x)
    }
    return SetV(out)
}

/** 昇順リスト内の位置。無ければ -(挿入位置) - 1 */
fun findSorted(sorted: List<Value>, x: Value): Int {
    var lo = 0
    var hi = sorted.size - 1
    while (lo <= hi) {
        val mid = (lo + hi) ushr 1
        val c = cmp(sorted[mid], x)
        if (c < 0) lo = mid + 1 else if (c > 0) hi = mid - 1 else return mid
    }
    return -(lo + 1)
}

/** 同じキーが複数あれば後のものを採用 */
fun makeMap(ks: List<Value>, vs: List<Value>): MapV {
    val order = ks.indices.sortedWith(Comparator { i, j ->
        val c = cmp(ks[i], ks[j])
        if (c != 0) c else i.compareTo(j)
    })
    val ok = ArrayList<Value>(ks.size)
    val ov = ArrayList<Value>(ks.size)
    for (i in order) {
        if (ok.isNotEmpty() && cmp(ok[ok.size - 1], ks[i]) == 0) {
            ov[ov.size - 1] = vs[i]
        } else {
            ok.add(ks[i])
            ov.add(vs[i])
        }
    }
    return MapV(ok, ov)
}

fun makeRec(names: List<String>, vals: List<Value>): RecV {
    var sorted = true
    for (i in 1 until names.size) {
        if (names[i - 1] >= names[i]) {
            sorted = false
            break
        }
    }
    if (sorted) return RecV(names, vals)
    val order = names.indices.sortedWith(Comparator { i, j -> names[i].compareTo(names[j]) })
    return RecV(order.map { names[it] }, order.map { vals[it] })
}

fun recGet(r: Value, name: String): Value {
    val rec = r as? RecV ?: throw EvalError("レコードではない: ${show(r)}")
    val names = rec.names
    for (i in names.indices) {
        if (names[i] == name) return rec.vals[i]
    }
    throw EvalError("項目 $name が無い: ${show(r)}")
}

/** Quint の書き方に近い文字列 (エラー表示用) */
fun show(v: Value): String = when (v) {
    is IntV -> v.v.toString()
    is BoolV -> v.v.toString()
    is StrV -> "\"" + v.v + "\""
    is ListV -> v.items.joinToString(", ", "[", "]") { show(it) }
    is TupV -> v.items.joinToString(", ", "(", ")") { show(it) }
    is SetV -> v.items.joinToString(", ", "Set(", ")") { show(it) }
    is MapV -> v.keys.indices.joinToString(", ", "Map(", ")") { show(v.keys[it]) + " -> " + show(v.vals[it]) }
    is RecV -> v.names.indices.joinToString(", ", "{ ", " }") { v.names[it] + ": " + show(v.vals[it]) }
    is VarV -> v.label + "(" + show(v.value) + ")"
    is FunV -> "<演算子>"
}

/** 2 つの値が最初に食い違う場所 (等しければ null)。突き合わせ結果の表示用 */
fun firstDiff(a: Value, b: Value, path: String = ""): String? {
    if (cmp(a, b) == 0) return null
    if (a is RecV && b is RecV && cmpNames(a.names, b.names) == 0) {
        for (i in a.names.indices) {
            val d = firstDiff(a.vals[i], b.vals[i], path + "." + a.names[i])
            if (d != null) return d
        }
    }
    if (a is ListV && b is ListV && a.items.size == b.items.size) {
        for (i in a.items.indices) {
            val d = firstDiff(a.items[i], b.items[i], "$path[$i]")
            if (d != null) return d
        }
    }
    if (a is TupV && b is TupV && a.items.size == b.items.size) {
        for (i in a.items.indices) {
            val d = firstDiff(a.items[i], b.items[i], path + "._" + (i + 1))
            if (d != null) return d
        }
    }
    if (a is VarV && b is VarV && a.label == b.label) {
        return firstDiff(a.value, b.value, path + "." + a.label)
    }
    val sa = show(a)
    val sb = show(b)
    return (if (path == "") "(全体)" else path) + ": " +
        (if (sa.length > 300) sa.substring(0, 300) + "…" else sa) + " ≠ " +
        (if (sb.length > 300) sb.substring(0, 300) + "…" else sb)
}
