// 🤖 AI 作成 (Claude Fable 5.2): カメラ App の単体試験 (Robolectric により PC 上で Android のコードを動かす。エミュレータ・実機は使わない)
package dev.bscs.camera

import android.Manifest
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import androidx.test.core.app.ApplicationProvider
import dev.bscs.core.CardResult
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import kotlin.math.abs
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf

@RunWith(RobolectricTestRunner::class)
class AppUnitTest {
    private val context get() = ApplicationProvider.getApplicationContext<android.app.Application>()

    /**
     * 画像のメモリ上の並びが B,G,R,A か (Android の実機は R,G,B,A。PC 上の試験環境は OS によって B,G,R,A になる)。
     * 試験用のフレームは、動かしている環境の並びに合わせて作る。
     */
    private val hostIsBgra: Boolean by lazy {
        val probe = Bitmap.createBitmap(1, 1, Bitmap.Config.ARGB_8888)
        probe.setPixel(0, 0, Color.rgb(255, 0, 0))
        val bytes = ByteBuffer.allocate(4)
        probe.copyPixelsToBuffer(bytes)
        println("試験環境の画素の並び: " + (if (bytes.get(0).toInt() == 0) "B,G,R,A" else "R,G,B,A"))
        bytes.get(0).toInt() == 0
    }

    /** カメラの RGBA フレームの代わり (1 行の長さ rowStride、色は 0xRRGGBB)。 */
    private fun rgba(width: Int, height: Int, rowStride: Int, color: (Int, Int) -> Int): ByteBuffer {
        val buf = ByteBuffer.allocateDirect(rowStride * height)
        val row = ByteArray(rowStride)
        val swap = hostIsBgra
        for (y in 0 until height) {
            for (x in 0 until width) {
                val c = color(x, y)
                row[x * 4] = (if (swap) c else c shr 16).toByte()
                row[x * 4 + 1] = (c shr 8).toByte()
                row[x * 4 + 2] = (if (swap) c shr 16 else c).toByte()
                row[x * 4 + 3] = 0xff.toByte()
            }
            buf.position(y * rowStride)
            buf.put(row)
        }
        buf.rewind()
        return buf
    }

    private fun near(expected: Int, actual: Int, tolerance: Int = 24): Boolean =
        abs(Color.red(expected) - Color.red(actual)) <= tolerance &&
            abs(Color.green(expected) - Color.green(actual)) <= tolerance &&
            abs(Color.blue(expected) - Color.blue(actual)) <= tolerance

    private fun decode(jpeg: FrameEncoder.Jpeg): Bitmap = BitmapFactory.decodeByteArray(jpeg.data, 0, jpeg.length)!!

    // ---- フレームの JPEG 化

    @Test fun encoderScalesToLongSideAndKeepsLayout() {
        val w = 1280
        val h = 720
        val buf = rgba(w, h, w * 4) { x, y -> if (x < w / 2) 0xd02020 else if (y < h / 2) 0x2020d0 else 0x20c020 }
        val jpeg = FrameEncoder().encode(buf, w, h, w * 4, 960, 80)
        assertEquals(960, jpeg.width)
        assertEquals(540, jpeg.height)
        assertEquals(0xff, jpeg.data[0].toInt() and 0xff)
        assertEquals(0xd8, jpeg.data[1].toInt() and 0xff)
        val out = decode(jpeg)
        assertEquals(960, out.width)
        assertEquals(540, out.height)
        assertTrue("左は赤", near(0xd02020, out.getPixel(200, 270)))
        assertTrue("右上は青", near(0x2020d0, out.getPixel(760, 100)))
        assertTrue("右下は緑", near(0x20c020, out.getPixel(760, 440)))
        assertEquals("元のバッファの位置を動かさない", 0, buf.position())
    }

    @Test fun encoderHandlesRowPaddingAndReusesBuffers() {
        val w = 640
        val h = 360
        val stride = w * 4 + 64
        val encoder = FrameEncoder()
        val first = encoder.encode(rgba(w, h, stride) { _, y -> if (y < h / 2) 0xf0f0f0 else 0x101010 }, w, h, stride, 960, 85)
        assertEquals(w, first.width)        // 拡大はしない
        assertEquals(h, first.height)
        val a = decode(first)
        assertTrue("上は白", near(0xf0f0f0, a.getPixel(320, 60)))
        assertTrue("下は黒", near(0x101010, a.getPixel(320, 300)))
        assertTrue("右端まで正しい (行の余白を画素として読んでいない)", near(0xf0f0f0, a.getPixel(w - 2, 60)))
        val second = encoder.encode(rgba(w, h, stride) { x, _ -> if (x < w / 2) 0x101010 else 0xf0f0f0 }, w, h, stride, 320, 85)
        assertEquals(320, second.width)
        assertEquals(180, second.height)
        val b = decode(second)
        assertTrue(near(0x101010, b.getPixel(40, 90)))
        assertTrue(near(0xf0f0f0, b.getPixel(280, 90)))
        encoder.release()
        val third = encoder.encode(rgba(w, h, stride) { _, _ -> 0x808080 }, w, h, stride, 320, 85)   // 手放した後も使える
        assertTrue(near(0x808080, decode(third).getPixel(100, 100)))
    }

