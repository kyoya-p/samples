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
 *   それ以外     次に選ぶ席が root なら子の最大、相手なら子の最小。PC が選ばない選択肢 (同一局面になるもの、評価値が今の局面より
 *                上がる時だけ選ぶもので上がらないもの。bestIndex と同じ) はたどらない。
 *                人の席 (human。いなければ -1) の番と、たどれるものが 1 つも無くなる所では、除かずにたどる
 * lo / hi は打ち切りの範囲 (結果がこの範囲の外と分かった枝は、それ以上たどらない)。
 */
private fun lookAhead(
    host: RuleHost, model: Model?, s: Value, mover: Int, left: Int, root: Int, human: Int, lo: Double, hi: Double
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
    var best: Double? = null
    val now by lazy(LazyThreadSafetyMode.NONE) { currentValue(host, model, s) }
    // 除く度合い 2: 同一局面になるものと、評価値が上がらないもの / 1: 同一局面になるもの / 0: 除かない。
    // PC の番は 2 から始め、たどれるものが 1 つも無かった時だけ、次の度合いでたどる。人の番は 0 だけ
    for (skip in if (a == human) 0 downTo 0 else 2 downTo 0) {
        for (c in cs) {
            val n = host.next(s, c)
            if (skip >= 1 && host.repeated(n)) continue
            var own: Double? = null   // 選んだ直後の局面を、選んだ席から見た評価値 (比べるために計算した時だけ)
            if (skip >= 2 && host.needsGain(c)) {
                val x = valueOf(host, model, n, a)
                if (!rises(x, now)) continue
                own = x
            }
            // あと 1 手なら、いま計算した評価値がそのまま先読みの値になる
            val v = if (own != null && left == 1) (if (a == root) own else 1.0 - own)
            else lookAhead(host, model, n, a, left - 1, root, human, low, high)
            val b = best
            if (a == root) {
                if (b == null || v > b) best = v
                if (v > low) low = v
            } else {
                if (b == null || v < b) best = v
                if (v < high) high = v
            }
            if (low >= high) break
        }
        if (best != null) break
    }
    return best ?: 0.5
}

/**
 * 局面 s の選択肢それぞれに評価値を付ける (選ぶ番の席から見た値)。
 * depth が 1、または選択肢が 1 つ以下なら scoreChoices と同じ。
 * depth が 2 以上なら、選ぶ席から見えない部分を並べ直した局面 (ルールの determinize) を worlds 通り作り、
 * それぞれで先読みした値の平均を評価値にする (選ぶ席が知らない情報を使わないため)。
 * human は人の席 (先読みで、PC が選ばない選択肢も選びうる席。いなければ -1)。nextSeed は並べ直しに使う乱数の種を返す。
 * noGain (評価値が今の局面より上がらないか) は、先読みの指定があっても、先読みなしの評価値で決める。
 */
fun searchChoices(
    host: RuleHost, model: Model?, s: Value, opt: SearchOptions, human: Int = -1, nextSeed: () -> Long
): List<Scored> {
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
            sums[i] += lookAhead(host, model, host.next(sw, cw[i]), seat, opt.depth - 1, seat, human, -1.0, 2.0)
        }
    }
    val now by lazy(LazyThreadSafetyMode.NONE) { currentValue(host, model, s) }
    return cs.indices.map {
        val n = host.next(s, cs[it])
        val noGain = host.needsGain(cs[it]) && !rises(valueOf(host, model, n, seat), now)
        Scored(cs[it], n, sums[it] / opt.worlds, host.repeated(n), noGain)
    }
}
