// 🤖 AI 生成: 自己対戦でパラメータを学習する
import engine.EvalError
import engine.IntV
import engine.Value
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.ln
import kotlin.random.Random

private const val MAX_PLIES = 5000

/** 対戦 1 回。choose は (席, 評価値つき選択肢) から番号を返す。visit は選んだ手ごとに呼ばれる。戻り値は勝った席 (無ければ -1) */
private fun playGame(
    host: RuleHost,
    model: Model?,
    seed: Long,
    choose: (Int, List<Scored>) -> Int,
    visit: (Int, Scored) -> Unit
): Int {
    var s: Value = host.initial(seed)
    var plies = 0
    while (plies < MAX_PLIES) {
        val seat = host.actor(s)
        if (seat < 0) return host.winner(s)
        val scored = scoreChoices(host, model, s)
        if (scored.isEmpty()) return -1
        val pick = scored[choose(seat, scored)]
        visit(seat, pick)
        s = pick.next
        plies++
    }
    return -1
}

/** 学習するモデル 1 種類ぶんの処理。X は局面 1 つぶんの入力 */
interface Learner<X> {
    /** これまでに学習したモデル (まだ無ければ null) */
    fun model(): Model?

    /** 局面 s を席 seat から見た入力 */
    fun input(s: Value, seat: Int): X

    /**
     * 入力と結果 (勝ち 1 / 負け 0 / 引き分け 0.5) の組でモデルを更新。games はその局面が出てきた対戦の番号 (世代をまたいで通し)。
     * 戻り値は 1 件あたりの対数損失
     */
    fun fit(xs: List<X>, ys: DoubleArray, games: IntArray, rng: Random): Double
}

/** 連立一次方程式 a·x = b を解く (部分ピボット選択つきの消去法)。a と b は書き換える */
private fun solve(a: Array<DoubleArray>, b: DoubleArray): DoubleArray? {
    val n = b.size
    for (col in 0 until n) {
        var pivot = col
        for (r in col + 1 until n) if (abs(a[r][col]) > abs(a[pivot][col])) pivot = r
        if (abs(a[pivot][col]) < 1e-12) return null
        val t = a[col]
        a[col] = a[pivot]
        a[pivot] = t
        val tb = b[col]
        b[col] = b[pivot]
        b[pivot] = tb
        for (r in col + 1 until n) {
            val f = a[r][col] / a[col][col]
            if (f == 0.0) continue
            for (c in col until n) a[r][c] -= f * a[col][c]
            b[r] -= f * b[col]
        }
    }
    val x = DoubleArray(n)
    for (r in n - 1 downTo 0) {
        var sum = b[r]
        for (c in r + 1 until n) sum -= a[r][c] * x[c]
        x[r] = sum / a[r][r]
    }
    return x
}

/**
 * ロジスティック回帰 (比較用)。入力はルールの features。
 * 当てはめは最尤法 (ニュートン法で反復)。ridge は重みを大きくしすぎないための項。
 */
class LinearLearner(private val host: RuleHost) : Learner<DoubleArray> {
    private var weights: DoubleArray? = null

    override fun model(): Model? = weights?.let { LinearModel(host.name, it, emptyMap()) }

    override fun input(s: Value, seat: Int): DoubleArray = host.features(s, seat)

