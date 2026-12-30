// 🤖 AI 生成
package jp.local.bscardscouter

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.view.View

class OverlayView(context: Context) : View(context) {
    var cards: List<TrackedCard> = emptyList()
        set(value) {
            field = value
            invalidate()
        }

    private val density = resources.displayMetrics.density
    private val frame = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeWidth = 3 * density
        color = Color.YELLOW
    }
    private val background = Paint().apply { color = Color.argb(200, 0, 0, 0) }
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        textSize = 18 * density
    }

    override fun onDraw(canvas: Canvas) {
        for (card in cards) {
            val outline = Path()
            card.quad.points.forEachIndexed { i, p ->
                if (i == 0) outline.moveTo(p.x * width, p.y * height) else outline.lineTo(p.x * width, p.y * height)
            }
            outline.close()
            canvas.drawPath(outline, frame)

            val left = card.quad.points.minOf { it.x } * width
            val top = card.quad.points.minOf { it.y } * height
            // … は読取待ち、? は読取失敗
            val label = card.cardNo ?: if (card.tried) "?" else "…"
            val pad = 4 * density
            canvas.drawRect(left, top, left + text.measureText(label) + 2 * pad, top + text.textSize + 2 * pad, background)
            canvas.drawText(label, left + pad, top + pad - text.ascent(), text)
        }
    }
}
