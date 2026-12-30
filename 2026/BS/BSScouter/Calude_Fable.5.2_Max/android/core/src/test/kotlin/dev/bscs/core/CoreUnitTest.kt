// 🤖 AI 作成 (Claude Fable 5.2): :core の単体試験 (JSON・プロトコル・接続 URL・送信制御・座標変換・証明書ピン・濃淡変換・QR 読み取り)
package dev.bscs.core

import java.io.ByteArrayInputStream
import java.nio.ByteBuffer
import java.security.cert.CertificateException
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class CoreUnitTest {
    // ---- JSON
    @Test fun jsonRoundTrip() {
        val text = """{"type":"result","seq":12,"ok":true,"none":null,"cards":[{"name":"弓魔神","quad":[[0.1,0.2],[0.3,0.4]]}],"s":"a\"b\n\u3042"}"""
        val obj = MiniJson.parseObject(text)
        assertEquals("result", obj["type"])
        assertEquals(12.0, obj["seq"])
        assertEquals(true, obj["ok"])
        assertNull(obj["none"])
        assertEquals("a\"b\nあ", obj["s"])
        val again = MiniJson.parseObject(MiniJson.stringify(obj))
        assertEquals(obj, again)
    }

    @Test fun jsonRejectsBrokenInput() {
        for (bad in listOf("", "{", "{\"a\":}", "[1,2", "{\"a\":1} x", "nul", "\"abc", "[" .repeat(100))) {
            try { MiniJson.parse(bad); fail("受理してはいけない: $bad") } catch (e: JsonException) { /* 期待どおり */ }
        }
    }

    @Test fun jsonStringifyNumbersAndEscapes() {
        assertEquals("{\"a\":1,\"b\":1.5,\"c\":\"x\\\\y\"}", MiniJson.stringify(linkedMapOf("a" to 1, "b" to 1.5, "c" to "x\\y")))
        assertEquals("[null,true,3]", MiniJson.stringify(listOf(null, true, 3L)))
    }

    // ---- フレーム
    @Test fun frameHeaderLayout() {
        val jpeg = byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 1, 2, 3)
        val msg = Protocol.encodeFrame(Protocol.FRAME_LIVE, 0x01020304, 0x1122334455667788L, jpeg)
        assertEquals(13 + 5, msg.size)
        val buf = ByteBuffer.wrap(msg)
        assertEquals(0x46.toByte(), buf.get())
        assertEquals(0x01020304, buf.getInt())
        assertEquals(0x1122334455667788L, buf.getLong())
        assertArrayEquals(jpeg, msg.copyOfRange(13, msg.size))
        val part = Protocol.encodeFrame(Protocol.FRAME_STILL, 7, 9L, jpeg, 2, 3)
        assertEquals(0x53.toByte(), part[0])
        assertArrayEquals(byteArrayOf(1, 2, 3), part.copyOfRange(13, part.size))
    }

    @Test(expected = IllegalArgumentException::class) fun frameRejectsUnknownKind() {
        Protocol.encodeFrame(0x41, 1, 0L, ByteArray(4))
    }

    // ---- サーバからの通知
    @Test fun parseWelcomeAndState() {
        val m = Protocol.parse("""{"type":"welcome","mode":"live","spec":"hybrid","camera":{"longSide":960,"fps":10,"idleFps":2,"jpegQuality":0.72,"stillLongSide":4096,"maxInFlight":2}}""")
        m as ServerMessage.State
        assertTrue(m.welcome)
        assertEquals("hybrid", m.spec)
        assertEquals(CameraConfig(960, 10.0, 2.0, 0.72, 4096, 2), m.config)
        val s = Protocol.parse("""{"type":"state","mode":"still","spec":"ocr","camera":{"longSide":99999,"fps":500}}""") as ServerMessage.State
        assertFalse(s.welcome)
        assertEquals("still", s.mode)
        assertEquals(4096, s.config.longSide)      // 範囲外の値は丸める
        assertEquals(30.0, s.config.fps, 0.0)
    }

    @Test fun parseResultAndLabels() {
        val m = Protocol.parse("""{"type":"result","mode":"live","seq":41,"totalMs":31.5,"cards":[
            {"id":1,"quad":[[0.1,0.2],[0.5,0.2],[0.5,0.8],[0.1,0.8]],"cardNo":"BS72-063","name":"弓魔神","state":"confirmed","score":0.93,"pending":[]},
            {"id":2,"quad":[[0,0],[1,0],[1,1],[0,1]],"cardNo":"UNK","name":"","state":"pending","score":0.7,"guess":"BS72-084","pending":["embed"]},
            {"id":3,"quad":null,"cardNo":"UNK","name":"","state":"unknown","score":0.1,"pending":[]}]}""") as ServerMessage.Result
        assertEquals(41L, m.seq)
        assertEquals(3, m.cards.size)
        assertEquals("BS72-063" to "弓魔神", m.cards[0].label())
        assertEquals(0.5f, m.cards[0].quad!![2], 1e-6f)
        assertEquals("UNK" to "照合中 (BS72-084?)", m.cards[1].label())
        assertNull(m.cards[2].quad)
        assertEquals("UNK" to "", m.cards[2].label())
    }

    @Test fun parseOtherMessages() {
        assertEquals(ServerMessage.Command("still"), Protocol.parse("""{"type":"command","action":"still","by":"pc"}"""))
        assertEquals(ServerMessage.Control(false, "待機"), Protocol.parse("""{"type":"control","active":false,"message":"待機"}"""))
        assertEquals(ServerMessage.StillDone("s1"), Protocol.parse("""{"type":"stillDone","stillId":"s1"}"""))
        assertTrue(Protocol.parse("""{"type":"stillUpdate","stillId":"s1","index":2,"card":{"id":2,"cardNo":"BS72-084","name":"キズナフィールド","state":"confirmed","score":0.9}}""") is ServerMessage.StillUpdate)
        assertTrue(Protocol.parse("not json") is ServerMessage.Unknown)
        assertTrue(Protocol.parse("""{"type":"future"}""") is ServerMessage.Unknown)
    }

    // ---- 接続 URL (QR)
    @Test fun connectInfoFromQr() {
        val info = ConnectInfo.parse("https://192.168.1.20:8505/cam#token=abcDEF_-0123456789xyz&fp=PinValue_123")!!
        assertEquals(ConnectInfo("192.168.1.20", 8505, "abcDEF_-0123456789xyz", "PinValue_123"), info)
        assertEquals("wss://192.168.1.20:8505/ws?role=camera&token=abcDEF_-0123456789xyz&app=android&device=Pixel+7", info.wsUrl("android", "Pixel 7"))
        val alt = ConnectInfo.parse("bscs://connect?host=10.0.0.5&port=8505&token=abcDEF_-0123456789xyz&fp=P")!!
        assertEquals("10.0.0.5", alt.host)
        assertEquals("P", alt.pin)
        assertNull(ConnectInfo.parse("https://192.168.1.20:8505/cam#fp=x"))                       // トークンなし
        assertNull(ConnectInfo.parse("http://192.168.1.20:8105/cam#token=abcDEF_-0123456789xyz"))  // 平文は不可
        assertNull(ConnectInfo.parse("https://192.168.1.20:8505/cam#token=short"))
        assertNull(ConnectInfo.parse("こんにちは"))
        assertNull(ConnectInfo.parse("https://example.com/cam#token=abcDEF_-0123456789xyz")!!.pin)
    }

    // ---- 送信制御
    @Test fun rateFollowsConfigAndConditions() {
        val rc = RateController(CameraConfig(fps = 10.0, idleFps = 2.0, maxInFlight = 2))
        assertEquals(10.0, rc.effectiveFps(), 0.0)
        rc.idle = true
        assertEquals(2.0, rc.effectiveFps(), 0.0)
        rc.idle = false
        rc.thermalStatus = 2
        assertEquals(5.0, rc.effectiveFps(), 0.0)
        rc.thermalStatus = 3
        assertEquals(2.0, rc.effectiveFps(), 0.0)
        rc.thermalStatus = 0
        rc.batteryFraction = 0.10
        assertEquals(5.0, rc.effectiveFps(), 0.0)
        rc.charging = true
        assertEquals(10.0, rc.effectiveFps(), 0.0)
        assertEquals("", rc.throttleReason())
    }

    @Test fun rateLimitsByIntervalAndInFlight() {
        val rc = RateController(CameraConfig(fps = 10.0, maxInFlight = 2))
        assertTrue(rc.shouldSend(1000, 0))
        rc.markSent(1000)
        assertFalse(rc.shouldSend(1050, 0))
        assertTrue(rc.shouldSend(1095, 0))
        assertFalse(rc.shouldSend(2000, 2))    // 返事待ちが上限
        var sent = 0
        var t = 0L
        val rc2 = RateController(CameraConfig(fps = 10.0))
        while (t < 10_000) { if (rc2.shouldSend(t, 0)) { rc2.markSent(t); sent++ }; t += 33 }   // 30 fps のカメラ
        assertTrue("10 秒で約 100 枚: $sent", sent in 95..105)
    }

    @Test fun motionDetectorGoesIdleAndWakes() {
        val md = MotionDetector()
        val a = ByteArray(256) { 100 }
        val b = ByteArray(256) { 140.toByte() }
        assertFalse(md.update(a, 0))
        assertFalse(md.update(a, 1000))
        assertTrue(md.update(a, 2500))
        assertFalse(md.update(b, 2600))
    }

    // ---- 座標変換
    @Test fun overlayFitCenter() {
        val r = OverlayMath.fitCenter(1080f, 2000f, 540f, 960f)
        assertEquals(0f, r[0], 0.01f)
        assertEquals(40f, r[1], 0.01f)
        assertEquals(1080f, r[2], 0.01f)
        assertEquals(1920f, r[3], 0.01f)
        val q = OverlayMath.mapQuad(floatArrayOf(0f, 0f, 1f, 0f, 1f, 1f, 0.5f, 0.5f), r)
        assertArrayEquals(floatArrayOf(0f, 40f, 1080f, 40f, 1080f, 1960f, 540f, 1000f), q, 0.01f)
    }

    // ---- 証明書ピン
    private val pem = """
-----BEGIN CERTIFICATE-----
MIIBIjCByaADAgECAgMS1ocwCgYIKoZIzj0EAwIwGTEXMBUGA1UEAwwOYnNjcyB1
bml0IHRlc3QwIBcNMjYwMTAxMDAwMDAwWhgPMjEyNTEyMDgwMDAwMDBaMBkxFzAV
BgNVBAMMDmJzY3MgdW5pdCB0ZXN0MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE
ydsyL4M/4jtACf9WGqfNqIEsgYWxWzHQXLNIqMOOAWR2RAjF5bavLMomGu3wwhcQ
tbj6yeFFWtC78xrA8VGvwjAKBggqhkjOPQQDAgNIADBFAiEA4XqwXwzEAJ8p926u
3E9rzT02ru5IMRqocwwGUic+R80CIFwi6HkicrUG7obDinQS32IXi/0F7PjOP7ol
BmWBO+Ae
-----END CERTIFICATE-----
""".trimIndent()
    private val expectedPin = "ovDWfcp4QAUdVoN51hhSZ9O5XecX9rJis_Ox3Z5Ni5w"

    private fun cert(): X509Certificate =
        CertificateFactory.getInstance("X.509").generateCertificate(ByteArrayInputStream(pem.toByteArray())) as X509Certificate

    @Test fun pinMatchesServerFormat() {
        assertEquals(expectedPin, PinnedTrust.spkiPin(cert()))
        assertTrue(PinnedTrust.matches(cert(), expectedPin))
        assertFalse(PinnedTrust.matches(cert(), expectedPin.reversed()))
    }

    @Test fun trustManagerAcceptsOnlyPinnedCertificate() {
        PinnedTrust.Manager(expectedPin).checkServerTrusted(arrayOf(cert()), "ECDHE_ECDSA")
        try {
            PinnedTrust.Manager("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA").checkServerTrusted(arrayOf(cert()), "ECDHE_ECDSA")
            fail("ピンが違う証明書を受理した")
        } catch (e: CertificateException) { /* 期待どおり */ }
        try {
            PinnedTrust.Manager(expectedPin).checkServerTrusted(emptyArray(), "ECDHE_ECDSA")
            fail("証明書なしを受理した")
        } catch (e: CertificateException) { /* 期待どおり */ }
        assertNotNull(PinnedTrust.socketFactory(PinnedTrust.Manager(expectedPin)))
    }

    // ---- 小さな変化の検出 (カード 1 枚を置いた程度)
    @Test fun motionDetectorSeesSmallLocalChange() {
        val md = MotionDetector()
        val a = ByteArray(256) { 100 }
        md.update(a, 0)
        assertTrue(md.update(a, 2500))
        val b = a.copyOf()
        for (i in listOf(40, 41, 56, 57)) b[i] = 150.toByte()      // 256 マス中 4 マスだけ変化 (平均の差は 0.8)
        assertFalse("小さな変化を見逃した", md.update(b, 2600))
        val c = b.copyOf()
        c[200] = 150.toByte()                                       // 1 マスだけの変化はノイズ扱い
        assertFalse(md.update(c, 3000))
        assertTrue(md.update(c, 4700))
    }

    // ---- 接続先が LAN 内かどうか
    @Test fun localAddressCheck() {
        fun local(host: String) = ConnectInfo(host, 8505, "t".repeat(32), null).isLocalAddress()
        for (h in listOf("192.168.11.10", "10.0.0.5", "172.16.0.1", "172.31.255.254", "127.0.0.1", "169.254.3.4", "fe80::1", "fd12:3456::1", "::1", "pc.local", "localhost"))
            assertTrue(h, local(h))
        for (h in listOf("8.8.8.8", "172.32.0.1", "172.15.0.1", "192.169.1.1", "example.com", "2001:db8::1", "999.1.1.1", "192.168.1"))
            assertFalse(h, local(h))
    }

    // ---- 濃淡変換 (行の長さに余白がある場合も含む)
    private fun rgba(width: Int, height: Int, rowStride: Int, color: (Int, Int) -> Int): ByteBuffer {
        val buf = ByteBuffer.allocate(rowStride * height)
        for (y in 0 until height) for (x in 0 until width) {
            val c = color(x, y)
            val p = y * rowStride + x * 4
            buf.put(p, (c shr 16).toByte()); buf.put(p + 1, (c shr 8).toByte()); buf.put(p + 2, c.toByte()); buf.put(p + 3, 0xff.toByte())
        }
        return buf
    }

    @Test fun lumaFromRgbaHandlesStrideAndStep() {
        val w = 10
        val h = 6
        val buf = rgba(w, h, w * 4 + 12) { x, y -> if ((x + y) % 2 == 0) 0xffffff else 0x000000 }
        val out = ByteArray(w * h)
        assertEquals(w to h, Luma.fromRgba(buf, w, h, w * 4 + 12, 4, out))
        for (y in 0 until h) for (x in 0 until w) assertEquals("($x,$y)", if ((x + y) % 2 == 0) 255 else 0, out[y * w + x].toInt() and 0xff)
        val half = ByteArray(15)
        assertEquals(5 to 3, Luma.fromRgba(buf, w, h, w * 4 + 12, 4, half, step = 2))
        assertTrue(half.all { (it.toInt() and 0xff) == 255 })       // 偶数の位置だけを拾うので全部白
        assertEquals(76, Luma.of(255, 0, 0))
        assertEquals(149, Luma.of(0, 255, 0))
        assertEquals(28, Luma.of(0, 0, 255))
    }

    @Test fun thumb16ReflectsLayout() {
        val w = 320
        val h = 640
        val buf = rgba(w, h, w * 4 + 8) { x, _ -> if (x < w / 2) 0x202020 else 0xe0e0e0 }
        val t = Luma.thumb16(buf, w, h, w * 4 + 8, 4)
        for (cy in 0 until 16) for (cx in 0 until 16)
            assertEquals("($cx,$cy)", if (cx < 8) 0x20 else 0xe0, t[cy * 16 + cx].toInt() and 0xff)
        assertTrue(Luma.thumb16(rgba(32, 32, 128) { _, _ -> 0xffffff }, 32, 32, 128, 4).all { it.toInt() == 0 })   // 小さすぎる画像は使わない
    }

    // ---- QR コード (接続 URL を QR にして読み戻す)
    @Test fun qrRoundTrip() {
        val url = "https://192.168.11.10:8505/cam#token=" + "Ab1_".repeat(8) + "&fp=" + expectedPin
        val matrix = com.google.zxing.qrcode.QRCodeWriter().encode(url, com.google.zxing.BarcodeFormat.QR_CODE, 0, 0)
        val scale = 5
        val margin = 40
        val w = matrix.width * scale + margin * 2
        val h = matrix.height * scale + margin * 2 + 60             // 画面の一部に写っている想定で余白を足す
        val luma = ByteArray(w * h) { 235.toByte() }
        for (y in 0 until matrix.height * scale) for (x in 0 until matrix.width * scale)
            if (matrix.get(x / scale, y / scale)) luma[(y + margin) * w + x + margin] = 25
        val text = QrReader.decode(luma, w, h)
        assertEquals(url, text)
        val info = ConnectInfo.parse(text!!)!!
        assertEquals("192.168.11.10", info.host)
        assertEquals(expectedPin, info.pin)
        assertTrue(info.isLocalAddress())
        assertNull(QrReader.decode(ByteArray(w * h) { 128.toByte() }, w, h))
        assertNull(QrReader.decode(ByteArray(10), 100, 100))
    }
}
