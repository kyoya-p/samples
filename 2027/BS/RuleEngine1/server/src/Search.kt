// 🤖 AI 生成: 先読み (数手先まで選択肢をたどって評価値を決める)
import engine.EvalError
import engine.Value
import engine.cmp

/**
 * depth: 何手先まで見るか (1 = 選んだ直後の局面を評価するだけ)。
 * worlds: depth が 2 以上の時、選ぶ席から見えない部分の並べ直しを何通り試すか。
 */
class SearchOptions(val depth: Int, val worlds: Int) {
    init {
        if (depth < 1 || depth > 6) throw EvalError("depth は 1〜6")
        if (worlds < 1 || worlds > 256) throw EvalError("worlds は 1〜256")
    }
}

/**
 * 席 mover が選んだ直後の局面 s を、席 root から見た評価値。あと left 手ぶん選択肢をたどる。
 *   決着済み     勝ち 1 / 負け 0 / 引き分け 0.5
 *   left が 0    学習したパラメータの評価値。入力は学習の時と同じ「選んだ席 (mover) から見た、選んだ直後の局面」にし、
 *                mover が root でなければ 1 - 評価値 にする
 *   それ以外     次に選ぶ席が root なら子の最大、相手なら子の最小
 * lo / hi は打ち切りの範囲 (結果がこの範囲の外と分かった枝は、それ以上たどらない)。
 */
private fun lookAhead(
    host: RuleHost, model: Model?, s: Value, mover: Int, left: Int, root: Int, lo: Double, hi: Double
): Double {
    val a = host.actor(s)
    if (a < 0) {
        val w = host.winner(s)
        return if (w == root) 1.0 else if (w < 0) 0.5 else 0.0
    }
    if (left <= 0) {
        if (model == null) return 0.5
        val v = model.value(host, s, mover)
        return if (mover == root) v else 1.0 - v
    }
    val cs = host.choices(s)
    if (cs.isEmpty()) return 0.5
    var low = lo
    var high = hi
    if (a == root) {
        var best = -1.0
        for (c in cs) {
            val v = lookAhead(host, model, host.next(s, c), a, left - 1, root, low, high)
            if (v > best) best = v
            if (best > low) low = best
            if (low >= high) break
        }
        return best
    }
    var best = 2.0
    for (c in cs) {
        val v = lookAhead(host, model, host.next(s, c), a, left - 1, root, low, high)
        if (v < best) best = v
        if (best < high) high = best
        if (low >= high) break
    }
    return best
}

/**
 * 局面 s の選択肢それぞれに評価値を付ける (選ぶ番の席から見た値)。
 * depth が 1、または選択肢が 1 つ以下なら scoreChoices と同じ。
 * depth が 2 以上なら、選ぶ席から見えない部分を並べ直した局面 (ルールの determinize) を worlds 通り作り、
 * それぞれで先読みした値の平均を評価値にする (選ぶ席が知らない情報を使わないため)。
 * nextSeed は並べ直しに使う乱数の種を返す。
 */
fun searchChoices(host: RuleHost, model: Model?, s: Value, opt: SearchOptions, nextSeed: () -> Long): List<Scored> {
    if (opt.depth <= 1) return scoreChoices(host, model, s)
    val seat = host.actor(s)
    if (seat < 0) return emptyList()
    val cs = host.choices(s)
    if (cs.size <= 1) return scoreChoices(host, model, s)
    if (!host.hasDeterminize) throw EvalError("ルールに determinize の定義が無い (2 手以上の先読みに必要)")
    val sums = DoubleArray(cs.size)
    for (w in 0 until opt.worlds) {
        val sw = host.determinize(s, seat, nextSeed())
        val cw = host.choices(sw)
        if (cw.size != cs.size) throw EvalError("determinize で選ぶ席の選択肢の数が変わった")
        for (i in cs.indices) {
            if (cmp(cw[i], cs[i]) != 0) throw EvalError("determinize で選ぶ席の選択肢が変わった")
            sums[i] += lookAhead(host, model, host.next(sw, cw[i]), seat, opt.depth - 1, seat, -1.0, 2.0)
        }
    }
    return cs.indices.map { Scored(cs[it], host.next(s, cs[it]), sums[it] / opt.worlds) }
}
