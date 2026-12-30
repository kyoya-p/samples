// 🤖 AI 作成 (Claude Fable 5.2): カメラ App の送信経路と認識サーバの結合試験
// カメラの代わりに動画のフレームを RGBA で渡し、App と同じ処理 (動き検出・送信制御・JPEG 化・TLS 送信・結果の重ね描き) を
// PC 上 (Robolectric) で動かす。エミュレータ・実機は使わない。環境変数が未指定なら飛ばす。
//   BSCS_TEST_HTTP    例: http://127.0.0.1:8105
//   BSCS_TEST_FRAMES  JPEG フレームのあるディレクトリと expected.txt (正解の cardNo)
package dev.bscs.camera

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.os.Handler
import android.os.Looper
import android.view.View
import androidx.test.core.app.ApplicationProvider
import dev.bscs.core.CameraConfig
import dev.bscs.core.CardResult
import dev.bscs.core.MiniJson
import java.io.File
import java.net.HttpURLConnection
import java.net.URI
import java.nio.ByteBuffer
import java.util.concurrent.locks.LockSupport
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf

@RunWith(RobolectricTestRunner::class)
class SessionServerTest {
    private class Ui : Session.Ui {
        var conn: Session.Conn? = null
        var detail = ""
        var mode = ""
        var config: CameraConfig? = null
        var live: List<CardResult> = emptyList()
        var liveCount = 0
        var still: List<CardResult> = emptyList()
        var stillCount = 0
        var stillRequests = 0
        val seen = HashSet<String>()
        override fun onConnection(state: Session.Conn, detail: String) { conn = state; this.detail = detail }
        override fun onModeChanged(mode: String, spec: String) { this.mode = mode }
        override fun onConfigChanged(config: CameraConfig) { this.config = config }
        override fun onCards(cards: List<CardResult>, still: Boolean) {
            if (still) { this.still = cards; stillCount++ } else { live = cards; liveCount++ }
            cards.filter { it.confirmed }.forEach { seen.add(it.cardNo) }
        }
        override fun onStillRequested() { stillRequests++ }
        override fun onNotice(message: String) {}
    }

    private fun idle() = shadowOf(Looper.getMainLooper()).idle()

    private fun waitUntil(timeoutMs: Long, done: () -> Boolean): Boolean {
        val end = System.currentTimeMillis() + timeoutMs
        while (System.currentTimeMillis() < end) {
            idle()
            if (done()) return true
            Thread.sleep(20)
        }
        idle()
        return done()
    }

    @Test fun streamsCameraFramesAndDrawsResults() {
        val http = System.getenv("BSCS_TEST_HTTP")
        val dir = System.getenv("BSCS_TEST_FRAMES")
        assumeTrue("BSCS_TEST_HTTP / BSCS_TEST_FRAMES が未指定のため結合試験を飛ばします", !http.isNullOrEmpty() && !dir.isNullOrEmpty())
        val conn = URI("$http/api/connect").toURL().openConnection() as HttpURLConnection
        val connect = MiniJson.parseObject(conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() })
        val port = (connect["httpsPort"] as Double).toInt()
        val info = ConnectionStore.accept("https://127.0.0.1:$port/cam#token=${connect["token"]}&fp=${connect["spkiPin"]}")
        assertNotNull("サーバの接続情報を受け入れられない", info)

        val files = File(dir!!).listFiles { f -> f.name.endsWith(".jpg") }!!.sortedBy { it.name }
        val expected = File(dir, "expected.txt").readLines().map { it.trim() }.filter { it.isNotEmpty() }.toSet()
        assertTrue(files.size >= 60)
        // カメラのフレームの代わり: 行の終わりに余白のある RGBA (実機で起こりうる形) にして渡す
        val first = BitmapFactory.decodeFile(files[0].path)!!
        val w = first.width
        val h = first.height
        val stride = w * 4 + 32
        val frames = files.take(90).map { f ->
            val bmp = BitmapFactory.decodeFile(f.path)!!
            val tight = ByteBuffer.allocate(w * h * 4)
            bmp.copyPixelsToBuffer(tight)
            val padded = ByteBuffer.allocateDirect(stride * h)
            for (y in 0 until h) {
                padded.position(y * stride)
                padded.put(tight.array(), y * w * 4, w * 4)
            }
            padded.rewind()
            bmp.recycle()
            padded
        }

