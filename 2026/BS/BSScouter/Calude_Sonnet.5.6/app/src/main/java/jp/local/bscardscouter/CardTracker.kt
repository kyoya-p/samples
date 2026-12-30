// 🤖 AI 生成
package jp.local.bscardscouter

import kotlin.math.hypot

/** 画像全体を 0..1 とした座標 */
data class CardPoint(val x: Float, val y: Float)

/** カードの 4 頂点 (周回順) */
data class CardQuad(val points: List<CardPoint>) {
    val center get() = CardPoint(points.map { it.x }.sum() / points.size, points.map { it.y }.sum() / points.size)

    /** 短辺の長さ (正規化座標上の目安) */
    val shortSide get() = minOf(distance(points[0], points[1]), distance(points[1], points[2]))

    private fun distance(a: CardPoint, b: CardPoint) = hypot(a.x - b.x, a.y - b.y)
}

/** cardNo が null で tried なら読取失敗 */
data class TrackedCard(val id: Int, val quad: CardQuad, val cardNo: String?, val tried: Boolean)

/** フレーム間で同じ位置のカードを対応付け、読んだ番号を保持 */
class CardTracker {
    private class Track(val id: Int, var quad: CardQuad) {
        var cardNo: String? = null
        var missed = 0
        var readOrder = 0 // 0 は未読。小さいほど先に読む
        fun snapshot() = TrackedCard(id, quad, cardNo, readOrder > 0)
    }

    private val tracks = mutableListOf<Track>()
    private var nextId = 1
    private var reads = 0

    /** 検出結果を反映。一時的な検出漏れは MAX_MISSED フレームまで表示を維持 */
    @Synchronized
    fun update(quads: List<CardQuad>): List<TrackedCard> {
        val free = tracks.toMutableList()
        val added = mutableListOf<Track>()
        for (quad in quads) {
            val track = nearest(free, quad)
            if (track == null) {
                added += Track(nextId++, quad)
            } else {
                free -= track
                track.quad = quad
                track.missed = 0
            }
        }
        free.forEach { it.missed++ }
        tracks.removeAll { it.missed > MAX_MISSED }
        tracks += added
        return snapshot()
    }

    /** 撮影画像の検出結果から次に読むカードを選択。未読を優先し、読了後は古い順に再確認 */
    @Synchronized
    fun pick(quads: List<CardQuad>): Pair<Int, CardQuad>? =
        quads.mapNotNull { quad -> nearest(tracks, quad)?.let { it to quad } }
            .minByOrNull { (track, _) -> track.readOrder }
            ?.let { (track, quad) -> track.id to quad }

    /** 読取失敗 (null) の場合は以前の番号を維持 */
    @Synchronized
    fun setCardNo(id: Int, cardNo: String?): List<TrackedCard> {
        tracks.find { it.id == id }?.let {
            it.cardNo = cardNo ?: it.cardNo
            it.readOrder = ++reads
        }
        return snapshot()
    }

    private fun snapshot() = tracks.take(CardParser.MAX_CARDS).map { it.snapshot() }

    private fun nearest(candidates: List<Track>, quad: CardQuad): Track? {
        val center = quad.center
        fun distance(track: Track) = track.quad.center.let { hypot(it.x - center.x, it.y - center.y) }
        return candidates.minByOrNull { distance(it) }?.takeIf { distance(it) < quad.shortSide / 2 }
    }

    private companion object {
        const val MAX_MISSED = 5
    }
}