    override fun fit(xs: List<DoubleArray>, ys: DoubleArray, games: IntArray, rng: Random): Double {
        if (xs.isEmpty()) return 0.0
        val n = xs[0].size
        val w = weights?.copyOf() ?: DoubleArray(n)
        val ridge = 1.0
        var loss = 0.0
        for (iteration in 0 until 30) {
            val h = Array(n) { DoubleArray(n) }
            val g = DoubleArray(n)
            loss = 0.0
            for (k in xs.indices) {
                val x = xs[k]
                var z = 0.0
                for (i in 0 until n) z += w[i] * x[i]
                val p = 1.0 / (1.0 + exp(-z))
                val pc = if (p < 1e-9) 1e-9 else if (p > 1.0 - 1e-9) 1.0 - 1e-9 else p
                loss -= ys[k] * ln(pc) + (1.0 - ys[k]) * ln(1.0 - pc)
                val r = ys[k] - p
                val s = if (p * (1.0 - p) < 1e-6) 1e-6 else p * (1.0 - p)
                for (i in 0 until n) {
                    val xi = x[i]
                    if (xi == 0.0) continue
                    g[i] += r * xi
                    val row = h[i]
                    val sx = s * xi
                    for (j in 0 until n) row[j] += sx * x[j]
                }
            }
            for (i in 0 until n) {
                h[i][i] += ridge
                g[i] -= ridge * w[i]
            }
            val step = solve(h, g) ?: break
            var largest = 0.0
            for (i in 0 until n) if (abs(step[i]) > largest) largest = abs(step[i])
            // 1 回の更新幅を抑える (結果が入力でほぼ決まる場合の発散を避ける)
            val scale = if (largest > 5.0) 5.0 / largest else 1.0
            for (i in 0 until n) w[i] += scale * step[i]
            if (largest < 1e-6) break
        }
        weights = w
        return loss / xs.size
    }
}

/**
 * 札の集まりを入力にするニューラルネットワーク。入力はルールの encode。
 * 当てはめは、データを batch 件ずつに分けて勾配を計算し Adam で更新、これを最大 epochs 周。
 * 1 周で使うのは、対戦ごとに無作為に選んだ perGame 件までの局面 (0 なら全部。周ごとに選び直す)。
 * patience が 1 以上なら、10 対戦ごとに 1 対戦の局面を検証用に取り分け (学習には使わない)、検証用の損失が patience 周続けて
 * 良くならなければ打ち切り、検証用の損失が最も小さかった時のパラメータ (前の世代のままも候補) に戻す。
 * 局面ごとではなく対戦ごとに分けるのは、同じ対戦の局面は結果が同じで内容も似ているため (局面ごとに分けると、
 * どの対戦かを覚えただけで検証用の損失も下がり、打ち切りが効かない)。検証用の対戦は番号で決める (世代ごとに選び直すと、
 * 前の世代で学習に使った対戦が検証用に混ざる)。
 * 1 周の件数を絞るのは、1 対戦に 100〜300 局面あり、全部を使うと 1 周の間に対戦を覚えてしまうため。
 */
class SetLearner(
    private val host: RuleHost,
    hidden: Int,
    hidden2: Int,
    useMax: Boolean,
    private val epochs: Int,
    private val patience: Int,
    private val batch: Int,
    private val perGame: Int,
    rate: Double,
    private val decay: Double
) : Learner<Enc> {
    private val net =
        SetNet(host.shape ?: throw EvalError("ルールに encode / encodeShape の定義が無い"), hidden, hidden2, useMax)
    private val adam = Adam(net.size, rate)
    private val grad = DoubleArray(net.size)
    private var ready = false

    override fun model(): Model? = if (ready) SetModel(host.name, net, emptyMap()) else null

    override fun input(s: Value, seat: Int): Enc = host.encode(s, seat)

    override fun fit(xs: List<Enc>, ys: DoubleArray, games: IntArray, rng: Random): Double {
        if (xs.isEmpty()) return 0.0
        val first = !ready
        if (first) {
            net.fitStats(xs)
            net.randomize(rng)
            ready = true
        }
        val (held, used) = xs.indices.partition { patience > 0 && games[it] % 10 == 9 }
        val usedByGame = used.groupBy { games[it] }.values
        fun heldLoss(): Double {
            var v = 0.0
            for (k in held) v += net.loss(xs[k], ys[k])
            return v / held.size
        }
        val keep = !first && held.isNotEmpty()
        var best = if (keep) heldLoss() else Double.MAX_VALUE
        var bestW: DoubleArray? = if (keep) net.w.copyOf() else null
        var stale = 0
        var loss = 0.0
        for (epoch in 0 until epochs) {
            val order = usedByGame.flatMap { if (perGame in 1 until it.size) it.shuffled(rng).take(perGame) else it }.shuffled(rng)
            loss = 0.0
            var p = 0
            while (p < order.size) {
                val end = if (p + batch < order.size) p + batch else order.size
                grad.fill(0.0)
                for (q in p until end) loss += net.accumulate(xs[order[q]], ys[order[q]], grad)
                adam.step(net.w, grad, 1.0 / (end - p), decay)
                p = end
            }
            loss /= order.size
            if (held.isNotEmpty()) {
                val v = heldLoss()
                if (v < best - 1e-5) {
                    best = v
                    bestW = net.w.copyOf()
                    stale = 0
                } else {
                    stale++
                    if (stale >= patience) break
                }
            }
        }
        bestW?.copyInto(net.w)
        return if (held.isNotEmpty()) best else loss
    }
}

