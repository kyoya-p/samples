// 🤖 AI生成 (Claude Opus 5.6): 認識結果をプレビューへ重ねる
package jp.local.bscouter

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Typeface
import android.view.View

class OverlayView(context: Context) : View(context) {
    private var reply: FrameReply? = null
    private val d = resources.displayMetrics.density
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = 3 * d }
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = -1; textAlign = Paint.Align.CENTER; typeface = Typeface.DEFAULT_BOLD }

    fun show(r: FrameReply?) { reply = r; postInvalidate() }

    override fun onDraw(canvas: Canvas) {
        val r = reply ?: return
        if (r.width == 0) return
        val s = minOf(width.toFloat() / r.width, height.toFloat() / r.height)      // PreviewView の FIT_CENTER と同じ変換
        val ox = (width - r.width * s) / 2; val oy = (height - r.height * s) / 2
        // 🤖 AI 修正 (2026-12-28): カード名を No の下に表示。並んだカードのラベルが重ならないよう折り返して配置
        val quads = r.cards.map { c -> FloatArray(8) { k -> c.quad[k] * s + if (k % 2 == 0) ox else oy } }
        val rects = quads.map { q ->
            val xs = q.filterIndexed { k, _ -> k % 2 == 0 }; val ys = q.filterIndexed { k, _ -> k % 2 == 1 }
            Box(xs.min(), ys.min(), xs.max() - xs.min(), ys.max() - ys.min())
        }
        val centers = quads.map { q -> (q[0] + q[2] + q[4] + q[6]) / 4 to (q[1] + q[3] + q[5] + q[7]) / 4 }
        val pad = 8 * d
        val texts = r.cards.zip(LabelLayout.room(rects, width.toFloat(), 60 * d)).map { (c, limit) ->
            val t = "${c.slot}  ${c.label}"      // 🤖 AI 修正 (2026-12-29): 識別不可は UNK 表示
            text.textSize = 15 * d
            while (text.textSize > 10 * d && text.measureText(t) + pad > limit) text.textSize -= d / 2
            val size = text.textSize; val w1 = text.measureText(t)
            text.textSize = maxOf(11 * d, size * 0.82f)
            val lines = if (c.no != null && c.name.isNotEmpty()) LabelLayout.wrap(c.name, maxOf(limit - pad, text.textSize * 2)) { text.measureText(it) } else emptyList()
            Label(t, lines, size, text.textSize, maxOf(w1, lines.maxOfOrNull { text.measureText(it) } ?: 0f) + pad)
        }
        val boxes = LabelLayout.place(centers, texts.map { it.width to it.height }, width.toFloat(), height.toFloat())
        for ((i, c) in r.cards.withIndex()) {
            line.color = colorOf(c.status)
            val q = quads[i]; val p = Path()
            p.moveTo(q[0], q[1]); for (k in 1 until 4) p.lineTo(q[k * 2], q[k * 2 + 1])
            p.close(); canvas.drawPath(p, line)
        }
        for ((i, l) in texts.withIndex()) {                                        // 枠線がラベルを横切らないよう後から描く
            val b = boxes[i]; fill.color = colorOf(r.cards[i].status)
            canvas.drawRoundRect(b.x, b.y, b.x + b.w, b.y + b.h, 4 * d, 4 * d, fill)
            text.textSize = l.size; canvas.drawText(l.no, b.x + b.w / 2, b.y + l.size * 1.05f, text)
            text.textSize = l.nameSize
            l.name.forEachIndexed { k, x -> canvas.drawText(x, b.x + b.w / 2, b.y + l.size * 1.3f + l.nameSize * (1.25f * k + 0.95f), text) }
        }
    }

    private class Label(val no: String, val name: List<String>, val size: Float, val nameSize: Float, val width: Float) {
        val height get() = size * 1.4f + name.size * nameSize * 1.25f
    }

    private fun colorOf(status: String) = when (status) { "verified", "confirmed" -> 0xFF28AA3C; "identified" -> 0xFF1478C8; "tentative" -> 0xFFC86E00; "unknown" -> 0xFFD21E1E; else -> 0xFF6E6E6E }.toInt()
}