    @Test fun stillIsDownsampledAndTurnedUpright() {
        val src = Bitmap.createBitmap(400, 200, Bitmap.Config.ARGB_8888)
        Canvas(src).apply {
            drawColor(Color.rgb(20, 20, 200))
            drawRect(0f, 0f, 200f, 200f, android.graphics.Paint().apply { color = Color.rgb(200, 20, 20) })   // 左半分が赤
        }
        val stream = ByteArrayOutputStream()
        src.compress(Bitmap.CompressFormat.JPEG, 92, stream)
        val jpeg = stream.toByteArray()
        val plain = FrameEncoder.decodeForDisplay(jpeg, 0, 4000)!!
        assertEquals(400, plain.width)
        assertEquals(200, plain.height)
        val shown = FrameEncoder.decodeForDisplay(jpeg, 90, 200)!!          // 半分に間引き、時計回りに 90 度
        assertEquals(100, shown.width)
        assertEquals(200, shown.height)
        assertTrue("元の左 (赤) が上に来る", near(0xc81414, shown.getPixel(50, 40), 40))
        assertTrue("元の右 (青) が下に来る", near(0x1414c8, shown.getPixel(50, 160), 40))
        assertNull(FrameEncoder.decodeForDisplay(byteArrayOf(1, 2, 3), 0, 200))
        val upright = FrameEncoder.toUprightJpeg(src, 90)
        val back = BitmapFactory.decodeByteArray(upright, 0, upright.size)!!
        assertEquals(200, back.width)
        assertEquals(400, back.height)
    }

    // ---- 重ね描き

    private fun card(state: String, quad: FloatArray, cardNo: String = "BS72-063", name: String = "弓魔神") =
        CardResult(1, quad, cardNo, name, state, 0.9, null, emptyList())

