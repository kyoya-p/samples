// 🤖 AI 作成 (Claude Fable 5.2): 認識サーバとの結合試験 (Android アプリと同じ通信コードを PC の JVM で動かす)
//
// 環境変数で接続先を渡したときだけ動く (未指定なら飛ばす)。エミュレータは使わない。
//   BSCS_TEST_HTTP    例: http://127.0.0.1:8105   (接続情報の取得に使う。PC 本体からのみ)
//   BSCS_TEST_FRAMES  JPEG フレームのあるディレクトリ (名前順に送る) と expected.txt (正解の cardNo を 1 行ずつ)
package dev.bscs.core

import java.io.File
import java.net.HttpURLConnection
import java.net.URI
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test

class ServerIntegrationTest {
    private val http: String? = System.getenv("BSCS_TEST_HTTP")
    private val framesDir: String? = System.getenv("BSCS_TEST_FRAMES")
    private lateinit var token: String
    private lateinit var pin: String
    private var httpsPort = 0

    @Before fun readConnectInfo() {
        assumeTrue("BSCS_TEST_HTTP が未指定のため結合試験を飛ばします", !http.isNullOrEmpty())
        val conn = URI("$http/api/connect").toURL().openConnection() as HttpURLConnection
        conn.connectTimeout = 5000
        conn.readTimeout = 5000
        val body = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
        val info = MiniJson.parseObject(body)
        token = info["token"] as String
        pin = info["spkiPin"] as String
        httpsPort = (info["httpsPort"] as Double).toInt()
    }

    private fun qrText(tokenValue: String = token, pinValue: String = pin) =
        "https://127.0.0.1:$httpsPort/cam#token=$tokenValue&fp=$pinValue"

    private class Recorder : ScouterClient.Listener {
        val opened = CountDownLatch(1)
        val closed = CountDownLatch(1)
        val messages = CopyOnWriteArrayList<ServerMessage>()
        @Volatile var closeReason = ""
        @Volatile var willRetry = true
        override fun onOpen() { opened.countDown() }
        override fun onMessage(message: ServerMessage) { messages.add(message) }
        override fun onClosed(reason: String, willRetry: Boolean) {
            closeReason = reason
            this.willRetry = willRetry
            closed.countDown()
        }

        fun <T : ServerMessage> waitFor(type: Class<T>, timeoutMs: Long, accept: (T) -> Boolean = { true }): T? {
            val end = System.currentTimeMillis() + timeoutMs
            while (System.currentTimeMillis() < end) {
                for (m in messages) if (type.isInstance(m) && accept(type.cast(m)!!)) return type.cast(m)
                Thread.sleep(20)
            }
            return null
        }
    }

