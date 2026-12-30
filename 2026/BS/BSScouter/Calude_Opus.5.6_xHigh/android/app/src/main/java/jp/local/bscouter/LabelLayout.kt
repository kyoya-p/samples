// 🤖 AI生成 (Claude Opus 5.6, 2026-12-28): ラベルの折り返しと配置。Android 依存が無く PC 上で単体テスト可能 (bscouter/overlay.py と同じ規則)
package jp.local.bscouter

import kotlin.math.abs

/** 左上 (x, y) と大きさ */
data class Box(val x: Float, val y: Float, val w: Float, val h: Float)

object LabelLayout {
    private const val NO_HEAD = "ーぁぃぅぇぉっゃゅょァィゥェォッャュョ・、。）」』"      // 行頭に置かない文字

    /** width(文字列) が limit 以下になるよう折り返す。文字は省略しない。 */
    fun wrap(text: String, limit: Float, width: (String) -> Float): List<String> {
        val lines = mutableListOf("")
        for (ch in text) {
            val last = lines.lastIndex
            if (lines[last].isNotEmpty() && width(lines[last] + ch) > limit) {
                var head = ""
                while (lines[last].length > 1 && (head + ch)[0] in NO_HEAD) { head = lines[last].takeLast(1) + head; lines[last] = lines[last].dropLast(1) }
                lines.add(head + ch)
            } else lines[last] += ch
        }
        return lines.map { it.trim() }
    }

    /** カードごとのラベル幅の上限: 同じ段の隣のカードとの中心間隔 (隣が無ければカード幅の 1.7 倍)。cards は外接矩形 */
    fun room(cards: List<Box>, screenW: Float, min: Float): List<Float> = cards.mapIndexed { i, c ->
        val cx = c.x + c.w / 2; val cy = c.y + c.h / 2
        val gaps = cards.filterIndexed { k, o -> k != i && abs(o.y + o.h / 2 - cy) < 0.6f * c.h }.map { abs(it.x + it.w / 2 - cx) }.filter { it > 0.5f * c.w }
        maxOf(min, minOf(1.7f * c.w, (gaps.minOrNull() ?: Float.MAX_VALUE) * 0.97f, maxOf(2 * minOf(cx, screenW - cx), c.w)))
    }

    /** カード中央に置き、先に置いたものと重なる時は近い方の上下へずらす。 */
    fun place(centers: List<Pair<Float, Float>>, sizes: List<Pair<Float, Float>>, w: Float, h: Float): List<Box> {
        val out = arrayOfNulls<Box>(sizes.size); val done = mutableListOf<Box>()
        for (i in sizes.indices.sortedWith(compareBy({ centers[it].second }, { centers[it].first }))) {
            val (bw, bh) = sizes[i]
            val x = (centers[i].first - bw / 2).coerceIn(0f, maxOf(0f, w - bw)); val y0 = (centers[i].second - bh / 2).coerceIn(0f, maxOf(0f, h - bh))
            val near = done.filter { x < it.x + it.w && it.x < x + bw }
            val ys = listOf(y0) + near.flatMap { listOf(it.y + it.h + 1, it.y - bh - 1) }.filter { it in 0f..maxOf(0f, h - bh) }
            val y = ys.filter { v -> near.none { v < it.y + it.h && it.y < v + bh } }.minByOrNull { abs(it - y0) } ?: y0
            Box(x, y, bw, bh).let { out[i] = it; done.add(it) }
        }
        return out.map { it!! }
    }
}
