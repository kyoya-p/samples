package com.bscardscouter.app

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.util.AttributeSet
import android.view.View

data class CardOverlayItem(
    val index: Int,
    val cardNo: String,
    val cardName: String,
    val confidence: Float,
    val quad: List<Pair<Float, Float>>,
    val bbox: RectF,
)

class OverlayView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null,
) : View(context, attrs) {

    private var srcWidth: Int = 1
    private var srcHeight: Int = 1
    private var items: List<CardOverlayItem> = emptyList()

    private val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeWidth = 6f
    }
    private val bgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.FILL
        color = Color.argb(215, 15, 23, 42)
    }
    private val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        textSize = 36f
        isFakeBoldText = true
    }
    private val subPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        textSize = 26f
    }

    fun updateResults(imageW: Int, imageH: Int, newItems: List<CardOverlayItem>) {
        srcWidth = imageW.coerceAtLeast(1)
        srcHeight = imageH.coerceAtLeast(1)
        items = newItems
        postInvalidate()
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val sx = width.toFloat() / srcWidth.toFloat()
        val sy = height.toFloat() / srcHeight.toFloat()

        for (item in items) {
            val isUnk = item.cardNo == "UNK" || item.cardNo == "UNKNOWN" // 🤖 UNK表記統一
            val col = when {
                isUnk -> Color.rgb(245, 158, 11)
                item.confidence >= 0.8f -> Color.rgb(34, 197, 94)
                else -> Color.rgb(56, 189, 248)
            }
            strokePaint.color = col
            subPaint.color = col

            if (item.quad.size == 4) {
                val path = Path().apply {
                    moveTo(item.quad[0].first * sx, item.quad[0].second * sy)
                    for (i in 1 until 4) lineTo(item.quad[i].first * sx, item.quad[i].second * sy)
                    close()
                }
                canvas.drawPath(path, strokePaint)
            }

            val top = "#${item.index} ${if (isUnk) "UNK" else item.cardNo}"
            // 🤖 UNK時でもカード名があれば必ずオーバーレイ描画する
            val sub = when {
                item.cardName.isNotBlank() && !isUnk -> "${item.cardName} ${(item.confidence * 100).toInt()}%"
                item.cardName.isNotBlank() -> item.cardName
                else -> ""
            }
            val tw = maxOf(textPaint.measureText(top), if (sub.isNotEmpty()) subPaint.measureText(sub) else 0f) + 24f
            val th = if (sub.isNotEmpty()) 84f else 52f
            val lx = (item.bbox.left * sx).coerceIn(4f, (width - tw - 4f).coerceAtLeast(4f))
            val ly = (item.bbox.top * sy).coerceIn(4f, (height - th - 4f).coerceAtLeast(4f))

            canvas.drawRoundRect(lx, ly, lx + tw, ly + th, 10f, 10f, bgPaint)
            canvas.drawRoundRect(lx, ly, lx + tw, ly + th, 10f, 10f, strokePaint.apply { strokeWidth = 3f })
            strokePaint.strokeWidth = 6f
            canvas.drawText(top, lx + 12f, ly + 38f, textPaint)
            if (sub.isNotEmpty()) canvas.drawText(sub, lx + 12f, ly + 70f, subPaint)
        }
    }
}
