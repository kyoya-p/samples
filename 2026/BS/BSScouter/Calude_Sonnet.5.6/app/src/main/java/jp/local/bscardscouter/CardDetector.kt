// 🤖 AI 生成
package jp.local.bscardscouter

import android.graphics.Bitmap
import org.opencv.android.OpenCVLoader
import org.opencv.android.Utils
import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.MatOfInt
import org.opencv.core.MatOfPoint
import org.opencv.core.MatOfPoint2f
import org.opencv.core.Point
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import kotlin.math.hypot

/** 輪郭からカードの矩形を検出 (リアルタイム用) と、傾きを補正した切り出し */
object CardDetector {
    init {
        check(OpenCVLoader.initLocal()) { "OpenCV init failed" }
    }

    private const val DETECT_SIZE = 960.0
    private const val MIN_AREA = 0.01
    private const val MAX_AREA = 0.5

    // 短辺 / 長辺。カード単体は 63/88 = 0.72、スリーブと遠近の歪みを許容
    private val RATIO = 0.62..0.82

    fun detect(frame: Bitmap): List<CardQuad> {
        val scale = DETECT_SIZE / maxOf(frame.width, frame.height)
        val source = Mat()
        val edges = Mat()
        Utils.bitmapToMat(frame, source)
        Imgproc.resize(source, edges, Size(), scale, scale, Imgproc.INTER_AREA)
        Imgproc.cvtColor(edges, edges, Imgproc.COLOR_RGBA2GRAY)
        Imgproc.GaussianBlur(edges, edges, Size(5.0, 5.0), 0.0)
        Imgproc.Canny(edges, edges, 50.0, 150.0)
        val kernel = Imgproc.getStructuringElement(Imgproc.MORPH_RECT, Size(5.0, 5.0))
        Imgproc.morphologyEx(edges, edges, Imgproc.MORPH_CLOSE, kernel)

        val contours = mutableListOf<MatOfPoint>()
        val hierarchy = Mat()
        Imgproc.findContours(edges, contours, hierarchy, Imgproc.RETR_LIST, Imgproc.CHAIN_APPROX_SIMPLE)
        val total = edges.total().toDouble()
        val width = edges.cols().toFloat()
        val height = edges.rows().toFloat()
        val found = contours.mapNotNull { candidate(it, total) }.sortedByDescending { it.first }
        listOf(source, edges, kernel, hierarchy).forEach { it.release() }
        contours.forEach { it.release() }

        // カード内の枠や絵の矩形は、外側の矩形に含まれるので除外
        val kept = mutableListOf<Array<Point>>()
        for ((_, corners) in found) {
            val center = Point(corners.sumOf { it.x } / 4, corners.sumOf { it.y } / 4)
            if (kept.none { contains(it, center) }) kept += corners
            if (kept.size == CardParser.MAX_CARDS) break
        }
        return kept.map { corners ->
            CardQuad(corners.map { CardPoint((it.x.toFloat() / width).coerceIn(0f, 1f), (it.y.toFloat() / height).coerceIn(0f, 1f)) })
        }
    }

    // カードらしい輪郭なら (面積, 4 頂点)
    private fun candidate(contour: MatOfPoint, total: Double): Pair<Double, Array<Point>>? {
        val index = MatOfInt()
        Imgproc.convexHull(contour, index)
        val points = contour.toArray()
        val hull = MatOfPoint2f(*index.toArray().map { points[it] }.toTypedArray())
        val rect = Imgproc.minAreaRect(hull)
        val area = rect.size.width * rect.size.height
        val hullArea = Imgproc.contourArea(hull)
        index.release()
        hull.release()
        if (area < total * MIN_AREA || area > total * MAX_AREA) return null
        val ratio = minOf(rect.size.width, rect.size.height) / maxOf(rect.size.width, rect.size.height)
        if (ratio !in RATIO || hullArea / area < 0.85) return null
        val corners = arrayOf(Point(), Point(), Point(), Point())
        rect.points(corners)
        return area to corners
    }

    private fun contains(corners: Array<Point>, point: Point): Boolean {
        val polygon = MatOfPoint2f(*corners)
        return (Imgproc.pointPolygonTest(polygon, point, false) >= 0).also { polygon.release() }
    }

    /** 縦向き (上下は不明) に補正して切り出し */
    fun crop(frame: Bitmap, quad: CardQuad): Bitmap {
        var corners = quad.points.map { Point(it.x * frame.width.toDouble(), it.y * frame.height.toDouble()) }
        // 画面上で時計回りに統一 (反転防止)
        val area = corners.indices.sumOf { i ->
            val a = corners[i]
            val b = corners[(i + 1) % 4]
            a.x * b.y - b.x * a.y
        }
        if (area < 0) corners = corners.reversed()
        fun length(i: Int) = hypot(corners[(i + 1) % 4].x - corners[i].x, corners[(i + 1) % 4].y - corners[i].y)
        if (length(0) > length(1)) corners = corners.drop(1) + corners.first() // 最初の辺を短辺に

        val width = maxOf(length(0), 1.0).toInt()
        val height = maxOf(length(1), 1.0).toInt()
        val from = MatOfPoint2f(*corners.toTypedArray())
        val to = MatOfPoint2f(Point(0.0, 0.0), Point(width.toDouble(), 0.0), Point(width.toDouble(), height.toDouble()), Point(0.0, height.toDouble()))
        val transform = Imgproc.getPerspectiveTransform(from, to)
        val source = Mat()
        val target = Mat(height, width, CvType.CV_8UC4)
        Utils.bitmapToMat(frame, source)
        Imgproc.warpPerspective(source, target, transform, target.size(), Imgproc.INTER_CUBIC, Core.BORDER_REPLICATE)
        val result = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        Utils.matToBitmap(target, result)
        listOf(from, to, transform, source, target).forEach { it.release() }
        return result
    }
}