    @Test fun streamsFramesAndReceivesResultsOverPinnedTls() {
        assumeTrue("BSCS_TEST_FRAMES が未指定", !framesDir.isNullOrEmpty())
        val dir = File(framesDir!!)
        val frames = dir.listFiles { f -> f.name.endsWith(".jpg") }!!.sortedBy { it.name }.map { it.readBytes() }
        val expected = File(dir, "expected.txt").readLines().map { it.trim() }.filter { it.isNotEmpty() }.toSet()
        assertTrue("フレームがありません", frames.size >= 10)
        val info = ConnectInfo.parse(qrText())!!
        val rec = Recorder()
        val client = ScouterClient(info, rec, device = "jvm-test", app = "android")
        try {
            client.connect()
            assertTrue("TLS (ピン留め) で接続できない: ${rec.closeReason}", rec.opened.await(10, TimeUnit.SECONDS))
            val welcome = rec.waitFor(ServerMessage.State::class.java, 5000) { it.welcome }
            assertNotNull("welcome が届かない", welcome)
            assertEquals("live", welcome!!.mode)
            val rate = RateController(welcome.config)
            // ライブ: 動画のフレームを順に送る (アプリと同じ送信制御。カメラの 30 fps を模して約 33 ms ごとに判定する)。
            // PC がほかの処理で混んでいると落ちるので、静かになるのを待ってから測り、目標の 9 割に届かなければ 2 回まで測り直す
            // (測った値はすべて表示する。決まりは LoadGate.kt)
            val gate = LoadGate(http!!)
            var sent = 0
            var results: List<ServerMessage.Result> = emptyList()
            val tries = ArrayList<String>()
            var fast = false
            var i = 0
            for (attempt in 1..3) {
                gate.waitQuiet()
                rec.messages.removeIf { it is ServerMessage.Result }
                sent = 0
                val startMs = System.currentTimeMillis()
                val start = System.nanoTime()
                var tick = 0L
                while (true) {
                    val due = start + tick * 33_333_333L
                    val wait = due - System.nanoTime()
                    if (wait > 0) java.util.concurrent.locks.LockSupport.parkNanos(wait)
                    if (System.nanoTime() - start > 6_000_000_000L) break
                    tick++
                    val now = System.currentTimeMillis()
                    if (rate.shouldSend(now, client.inFlight(now))) {
                        if (client.sendFrame(Protocol.FRAME_LIVE, frames[i % frames.size]) > 0) { rate.markSent(now); sent++ }
                    }
                    i++
                }
                Thread.sleep(500)
                results = rec.messages.filterIsInstance<ServerMessage.Result>().filter { it.mode == "live" }
                // 速度: 6 秒で 54 枚以上 (9 fps 以上) 送れ、その 8 割以上に結果が返り、往復時間の平均が 400 ms 以内
                fast = sent >= 54 && results.size >= sent * 0.8 && client.roundTripAvgMs in 0.0..400.0
                tries.add("送信 $sent 枚 / 結果 ${results.size} 件 / 往復平均 ${"%.0f".format(client.roundTripAvgMs)} ms")
                LoadGate.report("streamsFramesAndReceivesResultsOverPinnedTls", attempt, startMs, System.currentTimeMillis(), fast)
                println("live: sent=$sent results=${results.size} fps=${"%.1f".format(sent / 6.0)} rttLast=${client.roundTripMs}ms rttAvg=${"%.0f".format(client.roundTripAvgMs)}ms 測定 $attempt 回目")
                if (fast) break
            }
            assertTrue("結果が届かない: 送信 $sent 枚", results.isNotEmpty())
            assertTrue("往復時間が取れていない", client.roundTripMs >= 0)
            val confirmed = results.flatMap { r -> r.cards.filter { it.confirmed }.map { it.cardNo } }.toSet()
            println("confirmed card numbers: $confirmed")
            assertTrue("正解以外のカード番号が確定された: ${confirmed - expected}", expected.containsAll(confirmed))
            assertTrue("確定できたカードが少ない: $confirmed", confirmed.size >= 5)
            val best = results.maxByOrNull { r -> r.cards.count { it.confirmed } }!!
            assertTrue("四角形の座標がない", best.cards.all { it.quad != null && it.quad!!.all { v -> v in -0.2f..1.2f } })
            // スチル: 静止画を送ると、スチルの結果が届きモードが still になる
            rec.messages.clear()
            assertTrue(client.sendFrame(Protocol.FRAME_STILL, frames[0]) > 0)
            val still = rec.waitFor(ServerMessage.Result::class.java, 20000) { it.mode == "still" }
            assertNotNull("スチルの結果が届かない", still)
            assertNotNull(still!!.stillId)
            assertTrue("スチルで確定できたカードが少ない", still.cards.count { it.confirmed && it.cardNo in expected } >= 5)
            assertNotNull("still への切り替え通知が届かない", rec.waitFor(ServerMessage.State::class.java, 5000) { it.mode == "still" })
            // ライブへ復帰
            rec.messages.clear()
            assertTrue(client.requestLive())
            assertNotNull("live への切り替え通知が届かない", rec.waitFor(ServerMessage.State::class.java, 5000) { it.mode == "live" })
            // 速度の合否は、ほかの確認を終えてから最後に決める
            assertTrue("${LoadGate.SPEED_MARK} ライブの送信が目標 (6 秒で 54 枚以上・結果 8 割以上・往復平均 400 ms 以内) に届かない: $tries", fast)
        } finally {
            client.shutdown()
        }
    }

