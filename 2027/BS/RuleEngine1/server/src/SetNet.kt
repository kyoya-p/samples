// 🤖 AI 生成: 札の集まりを入力にするニューラルネットワーク (評価値の計算と、勾配の計算)
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.pow
import kotlin.math.sqrt
import kotlin.math.tanh
import kotlin.random.Random

/**
 * 構造 (札の並び順に依らない):
 *   1. 札 1 枚ごと:     h = tanh(A·x + a)            x は札 1 枚ぶんの入力 (長さ shape.dim)、h は長さ hidden
 *   2. 置き場ごとに集約: S[z] = Σ h / zoneScale[z]    置き場 z にある札の h の合計
 *                       M[z] = max h                 同じく要素ごとの最大 (札が無ければ 0)。useMax が true の時だけ
 *   3. 全体:            g = tanh(B·u + b)            u = [札以外の数値, S[0], S[1], …, M[0], M[1], …]、g は長さ hidden2
 *   4. 出力:            評価値 = 1 / (1 + exp(-(c·g + c0)))   0〜1
 * 数値の入力は (値 - 平均) / 標準偏差 に直してから使う (平均などは学習の最初に集めたデータで決めて固定)。
 */
class SetNet(val shape: Shape, val hidden: Int, val hidden2: Int, val useMax: Boolean) {
    private val d = shape.dim
    private val zones = shape.zones
    private val g = shape.globals
    private val sumBase = g
    private val maxBase = g + zones * hidden
    val inputs2 = g + zones * hidden * (if (useMax) 2 else 1)

    // パラメータは 1 本の配列 w に並べる: A (位置 f の列が f*hidden から hidden 個), a, B (行ごと), b, c, c0
    private val offA = 0
    private val offa = d * hidden
    private val offB = offa + hidden
    private val offb = offB + hidden2 * inputs2
    private val offc = offb + hidden2
    private val offc0 = offc + hidden2
    val size = offc0 + 1
    val w = DoubleArray(size)

    val numMean = DoubleArray(shape.nums)
    val numStd = DoubleArray(shape.nums) { 1.0 }
    val globalMean = DoubleArray(g)
    val globalStd = DoubleArray(g) { 1.0 }
    val zoneScale = DoubleArray(zones) { 1.0 }

    // 計算用の作業領域
    private val h = DoubleArray(hidden)
    private val u = DoubleArray(inputs2)
    private val du = DoubleArray(inputs2)
    private val g2 = DoubleArray(hidden2)
    private val maxToken = IntArray(zones * hidden)
    private var tokenH = DoubleArray(0)

    /** パラメータを乱数で初期化 (層の入出力の数に応じた幅の一様乱数。定数項は 0) */
    fun randomize(rng: Random) {
        w.fill(0.0)
        val active = shape.cats.size + shape.sets.size + shape.nums
        val limA = sqrt(6.0 / ((if (active < 1) 1 else active) + hidden))
        for (i in offA until offa) w[i] = (rng.nextDouble() * 2 - 1) * limA
        val limB = sqrt(6.0 / (inputs2 + hidden2))
        for (i in offB until offb) w[i] = (rng.nextDouble() * 2 - 1) * limB
        val limC = sqrt(6.0 / (hidden2 + 1))
        for (i in offc until offc0) w[i] = (rng.nextDouble() * 2 - 1) * limC
    }

    /** 数値の入力の平均・標準偏差と、置き場ごとの札の平均枚数を data から決める */
    fun fitStats(data: List<Enc>) {
        if (data.isEmpty()) return
        val gSum = DoubleArray(g)
        val gSq = DoubleArray(g)
        val nSum = DoubleArray(shape.nums)
        val nSq = DoubleArray(shape.nums)
        val zCount = DoubleArray(zones)
        var tokens = 0L
        for (e in data) {
            for (j in 0 until g) {
                gSum[j] += e.globals[j]
                gSq[j] += e.globals[j] * e.globals[j]
            }
            for (t in e.zone.indices) {
                tokens++
                zCount[e.zone[t]] += 1.0
                val idx = e.index[t]
                val vals = e.value[t]
                for (k in idx.indices) {
                    val n = idx[k] - shape.numOffset
                    if (n >= 0) {
                        nSum[n] += vals[k]
                        nSq[n] += vals[k] * vals[k]
                    }
                }
            }
        }
        fun std(sum: Double, sq: Double, count: Double): Double {
            val mean = sum / count
            val v = sq / count - mean * mean
            return if (v < 1e-12) 1.0 else sqrt(v)
        }
        val count = data.size.toDouble()
        for (j in 0 until g) {
            globalMean[j] = gSum[j] / count
            globalStd[j] = std(gSum[j], gSq[j], count)
        }
        if (tokens > 0) {
            for (n in 0 until shape.nums) {
                numMean[n] = nSum[n] / tokens
                numStd[n] = std(nSum[n], nSq[n], tokens.toDouble())
            }
        }
        for (z in 0 until zones) zoneScale[z] = if (zCount[z] / count < 1.0) 1.0 else zCount[z] / count
    }

