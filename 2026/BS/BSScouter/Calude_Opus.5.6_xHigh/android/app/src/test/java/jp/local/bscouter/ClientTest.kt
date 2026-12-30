// 🤖 AI生成 (Claude Opus 5.6): 単体テスト + 実サーバ結合テスト (環境変数 BSS_PAIR / BSS_FRAMES がある時だけ)
package jp.local.bscouter

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.json.JSONObject
import java.io.File
import java.io.IOException

class ClientTest {
    private val fp = "ab".repeat(32)
    private fun link(h: String) = "bscouter://pair?h=$h&p=8502&t=0123456789abcdef-_&fp=$fp"

    @Test fun pairAcceptsLanOnly() {
        assertEquals(PairInfo("192.168.1.5", 8502, "0123456789abcdef-_", fp), PairInfo.parse(link("192.168.1.5")))
        assertEquals(PairInfo.parse(link("10.0.0.2")), PairInfo.parse(PairInfo.parse(link("10.0.0.2"))!!.toUri()))
        for (bad in listOf(link("8.8.8.8"), link("evil.example"), link("192.168.1.5").replace("fp=ab", "fp=zz"), "https://a/", "")) assertNull(bad, PairInfo.parse(bad))
    }

    @Test fun pacerThrottlesAndBacksOff() {
        var t = 1_000L
        val p = Pacer { t }
        assertTrue(p.take()); assertFalse(p.take())
        var n = 0; repeat(1_000) { t += 10; if (p.take()) n++ }          // 10 秒間
        assertTrue("$n", n in 98..104)
        p.thermal = 3; assertEquals(333, p.intervalMs()); p.thermal = 0
        p.battery = 10; p.charging = false; assertEquals(200, p.intervalMs())
        assertEquals(500, p.failed()); assertEquals(1_000, p.failed()); repeat(6) { p.failed() }; assertEquals(8_000, p.failed())
        p.ok(); assertEquals(500, p.failed())
    }

    @Test fun parsesReply() {
        val r = ServerClient.parse(JSONObject("""{"cards":[{"slot":1,"no":null,"name":"","status":"pending","quad":[[1,2],[3,4],[5,6],[7,8]]}],"interval_ms":83,"throttle":null,"want_still":true,"size":[540,960],"command":{"torch":true}}"""))
        assertNull(r.cards[0].no); assertEquals(8f, r.cards[0].quad[7]); assertTrue(r.wantStill); assertNull(r.throttle); assertTrue(r.command.getBoolean("torch"))
    }

    // 🤖 AI 追記 (2026-12-29): 識別不可は UNK、PC 画面のスチル要求の番号
    @Test fun unknownIsUnkAndShotIsParsed() {
        fun reply(no: String, status: String, extra: String) = ServerClient.parse(JSONObject("""{"cards":[{"slot":1,"no":$no,"name":"","status":"$status","quad":[[1,2],[3,4],[5,6],[7,8]]}]$extra}"""))
        assertEquals("UNK", reply("null", "unknown", "").cards[0].label)
        assertEquals("識別中", reply("null", "pending", "").cards[0].label)
        assertEquals("BS72-084", reply("\"BS72-084\"", "identified", "").cards[0].label)
        assertEquals(7, reply("null", "unknown", ""","want_still":true,"shot":7""").shot)
        assertEquals(0, reply("null", "unknown", ""","want_still":true,"shot":null""").shot)
    }

    // 🤖 AI 追記 (2026-12-28): カード名の受信・折り返し・配置
    @Test fun cardNamesAreWrappedAndNeverOverlap() {
        val r = ServerClient.parse(JSONObject("""{"cards":[{"slot":1,"no":"BS61-022","name":"G∴B モンカラー","status":"identified","quad":[[1,2],[3,4],[5,6],[7,8]]}]}"""))
        assertEquals("G∴B モンカラー", r.cards[0].name)
        val name = "ムーンライト・レッサーパンダ"; val lines = LabelLayout.wrap(name, 80f) { it.length * 11f }
        assertEquals(name, lines.joinToString("")); assertTrue("$lines", lines.size > 1 && lines.all { it.length <= 7 && it[0] !in "ー・ッ" })
        val cards = (0 until 6).map { Box(20f + 125f * (it % 3), 100f + 60f * (it / 3), 84f, 118f) }                        // 上下の段が近い配置
        val sizes = LabelLayout.room(cards, 412f, 60f).map { it to 55f }
        val b = LabelLayout.place(cards.map { it.x + it.w / 2 to it.y + it.h / 2 }, sizes, 412f, 860f)
        for (i in b.indices) for (k in 0 until i) assertTrue("$i $k $b", b[i].x >= b[k].x + b[k].w || b[k].x >= b[i].x + b[i].w || b[i].y >= b[k].y + b[k].h || b[k].y >= b[i].y + b[i].h)
    }

    @Test fun liveServer() {
        val uri = System.getenv("BSS_PAIR"); val dir = System.getenv("BSS_FRAMES")
        assumeTrue(uri != null && dir != null)
        val pair = PairInfo.parse(uri!!); assertNotNull(pair)
        val c = ServerClient(pair!!, "android-test")
        val files = File(dir!!).listFiles()!!.filter { it.name.startsWith("f") }.sorted()
        val t0 = System.nanoTime(); var last: FrameReply? = null
        val p = Pacer { System.nanoTime() / 1_000_000 }
        var n = 0
        while (n < files.size) { if (p.take()) { last = c.sendFrame(files[n].readBytes()); p.serverIntervalMs = last.intervalMs; n++ } else Thread.sleep(2) }
        val fps = (n - 1) / ((System.nanoTime() - t0) / 1e9)
        println("LIVE frames=$n fps=%.2f nos=%s".format(fps, last!!.cards.map { it.no }))
        assertEquals(6, last.cards.size); assertTrue(last.cards.all { it.no != null })
        val s = c.sendStill(File(dir, "still.jpg").readBytes()); println("STILL ${s.getInt("count")} ${s.getJSONArray("cards")}"); assertEquals(6, s.getInt("count"))
        assertTrue(c.sendTelemetry(JSONObject().put("battery", 80).put("charging", true).put("kind", "android")).getBoolean("ok"))
        assertThrows(IOException::class.java) { ServerClient(pair.copy(fingerprint = fp), "x").sendFrame(files[0].readBytes()) }      // 別の証明書は拒否
        assertThrows(AuthException::class.java) { ServerClient(pair.copy(token = "wrong-token-0123456789"), "x").sendFrame(files[0].readBytes()) }
    }
}
