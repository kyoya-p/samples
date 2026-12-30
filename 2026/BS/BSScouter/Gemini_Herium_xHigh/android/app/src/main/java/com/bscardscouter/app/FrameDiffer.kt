package com.bscardscouter.app

import android.graphics.Bitmap
import kotlin.math.abs

/**
 * Lightweight frame difference gate on Android to skip identical static frames
 * and reduce radio usage, battery drain, and device heat.
 */
class FrameDiffer(private val sampleSize: Int = 32) {
    private var prevLuma: IntArray? = null

    fun meanDiff(bitmap: Bitmap): Float {
        val scaled = Bitmap.createScaledBitmap(bitmap, sampleSize, sampleSize, false)
        val pixels = IntArray(sampleSize * sampleSize)
        scaled.getPixels(pixels, 0, sampleSize, 0, 0, sampleSize, sampleSize)
        val curr = IntArray(pixels.size) { i ->
            val p = pixels[i]
            val r = (p shr 16) and 0xFF
            val g = (p shr 8) and 0xFF
            val b = p and 0xFF
            (r * 3 + g * 6 + b) / 10
        }
        scaled.recycle()

        val prev = prevLuma
        prevLuma = curr
        if (prev == null || prev.size != curr.size) return 999f

        var sum = 0L
        for (i in curr.indices) sum += abs(curr[i] - prev[i])
        return sum.toFloat() / curr.size.toFloat()
    }

    fun reset() {
        prevLuma = null
    }
}