    private fun inputValue(f: Int, raw: Double): Double {
        val n = f - shape.numOffset
        return if (n >= 0) (raw - numMean[n]) / numStd[n] else raw
    }

    /** 1〜4 の計算。keep が true なら札ごとの h を tokenH に残す (勾配の計算用) */
    private fun forward(e: Enc, keep: Boolean): Double {
        val n = e.zone.size
        if (keep && tokenH.size < n * hidden) tokenH = DoubleArray(n * hidden)
        u.fill(0.0)
        if (useMax) maxToken.fill(-1)
        for (j in 0 until g) u[j] = (e.globals[j] - globalMean[j]) / globalStd[j]
        for (t in 0 until n) {
            for (i in 0 until hidden) h[i] = w[offa + i]
            val idx = e.index[t]
            val vals = e.value[t]
            for (k in idx.indices) {
                val v = inputValue(idx[k], vals[k])
                if (v == 0.0) continue
                val col = offA + idx[k] * hidden
                for (i in 0 until hidden) h[i] += v * w[col + i]
            }
            val z = e.zone[t]
            val scale = 1.0 / zoneScale[z]
            for (i in 0 until hidden) {
                val a = tanh(h[i])
                if (keep) tokenH[t * hidden + i] = a
                u[sumBase + z * hidden + i] += a * scale
                if (useMax) {
                    val m = z * hidden + i
                    if (maxToken[m] < 0 || a > u[maxBase + m]) {
                        maxToken[m] = t
                        u[maxBase + m] = a
                    }
                }
            }
        }
        var out = w[offc0]
        for (k in 0 until hidden2) {
            var s = w[offb + k]
            val row = offB + k * inputs2
            for (j in 0 until inputs2) s += w[row + j] * u[j]
            val a = tanh(s)
            g2[k] = a
            out += w[offc + k] * a
        }
        return 1.0 / (1.0 + exp(-out))
    }

    /** 評価値 (0〜1) */
    fun predict(e: Enc): Double {
        if (e.globals.size != g) throw IllegalStateException("入力の大きさが違う")
        return forward(e, false)
    }

    private fun logLoss(p: Double, y: Double): Double {
        val pc = if (p < 1e-9) 1e-9 else if (p > 1.0 - 1e-9) 1.0 - 1e-9 else p
        return -(y * ln(pc) + (1.0 - y) * ln(1.0 - pc))
    }

    /** 正解 y (勝ち 1 / 負け 0 / 引き分け 0.5) との対数損失 */
    fun loss(e: Enc, y: Double): Double = logLoss(forward(e, false), y)

    /** 1 件ぶんの学習。対数損失を返し、その勾配を grad に足す */
    fun accumulate(e: Enc, y: Double, grad: DoubleArray): Double {
        val p = forward(e, true)
        val delta = p - y
        grad[offc0] += delta
        du.fill(0.0)
        for (k in 0 until hidden2) {
            grad[offc + k] += delta * g2[k]
            val dk = delta * w[offc + k] * (1.0 - g2[k] * g2[k])
            grad[offb + k] += dk
            val row = offB + k * inputs2
            for (j in 0 until inputs2) {
                grad[row + j] += dk * u[j]
                du[j] += dk * w[row + j]
            }
        }
        for (t in e.zone.indices) {
            val z = e.zone[t]
            val scale = 1.0 / zoneScale[z]
            for (i in 0 until hidden) {
                val a = tokenH[t * hidden + i]
                var dh = du[sumBase + z * hidden + i] * scale
                if (useMax && maxToken[z * hidden + i] == t) dh += du[maxBase + z * hidden + i]
                h[i] = dh * (1.0 - a * a)
                grad[offa + i] += h[i]
            }
            val idx = e.index[t]
            val vals = e.value[t]
            for (k in idx.indices) {
                val v = inputValue(idx[k], vals[k])
                if (v == 0.0) continue
                val col = offA + idx[k] * hidden
                for (i in 0 until hidden) grad[col + i] += v * h[i]
            }
        }
        return logLoss(p, y)
    }
}

/** パラメータの更新 (Adam)。勾配の移動平均 m と、勾配の 2 乗の移動平均 v から更新幅を決める */
class Adam(size: Int, private val rate: Double) {
    private val m = DoubleArray(size)
    private val v = DoubleArray(size)
    private var steps = 0

    /** grad に scale を掛けた勾配 (+ decay × パラメータ) で w を 1 回更新 */
    fun step(w: DoubleArray, grad: DoubleArray, scale: Double, decay: Double) {
        steps++
        val b1 = 0.9
        val b2 = 0.999
        val c1 = 1.0 - b1.pow(steps)
        val c2 = 1.0 - b2.pow(steps)
        for (i in w.indices) {
            val gi = grad[i] * scale + decay * w[i]
            m[i] = b1 * m[i] + (1.0 - b1) * gi
            v[i] = b2 * v[i] + (1.0 - b2) * gi * gi
            w[i] -= rate * (m[i] / c1) / (sqrt(v[i] / c2) + 1e-8)
        }
    }
}
