// 🤖[AI 生成 (Claude)]
package jp.bsscouter.camera

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Rect
import android.graphics.RectF
import android.os.Looper
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import androidx.camera.core.ImageInfo
import androidx.camera.core.ImageProxy
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.ByteArrayOutputStream
import java.io.File
import java.lang.reflect.Proxy
import java.nio.ByteBuffer
import java.time.Duration
import kotlin.concurrent.thread

/**
 * 端末なしで画面と送信処理を確かめる。CameraX のカメラ機器そのものは対象外で、
 * 映像と写真は sample_still.jpg から作った ImageProxy を渡す。
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [36], qualifiers = "w411dp-h891dp-420dpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class MainActivityTest {
    private val truth = listOf("26RBS01-116", "BS72-063", "26RBS01-039", "BS72-CX03", "26RSD03-002", "BS72-084")

    private fun setting(name: String) = System.getProperty(name).orEmpty()

    private inline fun <reified T : Any> views(root: View): List<T> {
        val found = mutableListOf<T>()
        val queue = ArrayDeque(listOf(root))
        while (queue.isNotEmpty()) {
            val view = queue.removeFirst()
            if (view is T) found.add(view)
            if (view is ViewGroup) (0 until view.childCount).forEach { queue.add(view.getChildAt(it)) }
        }
        return found
    }

    private inline fun <reified T : Any> fake(crossinline answer: (String) -> Any?): T =
        Proxy.newProxyInstance(T::class.java.classLoader, arrayOf(T::class.java)) { _, method, _ ->
            answer(method.name)
        } as T

    /** 90 度回すと正立する横長の映像 (背面カメラのセンサーの向き) */
    private fun liveFrame(upright: Bitmap): ImageProxy {
        val sensor = Bitmap.createBitmap(
            upright, 0, 0, upright.width, upright.height, Matrix().apply { postRotate(-90f) }, true,
        )
        val info = fake<ImageInfo> { if (it == "getRotationDegrees") 90 else null }
        return fake<ImageProxy> {
            when (it) {
                "toBitmap" -> sensor
                "getImageInfo" -> info
                else -> null
            }
        }
    }

    private fun photo(jpeg: ByteArray): ImageProxy {
        val plane = fake<ImageProxy.PlaneProxy> { if (it == "getBuffer") ByteBuffer.wrap(jpeg) else null }
        return fake<ImageProxy> { if (it == "getPlanes") arrayOf(plane) else null }
    }

    private fun launch(): MainActivity = Robolectric.buildActivity(MainActivity::class.java).setup().get()

    private fun content(activity: MainActivity): ViewGroup {
        val root = activity.findViewById<ViewGroup>(android.R.id.content)
        val metrics = activity.resources.displayMetrics
        root.measure(
            View.MeasureSpec.makeMeasureSpec(metrics.widthPixels, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(metrics.heightPixels, View.MeasureSpec.EXACTLY),
        )
        root.layout(0, 0, metrics.widthPixels, metrics.heightPixels)
        return root
    }

    private fun idle(millis: Long = 0) = shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(millis))

    private fun status(activity: MainActivity) =
        views<TextView>(content(activity)).first { it !is EditText && it !is Button }.text.toString()

    private fun save(bitmap: Bitmap, name: String) {
        val dir = setting("BSSCOUTER_TEST_OUT")
        if (dir.isEmpty()) return
        File(dir, name).outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    /** 画面全体。frame を渡すと、プレビューの位置に FIT_CENTER で映像を合成する */
    private fun screenshot(activity: MainActivity, frame: Bitmap?): Bitmap {
        val root = content(activity)
        val shot = Bitmap.createBitmap(root.width, root.height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(shot)
        canvas.drawColor(Color.BLACK)
        root.draw(canvas)
        if (frame != null) {
            val overlay = views<OverlayView>(root).single()
            val area = Rect()
            overlay.getDrawingRect(area)
            root.offsetDescendantRectToMyCoords(overlay, area)
            val scale = minOf(area.width().toFloat() / frame.width, area.height().toFloat() / frame.height)
            val w = frame.width * scale
            val h = frame.height * scale
            val left = area.left + (area.width() - w) / 2
            val top = area.top + (area.height() - h) / 2
            canvas.drawBitmap(frame, null, RectF(left, top, left + w, top + h), null)
            canvas.save()
            canvas.translate(area.left.toFloat(), area.top.toFloat())
            overlay.draw(canvas)
            canvas.restore()
        }
        return shot
    }

    @Test
    fun screenShowsSettingsAndRejectsBadInput() {
        val activity = launch()
        val root = content(activity)
        assertEquals(listOf("url", "token", "pin", "camera"), views<EditText>(root).map { it.tag })
        assertEquals("停止中", status(activity))
        save(screenshot(activity, null), "android_screen_start.png")

        val button = views<Button>(root).single()
        button.performClick() // URL が空
        assertEquals("URL は http:// か https://", status(activity))
        assertTrue(activity.client == null)
    }

    @Test
    fun startAsksCameraPermissionAndStopRestoresSettings() {
        val activity = launch()
        val root = content(activity)
        views<EditText>(root).first { it.tag == "url" }.setText("http://127.0.0.1:9")
        val button = views<Button>(root).single()
        button.performClick()
        val request = shadowOf(activity).lastRequestedPermission
        assertEquals(listOf(Manifest.permission.CAMERA), request.requestedPermissions.toList())
        assertTrue(views<EditText>(root).all { it.visibility == View.GONE })

        activity.onRequestPermissionsResult(
            request.requestCode, request.requestedPermissions, intArrayOf(PackageManager.PERMISSION_DENIED),
        )
        idle()
        assertEquals("カメラの権限が必要です", status(activity))

        button.performClick() // 停止
        assertEquals("停止中", status(activity))
        assertTrue(views<EditText>(root).all { it.visibility == View.VISIBLE })
    }

    @Test
    fun framesAndPhotoAreRecognizedAndDrawnOverThePreview() {
        val url = setting("BSSCOUTER_TEST_URL")
        assumeTrue("BSSCOUTER_TEST_URL 未設定", url.isNotEmpty())
        val still = File(setting("BSSCOUTER_TEST_STILL")).readBytes()
        val full = BitmapFactory.decodeByteArray(still, 0, still.size)
        val frame = Bitmap.createScaledBitmap(full, 720, 960, true)
        val values = mapOf(
            "url" to url, "token" to setting("BSSCOUTER_TEST_TOKEN"),
            "pin" to setting("BSSCOUTER_TEST_CERT_SHA256"), "camera" to "android-screen",
        )
        val activity = launch()
        val root = content(activity)
        views<EditText>(root).forEach { it.setText(values.getValue(it.tag as String)) }
        views<Button>(root).single().performClick()
        val client = checkNotNull(activity.client)
        val overlay = views<OverlayView>(root).single()

        fun send() {
            idle(1000) // 送信間隔の分だけ端末の時計を進める
            thread { activity.analyze(liveFrame(frame)) }.join()
            idle()
        }

        send()
        assertEquals(status(activity), 6, overlay.cards.size)
        thread { activity.sendStill(photo(still), client) }.join()
        val deadline = System.currentTimeMillis() + 180_000
        do {
            Thread.sleep(500)
            send()
        } while (System.currentTimeMillis() < deadline &&
            overlay.cards.any { it.cardNo == null || it.status == "pending" })
        repeat(6) { send() } // 端末状態の通知 (5 秒ごと) まで進める

        println("overlay: " + overlay.cards.joinToString { "${it.label} [${it.status}]" })
        println("status: " + status(activity))
        assertEquals(6, overlay.cards.size)
        val sure = overlay.cards.filter { it.status == "recognized" || it.status == "confirmed" }
        assertTrue(sure.size >= 4)
        sure.forEach { assertEquals(truth[it.index - 1], it.cardNo) } // 回転を誤ると順番がずれる
        assertTrue(status(activity).startsWith("送信中: 6 枚"))
        save(screenshot(activity, frame), "android_screen_live.png")
    }
}