    @Test fun rejectsServerWhenPinDiffers() {
        val wrongPin = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        val rec = Recorder()
        val client = ScouterClient(ConnectInfo.parse(qrText(pinValue = wrongPin))!!, rec, device = "jvm-test")
        try {
            client.connect()
            assertTrue("失敗の通知が来ない", rec.closed.await(10, TimeUnit.SECONDS))
            assertEquals("ピンが違うのに接続できた", 1L, rec.opened.count)
            assertFalse(client.connected)
            println("wrong pin -> ${rec.closeReason}")
        } finally {
            client.shutdown()
        }
    }

    @Test fun rejectsWrongToken() {
        // 127.0.0.1 からはトークンなしでも通る設定 (trust_loopback) のため、サーバ側の拒否は LAN アドレスで確かめる
        val lan = System.getenv("BSCS_TEST_LAN")
        assumeTrue("BSCS_TEST_LAN が未指定", !lan.isNullOrEmpty())
        val rec = Recorder()
        val info = ConnectInfo.parse("https://$lan:$httpsPort/cam#token=${"x".repeat(32)}&fp=$pin")!!
        val client = ScouterClient(info, rec, device = "jvm-test")
        try {
            client.connect()
            assertTrue("失敗の通知が来ない", rec.closed.await(10, TimeUnit.SECONDS))
            assertEquals(1L, rec.opened.count)
            assertFalse("トークン違いは再試行しない", rec.willRetry)
            println("wrong token -> ${rec.closeReason}")
        } finally {
            client.shutdown()
        }
    }

    /** PC の確認 UI に表示された QR コード (画面の写し) を読み、その内容だけで接続できること。 */
    @Test fun connectsWithQrShownOnPcUi() {
        val path = System.getenv("BSCS_TEST_QR")
        assumeTrue("BSCS_TEST_QR が未指定", !path.isNullOrEmpty())
        val image = javax.imageio.ImageIO.read(File(path!!))
        assertNotNull("QR の画像を読めない: $path", image)
        val w = image.width
        val h = image.height
        val rgb = image.getRGB(0, 0, w, h, null, 0, w)
        val luma = ByteArray(w * h) { i -> Luma.of((rgb[i] shr 16) and 0xff, (rgb[i] shr 8) and 0xff, rgb[i] and 0xff).toByte() }
        val text = QrReader.decode(luma, w, h)
        assertNotNull("QR を読み取れない", text)
        val info = ConnectInfo.parse(text!!)
        assertNotNull("QR の中身が接続 URL ではない", info)
        assertEquals(token, info!!.token)
        assertEquals(pin, info.pin)
        assertEquals(httpsPort, info.port)
        assertTrue("LAN 内のアドレスではない: ${info.host}", info.isLocalAddress())
        val rec = Recorder()
        val client = ScouterClient(info, rec, device = "jvm-test-qr", app = "android")
        try {
            client.connect()
            assertTrue("QR の内容で接続できない: ${rec.closeReason}", rec.opened.await(10, TimeUnit.SECONDS))
            assertNotNull(rec.waitFor(ServerMessage.State::class.java, 5000) { it.welcome })
            assertTrue(client.sendLog("info", "jvm-test: QR で接続"))
            assertTrue(client.sendStatus(mapOf("sendFps" to 0.0, "thermal" to 0)))
            println("qr -> ${info.host}:${info.port} (LAN)")
        } finally {
            client.shutdown()
        }
    }
}
