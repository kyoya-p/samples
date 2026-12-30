// 🤖 AI 作成 (Claude Fable 5.2): カメラの RGBA フレームを縮小して JPEG にする (バッファを使い回してメモリの増減を抑える)
package dev.bscs.camera

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Rect
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import kotlin.math.max
import kotlin.math.roundToInt

class FrameEncoder {
    /** 結果。data は次の encode まで有効 (中身は使い回す)。先頭から length バイトが JPEG。 */
    class Jpeg(val data: ByteArray, val length: Int, val width: Int, val height: Int)

    private class Stream(size: Int) : ByteArrayOutputStream(size) {
        fun array(): ByteArray = buf
        fun length(): Int = count
    }

    private var frame: Bitmap? = null
    private var scaled: Bitmap? = null
    private var canvas: Canvas? = null
    private var tight: ByteBuffer? = null
    private var row: ByteArray? = null
    private var out = Stream(INITIAL_STREAM)
    private val paint = Paint(Paint.FILTER_BITMAP_FLAG)
    private val src = Rect()
    private val dst = Rect()

    /**
     * RGBA (1 画素 4 バイト、1 行 rowStride バイト) を、長辺が longSide 以下になるよう縮めて JPEG にする。
     * 拡大はしない。quality は 30〜95。
     */
    @Synchronized
    fun encode(buffer: ByteBuffer, width: Int, height: Int, rowStride: Int, longSide: Int, quality: Int): Jpeg {
        require(width > 0 && height > 0 && rowStride >= width * 4) { "フレームの寸法が不正: ${width}x$height stride=$rowStride" }
        val bmp = load(buffer, width, height, rowStride)
        val scale = minOf(1f, longSide / max(width, height).toFloat())
        var target = bmp
        if (scale < 0.999f) {
            val w = max(1, (width * scale).roundToInt())
            val h = max(1, (height * scale).roundToInt())
            var s = scaled
            if (s == null || s.width != w || s.height != h) {
                s?.recycle()
                s = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
                scaled = s
                canvas = Canvas(s)
            }
            src.set(0, 0, width, height)
            dst.set(0, 0, w, h)
            canvas!!.drawBitmap(bmp, src, dst, paint)
            target = s
        }
        out.reset()
        target.compress(Bitmap.CompressFormat.JPEG, quality.coerceIn(30, 95), out)
        return Jpeg(out.array(), out.length(), target.width, target.height)
    }

    private fun load(buffer: ByteBuffer, width: Int, height: Int, rowStride: Int): Bitmap {
        var bmp = frame
        if (bmp == null || bmp.width != width || bmp.height != height) {
            bmp?.recycle()
            bmp = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
            frame = bmp
        }
        val view = buffer.duplicate()
        view.clear()
        if (rowStride == width * 4 && view.remaining() >= width * height * 4) {
            view.limit(width * height * 4)
            bmp.copyPixelsFromBuffer(view)
            return bmp
        }
        // 行の終わりに余白がある端末: 余白を除いて詰め直す
        val need = width * height * 4
        var t = tight
        if (t == null || t.capacity() != need) {
            t = ByteBuffer.allocateDirect(need)
            tight = t
        }
        var r = row
        if (r == null || r.size != width * 4) {
            r = ByteArray(width * 4)
            row = r
        }
        t.clear()
        for (y in 0 until height) {
            view.position(y * rowStride)
            view.get(r, 0, width * 4)
            t.put(r)
        }
        t.rewind()
        bmp.copyPixelsFromBuffer(t)
        return bmp
    }

    /** 作業用のメモリを手放す (メモリ不足の通知を受けたとき・画面を離れたとき)。次の encode で取り直す。 */
    @Synchronized
    fun release() {
        frame?.recycle()
        scaled?.recycle()
        frame = null
        scaled = null
        canvas = null
        tight = null
        row = null
        out = Stream(INITIAL_STREAM)
    }

    companion object {
        private const val INITIAL_STREAM = 192 * 1024

        /**
         * スチルの JPEG を画面表示用に小さく展開する (長辺 maxSide 程度まで間引き、指定の角度だけ回して正立させる)。
         * メモリを抑えるため 1 画素 2 バイトの形式で展開する。展開できなければ null。
         */
        fun decodeForDisplay(jpeg: ByteArray, rotationDegrees: Int, maxSide: Int): Bitmap? {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size, bounds)
            if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
            var sample = 1
            while (max(bounds.outWidth, bounds.outHeight) / (sample * 2) >= maxSide) sample *= 2
            val options = BitmapFactory.Options().apply {
                inSampleSize = sample
                inPreferredConfig = Bitmap.Config.RGB_565
            }
            val bmp = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size, options) ?: return null
            val turn = ((rotationDegrees % 360) + 360) % 360
            if (turn == 0) return bmp
            val matrix = Matrix().apply { postRotate(turn.toFloat()) }
            val rotated = Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, matrix, true)
            if (rotated !== bmp) bmp.recycle()
            return rotated
        }

        /** JPEG 以外で届いたスチル (まれ) を、正立させた JPEG に作り直す。 */
        fun toUprightJpeg(bitmap: Bitmap, rotationDegrees: Int, quality: Int = 92): ByteArray {
            val turn = ((rotationDegrees % 360) + 360) % 360
            var upright = bitmap
            if (turn != 0) {
                val matrix = Matrix().apply { postRotate(turn.toFloat()) }
                upright = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
            }
            val stream = ByteArrayOutputStream(512 * 1024)
            upright.compress(Bitmap.CompressFormat.JPEG, quality, stream)
            if (upright !== bitmap) upright.recycle()
            return stream.toByteArray()
        }
    }
}
