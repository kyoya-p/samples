// 🤖 AI 作成 (Claude Fable 5.2): RGBA 画像から濃淡を取り出す処理と QR コードの読み取り (接続情報の受け取り用)
package dev.bscs.core

import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.ReaderException
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import java.nio.ByteBuffer

object Luma {
    /** 明るさ (0〜255)。 */
    fun of(r: Int, g: Int, b: Int): Int = (r * 77 + g * 150 + b * 29) shr 8

    /**
     * RGBA (1 画素 pixelStride バイト、1 行 rowStride バイト) を、step 画素おきに間引いた濃淡画像にする。
     * 戻り値は (幅, 高さ)。out は幅×高さ以上の長さが必要。buffer の位置は変えない。
     */
    fun fromRgba(buffer: ByteBuffer, width: Int, height: Int, rowStride: Int, pixelStride: Int, out: ByteArray, step: Int = 1): Pair<Int, Int> {
        require(step >= 1 && width > 0 && height > 0) { "寸法が不正" }
        val w = (width + step - 1) / step
        val h = (height + step - 1) / step
        require(out.size >= w * h) { "出力が小さい" }
        var o = 0
        for (y in 0 until height step step) {
            var p = y * rowStride
            for (x in 0 until width step step) {
                val r = buffer.get(p).toInt() and 0xff
                val g = buffer.get(p + 1).toInt() and 0xff
                val b = buffer.get(p + 2).toInt() and 0xff
                out[o++] = of(r, g, b).toByte()
                p += pixelStride * step
            }
        }
        return w to h
    }

    /**
     * 動きの検出に使う 16x16 の縮小画像。各マスの中央付近 4x4 画素の平均 (センサのノイズで誤検出しないため)。
     */
    fun thumb16(buffer: ByteBuffer, width: Int, height: Int, rowStride: Int, pixelStride: Int, out: ByteArray = ByteArray(256)): ByteArray {
        require(out.size >= 256) { "出力が小さい" }
        if (width < 64 || height < 64) {
            java.util.Arrays.fill(out, 0, 256, 0)
            return out
        }
        for (cy in 0 until 16) {
            val y0 = (cy * height + height / 2) / 16 - 2
            for (cx in 0 until 16) {
                val x0 = (cx * width + width / 2) / 16 - 2
                var sum = 0
                for (dy in 0 until 4) {
                    var p = (y0 + dy) * rowStride + x0 * pixelStride
                    for (dx in 0 until 4) {
                        sum += of(buffer.get(p).toInt() and 0xff, buffer.get(p + 1).toInt() and 0xff, buffer.get(p + 2).toInt() and 0xff)
                        p += pixelStride
                    }
                }
                out[cy * 16 + cx] = (sum / 16).toByte()
            }
        }
        return out
    }
}

object QrReader {
    private val hints = mapOf(
        DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE),
        DecodeHintType.TRY_HARDER to true,
        DecodeHintType.CHARACTER_SET to "UTF-8",
    )

    /** 濃淡画像 (1 画素 1 バイト) から QR コードの文字列を読む。見つからなければ null。 */
    fun decode(luma: ByteArray, width: Int, height: Int): String? {
        if (width <= 0 || height <= 0 || luma.size < width * height) return null
        val source = PlanarYUVLuminanceSource(luma, width, height, 0, 0, width, height, false)
        return try {
            QRCodeReader().decode(BinaryBitmap(HybridBinarizer(source)), hints).text
        } catch (e: ReaderException) {
            null
        }
    }
}