/**
 * 自己対戦で学習。世代ごとに「対戦してデータを集める → モデルを当てはめる」を繰り返す。
 * 同一局面になる選択肢は、無作為に選ぶ時も、評価値で選ぶ時も除く。評価値が今の局面より上がらないコアの移動・交換 (Scored の noGain) は、
 * 評価値で選ぶ時だけ除く。
 *   世代 1: 両者とも無作為に選ぶ。
 *   世代 2 以降: 確率 eps (0.5, 0.25, … 下限 0.1) で無作為、それ以外は前の世代の評価値が最大の手。
 * データ: 選んだ後の局面の入力と、その対戦の結果 (選んだ席の勝ち 1 / 負け 0 / 引き分け 0.5)。
 * 当てはめには直近 window 世代ぶんのデータを使う。
 * データが 1 件も無かった時 (進行が未記述で手が無い など) の戻り値は、パラメータなし (NoneModel)。
 */
fun <X> train(
    host: RuleHost,
    learner: Learner<X>,
    games: Int,
    generations: Int,
    window: Int,
    seed: Long,
    progress: (String) -> Unit
): Model {
    val rng = Random(seed)
    val historyX = ArrayList<List<X>>()
    val historyY = ArrayList<List<Double>>()
    val historyG = ArrayList<List<Int>>()
    val perGeneration = if (games / generations < 1) 1 else games / generations
    var positions = 0L
    for (gen in 0 until generations) {
        val eps = if (gen == 0) 1.0 else if (0.5 / gen < 0.1) 0.1 else 0.5 / gen
        val current = learner.model()
        val xs = ArrayList<X>()
        val ys = ArrayList<Double>()
        val gs = ArrayList<Int>()
        for (g in 0 until perGeneration) {
            val gameXs = ArrayList<X>()
            val seats = ArrayList<Int>()
            val win = playGame(
                host, current, rng.nextLong(1L shl 30),
                { _, scored ->
                    if (rng.nextDouble() < eps) randomIndex(scored, rng) else bestIndex(scored) { rng.nextDouble() }
                },
                { seat, pick ->
                    if (host.actor(pick.next) >= 0) {
                        gameXs.add(learner.input(pick.next, seat))
                        seats.add(seat)
                    }
                }
            )
            for (k in gameXs.indices) {
                xs.add(gameXs[k])
                ys.add(if (win < 0) 0.5 else if (win == seats[k]) 1.0 else 0.0)
                gs.add(gen * perGeneration + g)
            }
        }
        positions += xs.size
        historyX.add(xs)
        historyY.add(ys)
        historyG.add(gs)
        while (historyX.size > (if (window < 1) 1 else window)) {
            historyX.removeAt(0)
            historyY.removeAt(0)
            historyG.removeAt(0)
        }
        val loss = learner.fit(historyX.flatten(), historyY.flatten().toDoubleArray(), historyG.flatten().toIntArray(), rng)
        progress("train: generation=${gen + 1}/$generations eps=$eps games=$perGeneration positions=${xs.size} loss=$loss")
    }
    val meta = LinkedHashMap<String, Any?>()
    meta["games"] = (perGeneration * generations).toLong()
    meta["generations"] = generations.toLong()
    meta["window"] = window.toLong()
    meta["positions"] = positions
    meta["seed"] = seed
    // 学習に使える局面 (手を選んだ後も対戦が続く局面) が 1 つも無かった時は、パラメータなしを返す
    val model = learner.model() ?: NoneModel(host.name, emptyMap())
    return model.withMeta(meta)
}