    private fun render(view: OverlayView, w: Int, h: Int): Bitmap {
        view.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY))
        view.layout(0, 0, w, h)
        val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        view.draw(Canvas(bmp))
        return bmp
    }

    @Test fun overlayDrawsQuadWhereTheCardIs() {
        val view = OverlayView(context)
        // 画像 720x1280 を 1080x2100 の画面へ: 1.5 倍で上下に 90 px の余白
        view.setCards(listOf(card("confirmed", floatArrayOf(0.25f, 0.25f, 0.75f, 0.25f, 0.75f, 0.75f, 0.25f, 0.75f))), 720, 1280)
        val bmp = render(view, 1080, 2100)
        assertEquals(1, view.cardCount)
        assertEquals("下辺の中央に枠線", OverlayView.COLOR_CONFIRMED, bmp.getPixel(540, 90 + 1440))
        assertEquals("右辺の中央に枠線", OverlayView.COLOR_CONFIRMED, bmp.getPixel(810, 90 + 960))
        assertEquals("枠の中は透明", 0, bmp.getPixel(540, 90 + 1100))
        assertEquals("枠の外は透明", 0, bmp.getPixel(100, 1900))
        // 左上に cardNo とカード名の札 (背景は状態の色、文字は白)
        var plate = 0
        var white = 0
        for (y in 90 + 480 until 90 + 480 + 40) for (x in 270 until 270 + 120) {
            val c = bmp.getPixel(x, y)
            if (near(OverlayView.COLOR_CONFIRMED, c, 40) && Color.alpha(c) > 150) plate++
            if (Color.red(c) > 200 && Color.green(c) > 200 && Color.blue(c) > 200) white++
        }
        assertTrue("札の背景がない ($plate)", plate > 500)
        assertTrue("札の文字がない ($white)", white > 20)
        view.clear()
        assertEquals(0, render(view, 1080, 2100).getPixel(540, 90 + 1440))
    }

    @Test fun overlayColorsFollowState() {
        val view = OverlayView(context)
        view.setCards(listOf(
            card("pending", floatArrayOf(0.1f, 0.1f, 0.4f, 0.1f, 0.4f, 0.4f, 0.1f, 0.4f)),
            card("unknown", floatArrayOf(0.6f, 0.6f, 0.9f, 0.6f, 0.9f, 0.9f, 0.6f, 0.9f), cardNo = "UNK", name = ""),
        ), 1000, 1000)
        val bmp = render(view, 1000, 1000)
        assertEquals(OverlayView.COLOR_PENDING, bmp.getPixel(250, 400))
        assertEquals(OverlayView.COLOR_UNKNOWN, bmp.getPixel(750, 900))
        assertEquals("UNK" to "", card("unknown", FloatArray(8), "UNK", "").label())
        assertEquals("BS72-063" to "弓魔神", card("confirmed", FloatArray(8)).label())
    }

    // ---- 接続情報

    private val goodUrl = "https://192.168.11.10:8505/cam#token=" + "Ab1_".repeat(8) + "&fp=" + "p".repeat(43)

    @Test fun connectionStoreKeepsOnlyAcceptableTargets() {
        val store = ConnectionStore(context)
        store.clear()
        assertNull(store.load())
        store.save(goodUrl)
        val info = ConnectionStore(context).load()
        assertNotNull(info)
        assertEquals("192.168.11.10", info!!.host)
        assertEquals(8505, info.port)
        assertNull("LAN 外は受け入れない", ConnectionStore.accept(goodUrl.replace("192.168.11.10", "203.0.113.7")))
        assertNull("ピンなしは受け入れない", ConnectionStore.accept(goodUrl.substringBefore("&fp=")))
        assertNull("http は受け入れない", ConnectionStore.accept(goodUrl.replace("https://", "http://")))
        store.save("garbage")
        assertNull(store.load())
        store.clear()
        assertNull(store.load())
    }

    // ---- 画面

    @Test fun activityAsksForCameraPermissionBeforeAnythingElse() {
        ConnectionStore(context).clear()
        val controller = Robolectric.buildActivity(MainActivity::class.java).setup()
        val activity = controller.get()
        try {
            assertEquals(View.VISIBLE, activity.findViewById<View>(R.id.panel).visibility)
            assertEquals(activity.getString(R.string.perm_title), activity.findViewById<TextView>(R.id.panelTitle).text.toString())
            assertEquals(View.VISIBLE, activity.findViewById<View>(R.id.btnGrant).visibility)
            assertEquals(View.GONE, activity.findViewById<View>(R.id.inputUrl).visibility)
            assertFalse("未接続ではスチルを押せない", activity.findViewById<Button>(R.id.btnStill).isEnabled)
            // 接続設定を開こうとしても、先に権限の説明を出す
            activity.findViewById<Button>(R.id.btnSetup).performClick()
            assertEquals(activity.getString(R.string.perm_title), activity.findViewById<TextView>(R.id.panelTitle).text.toString())
        } finally {
            controller.pause().stop().destroy()
        }
    }

    @Test fun activityAcceptsOnlyLanUrlWithPin() {
        ConnectionStore(context).clear()
        shadowOf(context).grantPermissions(Manifest.permission.CAMERA)
        val controller = Robolectric.buildActivity(MainActivity::class.java).setup()
        val activity = controller.get()
        try {
            val input = activity.findViewById<EditText>(R.id.inputUrl)
            val connect = activity.findViewById<Button>(R.id.btnConnect)
            val error = activity.findViewById<TextView>(R.id.panelError)
            val panel = activity.findViewById<View>(R.id.panel)
            assertEquals(activity.getString(R.string.setup_title), activity.findViewById<TextView>(R.id.panelTitle).text.toString())
            assertEquals(View.VISIBLE, input.visibility)

            input.setText("hello")
            connect.performClick()
            assertEquals(activity.getString(R.string.setup_bad_url), error.text.toString())
            assertEquals(View.VISIBLE, error.visibility)

            input.setText(goodUrl.replace("192.168.11.10", "203.0.113.7"))
            connect.performClick()
            assertEquals(activity.getString(R.string.setup_not_lan, "203.0.113.7"), error.text.toString())

            input.setText(goodUrl.substringBefore("&fp="))
            connect.performClick()
            assertEquals(activity.getString(R.string.setup_no_pin), error.text.toString())
            assertNull("拒否した接続先は保存しない", ConnectionStore(context).load())
            assertEquals(View.VISIBLE, panel.visibility)

            // LAN 内 (ここでは誰も待ち受けていない自分自身のポート) + ピンつき → 受け入れて保存し、パネルを閉じる
            input.setText("https://127.0.0.1:9/cam#token=" + "Ab1_".repeat(8) + "&fp=" + "p".repeat(43))
            connect.performClick()
            assertEquals(View.GONE, panel.visibility)
            assertEquals("127.0.0.1", ConnectionStore(context).load()!!.host)
            assertTrue(activity.findViewById<Button>(R.id.btnStill).isEnabled)
            assertTrue(activity.findViewById<TextView>(R.id.hudConn).text.toString().contains("127.0.0.1:9"))

            // 接続情報を消去すると、未設定へ戻る
            activity.findViewById<Button>(R.id.btnSetup).performClick()
            activity.findViewById<Button>(R.id.btnForget).performClick()
            assertNull(ConnectionStore(context).load())
            assertFalse(activity.findViewById<Button>(R.id.btnStill).isEnabled)
        } finally {
            controller.pause().stop().destroy()
            ConnectionStore(context).clear()
        }
    }
}