        val ui = Ui()
        val handler = Handler(Looper.getMainLooper())
        val session = Session(info!!, "robolectric-test", ui) { r -> handler.post(r) }
        try {
            session.start()
            assertTrue("接続できない: ${ui.detail}", waitUntil(10_000) { ui.conn == Session.Conn.CONNECTED && ui.mode == "live" })

            // ライブ: 30 fps のカメラを模して 6 秒間フレームを渡す。
            // PC がほかの処理で混んでいると落ちるので、静かになるのを待ってから測り、目標の 9 割に届かなければ 2 回まで測り直す
            // (測った値はすべて表示する。決まりは LoadGate.kt)
            val gate = LoadGate(http!!)
            var offered = 0
            var sent = 0
            var fps = 0.0
            var fast = false
            val tries = ArrayList<String>()
            for (attempt in 1..3) {
                gate.waitQuiet(pump = ::idle)
                offered = 0
                var count = 0
                val before = ui.liveCount
                val startMs = System.currentTimeMillis()
                val start = System.nanoTime()
                while (true) {
                    val wait = start + offered * 33_333_333L - System.nanoTime()
                    if (wait > 0) LockSupport.parkNanos(wait)
                    if (System.nanoTime() - start > 6_000_000_000L) break
                    if (session.offerFrame(frames[offered % frames.size], w, h, stride, 4)) count++
                    offered++
                    idle()
                }
                sent = count
                fps = session.sendFps()
                // 速度: 6 秒で 54 枚以上 (9 fps 以上) 送れ、その 8 割以上の結果が 2 秒以内に画面側へ届く
                val answered = waitUntil(2000) { ui.liveCount - before >= count * 0.8 }
                fast = sent >= 54 && answered
                tries.add("送信 $sent 枚 / 結果 ${ui.liveCount - before} 件")
                LoadGate.report("streamsCameraFramesAndDrawsResults", attempt, startMs, System.currentTimeMillis(), fast)
                println("app live: offered=$offered sent=$sent (${"%.1f".format(sent / 6.0)} fps, 直近 ${"%.1f".format(fps)} fps) results=${ui.liveCount - before} rttAvg=${"%.0f".format(session.roundTripMs)}ms confirmed=${ui.seen} 測定 $attempt 回目")
                if (fast) break
            }
            assertTrue("結果が届かない: 送信 $sent 枚", ui.liveCount > 0)
            assertTrue("送りすぎ (目標 10 fps): $sent 枚 / 6 秒", sent <= 72)
            assertTrue("正解以外のカード番号が確定された: ${ui.seen - expected}", expected.containsAll(ui.seen))
            assertTrue("確定できたカードが少ない: ${ui.seen}", ui.seen.size >= 5)

            // 結果を重ね描きして、カードの位置に枠が出ること
            val view = OverlayView(ApplicationProvider.getApplicationContext())
            view.measure(View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(1920, View.MeasureSpec.EXACTLY))
            view.layout(0, 0, 1080, 1920)
            val cards = ui.live.filter { it.confirmed && it.quad != null }
            assertTrue("最後のフレームで確定したカードがない", cards.isNotEmpty())
            view.setCards(ui.live, w, h)
            val shot = Bitmap.createBitmap(1080, 1920, Bitmap.Config.ARGB_8888)
            view.draw(Canvas(shot))
            for (c in cards) {
                val q = c.quad!!
                val x = ((q[0] + q[2]) / 2 * 1080).toInt().coerceIn(0, 1079)      // 上辺の中央 (540x960 → 1080x1920 はちょうど 2 倍)
                val y = ((q[1] + q[3]) / 2 * 1920).toInt().coerceIn(0, 1919)
                var hit = false
                for (dy in -3..3) for (dx in -3..3) {
                    val px = shot.getPixel((x + dx).coerceIn(0, 1079), (y + dy).coerceIn(0, 1919))
                    if (px == OverlayView.COLOR_CONFIRMED) hit = true
                }
                assertTrue("${c.cardNo} の枠線が上辺の位置にない", hit)
            }

            // 動きのない画面では省電力の間引きに入る (同じフレームを 4 秒間渡す)
            var idleSent = 0
            val idleStart = System.nanoTime()
            var n = 0
            while (System.nanoTime() - idleStart < 4_000_000_000L) {
                val wait = idleStart + n * 33_333_333L - System.nanoTime()
                if (wait > 0) LockSupport.parkNanos(wait)
                if (session.offerFrame(frames[0], w, h, stride, 4) && System.nanoTime() - idleStart > 2_500_000_000L) idleSent++
                n++
                idle()
            }
            println("app idle: 2.5〜4.0 秒の送信 $idleSent 枚 (間引き ${session.rate.idle})")
            assertTrue("動きがないのに間引きに入らない", session.rate.idle)
            assertTrue("間引き中の送信が多い: $idleSent 枚 / 1.5 秒", idleSent <= 5)

            // スチル: 端末が画像を止めて表示している状態で送ると、スチルの結果が届く。その間ライブは送らない
            session.frozen = true
            assertTrue(session.sendStill(files[0].readBytes()))
            assertTrue("スチルの結果が届かない", waitUntil(20_000) { ui.stillCount > 0 && ui.mode == "still" })
            assertTrue("スチルで確定できたカードが少ない", ui.still.count { it.confirmed && it.cardNo in expected } >= 5)
            assertFalse("スチル中にライブを送った", session.offerFrame(frames[1], w, h, stride, 4))

            // ライブへ戻る
            assertTrue(session.backToLive())
            assertTrue("ライブへ戻らない", waitUntil(5000) { ui.mode == "live" })
            assertTrue(session.reportStatus(mapOf("sendFps" to fps, "frozen" to false)))
            assertEquals(Session.Conn.CONNECTED, ui.conn)
            // 速度の合否は、ほかの確認を終えてから最後に決める
            assertTrue("${LoadGate.SPEED_MARK} ライブの送信が目標 (6 秒で 54 枚以上・結果 8 割以上) に届かない: $tries", fast)
        } finally {
            session.release()
        }
    }
}
