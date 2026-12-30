// 🤖[AI 生成 (Claude)]
package jp.bsscouter.camera

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.view.View
import jp.bsscouter.core.Card

/** プレビュー (FIT_CENTER) の上に認識結果を描く */
class OverlayView(context: Context) : View(context) {
    internal var cards: List<Card> = emptyList()
        private set
    private var imageWidth = 3
    private var imageHeight = 4
    private val density = resources.displayMetrics.density
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = 3 * density }
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply { textSize = 15 * density; textAlign = Paint.Align.CENTER; isFakeBoldText = true }
    private val back = Paint().apply { color = Color.argb(200, 0, 0, 0) }

    fun show(newCards: List<Card>, width: Int, height: Int) {
        cards = newCards
        imageWidth = width
        imageHeight = height
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        val scale = minOf(width.toFloat() / imageWidth, height.toFloat() / imageHeight)
        val w = imageWidth * scale
        val h = imageHeight * scale
        val left = (width - w) / 2
        val top = (height - h) / 2
        for (card in cards) {
            val color = when (card.status) {
                "confirmed" -> Color.rgb(60, 220, 80)
                "recognized" -> Color.rgb(40, 190, 230)
                "tentative" -> Color.rgb(255, 210, 0)
                "pending" -> Color.LTGRAY
                else -> Color.rgb(235, 60, 60)
            }
            line.color = color
            text.color = color
            val points = card.quad.map { (x, y) -> left + x * w to top + y * h }
            val path = Path()
            points.forEachIndexed { i, (x, y) -> if (i == 0) path.moveTo(x, y) else path.lineTo(x, y) }
            path.close()
            canvas.drawPath(path, line)
            val cx = points.map { it.first }.average().toFloat()
            val cy = points.map { it.second }.average().toFloat()
            val half = text.measureText(card.label) / 2 + 4 * density
            canvas.drawRect(cx - half, cy - text.textSize, cx + half, cy + text.textSize * 0.4f, back)
            canvas.drawText(card.label, cx, cy, text)
        }
    }
}
