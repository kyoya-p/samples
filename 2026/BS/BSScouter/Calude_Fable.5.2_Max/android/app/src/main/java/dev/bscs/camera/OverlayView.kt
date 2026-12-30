// 🤖 AI 作成 (Claude Fable 5.2): 認識結果の重ね描き (カードの枠と cardNo・カード名)
package dev.bscs.camera

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Typeface
import android.util.AttributeSet
import android.view.View
import dev.bscs.core.CardResult
import dev.bscs.core.OverlayMath
import kotlin.math.max
import kotlin.math.min

class OverlayView @JvmOverloads constructor(context: Context, attrs: AttributeSet? = null) : View(context, attrs) {
    private var cards: List<CardResult> = emptyList()
    private var imageW = 0
    private var imageH = 0
    private val density = resources.displayMetrics.density
    private val stroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeWidth = 3f * density
        strokeJoin = Paint.Join.ROUND
    }
    private val plate = Paint().apply { style = Paint.Style.FILL }
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        textSize = 14f * density
        typeface = Typeface.DEFAULT_BOLD
    }
    private val path = Path()

    /** 表示する結果と、その結果が指している画像の寸法 (正立させた状態)。画像は画面に全体が収まるよう中央に置かれている前提。 */
    fun setCards(list: List<CardResult>, width: Int, height: Int) {
        cards = list
        imageW = width
        imageH = height
        invalidate()
    }

    fun clear() {
        if (cards.isEmpty()) return
        cards = emptyList()
        invalidate()
    }

    val cardCount: Int get() = cards.size

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        if (cards.isEmpty() || imageW <= 0 || imageH <= 0) return
        val rect = OverlayMath.fitCenter(width.toFloat(), height.toFloat(), imageW.toFloat(), imageH.toFloat())
        val baseSize = 14f * density
        val pad = 4f * density
        for (card in cards) {
            val quad = card.quad ?: continue
            val p = OverlayMath.mapQuad(quad, rect)
            val color = colorOf(card.state)
            path.reset()
            path.moveTo(p[0], p[1])
            for (i in 1..3) path.lineTo(p[i * 2], p[i * 2 + 1])
            path.close()
            stroke.color = color
            canvas.drawPath(path, stroke)

            val (line1, line2) = card.label()
            var left = min(min(p[0], p[2]), min(p[4], p[6]))
            var top = min(min(p[1], p[3]), min(p[5], p[7]))
            // ラベルはカードの幅に収まるよう文字を縮める (長いカード名が隣のカードにかぶらないように)
            val cardWidth = max(max(p[0], p[2]), max(p[4], p[6])) - left
            val limit = max(cardWidth - pad * 2, 40f * density)
            text.textSize = baseSize
            var textWidth = max(text.measureText(line1), text.measureText(line2))
            if (textWidth > limit) {
                text.textSize = max(baseSize * limit / textWidth, 9f * density)
                textWidth = max(text.measureText(line1), text.measureText(line2))
            }
            val lineHeight = text.textSize * 1.25f
            val w = textWidth + pad * 2
            val h = (if (line2.isEmpty()) lineHeight else lineHeight * 2) + pad
            left = left.coerceIn(0f, max(0f, width - w))
            top = top.coerceIn(0f, max(0f, height - h))
            plate.color = (color and 0x00ffffff) or 0xcc000000.toInt()
            canvas.drawRect(left, top, left + w, top + h, plate)
            canvas.drawText(line1, left + pad, top + lineHeight * 0.85f, text)
            if (line2.isNotEmpty()) canvas.drawText(line2, left + pad, top + lineHeight * 1.85f, text)
        }
    }

    companion object {
        const val COLOR_CONFIRMED = 0xff1b8f4d.toInt()
        const val COLOR_PENDING = 0xffb37400.toInt()
        const val COLOR_UNKNOWN = 0xffc62828.toInt()

        fun colorOf(state: String): Int = when (state) {
            "confirmed" -> COLOR_CONFIRMED
            "pending" -> COLOR_PENDING
            else -> COLOR_UNKNOWN
        }
    }
}