class DuelResult(val games: Int, val wins: Int, val losses: Int, val draws: Int)

/**
 * a の評価値で選ぶ側と、b の評価値で選ぶ側の対戦 (a 側から見た勝敗)。席は 1 回ごとに入れ替える。
 * random が true の側は無作為に選ぶ (どちらの側も、同一局面になる選択肢は除く。評価値で選ぶ側は、noGain の選択肢も除く)。aSearch / bSearch はそれぞれの側の先読みの指定 (既定は先読みなし)。
 */
fun duel(
    host: RuleHost, a: Model?, aRandom: Boolean, b: Model?, bRandom: Boolean, games: Int, seed: Long,
    aSearch: SearchOptions = SearchOptions(1, 1), bSearch: SearchOptions = SearchOptions(1, 1)
): DuelResult {
    val rng = Random(seed)
    // 先読みの並べ直しに使う乱数は別にする (先読みなしの時の対戦内容を変えないため)
    val worldRng = Random(seed xor 0x5EED)
    var wins = 0
    var losses = 0
    var draws = 0
    for (g in 0 until games) {
        val aSeat = g % 2
        var s: Value = host.initial(rng.nextLong(1L shl 30))
        var plies = 0
        var win = -1
        while (plies < MAX_PLIES) {
            val seat = host.actor(s)
            if (seat < 0) {
                win = host.winner(s)
                break
            }
            val mine = seat == aSeat
            val scored = searchChoices(host, if (mine) a else b, s, if (mine) aSearch else bSearch) {
                worldRng.nextLong(1L shl 30)
            }
            if (scored.isEmpty()) break
            val random = if (mine) aRandom else bRandom
            s = scored[if (random) randomIndex(scored, rng) else bestIndex(scored) { rng.nextDouble() }].next
            plies++
        }
        if (win < 0) draws++ else if (win == aSeat) wins++ else losses++
    }
    return DuelResult(games, wins, losses, draws)
}

/**
 * ニューラルネットワークの勾配の計算を、数値微分 (パラメータを少し動かした時の損失の差) と比べる。
 * 戻り値は差の最大値 (相対値)。
 */
fun gradientCheck(seed: Long): Double {
    val rng = Random(seed)
    val shape = Shape(3, intArrayOf(4, 2), intArrayOf(3, 5), 2, 3)
    val net = SetNet(shape, 5, 6, true)
    fun sample(): Enc {
        val n = rng.nextInt(6)
        val zone = IntArray(n) { rng.nextInt(shape.zones) }
        val index = ArrayList<IntArray>()
        val value = ArrayList<DoubleArray>()
        for (t in 0 until n) {
            val idx = ArrayList<Int>()
            val vals = ArrayList<Double>()
            for (i in shape.cats.indices) {
                idx.add(shape.catOffset[i] + rng.nextInt(shape.cats[i]))
                vals.add(1.0)
            }
            for (i in shape.sets.indices) {
                for (k in 0 until rng.nextInt(4)) {
                    idx.add(shape.setOffset[i] + rng.nextInt(shape.sets[i]))
                    vals.add(1.0)
                }
            }
            for (i in 0 until shape.nums) {
                idx.add(shape.numOffset + i)
                vals.add(rng.nextInt(9).toDouble())
            }
            index.add(idx.toIntArray())
            value.add(vals.toDoubleArray())
        }
        return Enc(DoubleArray(shape.globals) { rng.nextInt(7).toDouble() }, zone, index.toTypedArray(), value.toTypedArray())
    }
    val data = List(40) { sample() }
    val ys = DoubleArray(data.size) { listOf(0.0, 0.5, 1.0)[rng.nextInt(3)] }
    net.fitStats(data)
    net.randomize(rng)
    val grad = DoubleArray(net.size)
    for (k in data.indices) net.accumulate(data[k], ys[k], grad)
    val scratch = DoubleArray(net.size)
    fun loss(): Double {
        var sum = 0.0
        for (k in data.indices) sum += net.accumulate(data[k], ys[k], scratch)
        return sum
    }
    var worst = 0.0
    val h = 1e-5
    for (i in 0 until net.size) {
        val keep = net.w[i]
        net.w[i] = keep + h
        val up = loss()
        net.w[i] = keep - h
        val down = loss()
        net.w[i] = keep
        val numeric = (up - down) / (2 * h)
        val diff = abs(numeric - grad[i]) / (abs(numeric) + abs(grad[i]) + 1e-6)
        if (diff > worst) worst = diff
    }
    return worst
}

/**
 * PC の選び方の確認 (印の付け方と先読みは対象外。.agents/skills/bs-ruleengine1/scripts の repeat-check.cjs と search-check.cjs が調べる)。
 * 評価値と 2 種類の印 (同一局面の repeat、評価値が上がらない noGain) を無作為に付けた選択肢の一覧で、次を確かめる:
 *   bestIndex は、どちらの印も無いものの中で評価値が最大の番号を返す。そういうものが無ければ、repeat の無いものの中で最大の番号を返す /
 *   randomIndex は、repeat の無いものだけを、どれも同じくらいの回数選ぶ / すべてに repeat が付いている時は、どちらもエラーになる
 * 戻り値は最初に見つけた誤りの説明 (無ければ null)
 */
fun selectionCheck(seed: Long): String? {
    val rng = Random(seed)
    val dummy: Value = IntV(0)
    var highestMarked = 0
    var highestNoGain = 0
    var onlyNoGain = 0
    for (round in 0 until 2000) {
        val n = 1 + rng.nextInt(8)
        val list = List(n) { Scored(dummy, dummy, rng.nextInt(6) / 5.0, rng.nextInt(3) == 0, rng.nextInt(3) == 0) }
        val open = list.indices.filter { !list[it].repeat }
        if (open.isEmpty()) {
            for (name in listOf("bestIndex", "randomIndex")) {
                val failed = try {
                    if (name == "bestIndex") bestIndex(list) { rng.nextDouble() } else randomIndex(list, rng)
                    false
                } catch (e: EvalError) {
                    true
                }
                if (!failed) return "すべて同一局面なのに $name がエラーにならない"
            }
            continue
        }
        val plain = open.filter { !list[it].noGain }
        val pool = if (plain.isEmpty()) open else plain
        val top = pool.maxOf { list[it].value }
        if (list.any { it.repeat && it.value > top }) highestMarked++
        if (plain.isEmpty()) onlyNoGain++ else if (open.any { list[it].value > top }) highestNoGain++
        val b = bestIndex(list) { rng.nextDouble() }
        if (b !in pool || list[b].value != top) return "bestIndex が、印の無い選択肢の最大を選ばない"
        if (round >= 100) continue   // 回数を数える確認は時間がかかるので、最初の 100 回だけ
        val counts = IntArray(n)
        for (k in 0 until 200 * open.size) counts[randomIndex(list, rng)]++
        for (i in 0 until n) {
            if (i !in open && counts[i] > 0) return "randomIndex が、印の付いた選択肢を選んだ"
            if (i in open && (counts[i] < 120 || counts[i] > 280)) return "randomIndex の選び方が偏っている (${counts[i]} 回。期待 200 回)"
        }
    }
    return if (highestMarked == 0 || highestNoGain == 0 || onlyNoGain == 0) {
        "印の付いた選択肢の評価値が最大になる場合か、noGain のものしか残らない場合を、1 度も調べていない"
    } else null
}
