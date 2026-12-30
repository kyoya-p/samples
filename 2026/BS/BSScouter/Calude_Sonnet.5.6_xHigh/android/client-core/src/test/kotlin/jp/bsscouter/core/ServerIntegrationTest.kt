// 🤖[AI 生成 (Claude)]
package jp.bsscouter.core

import java.awt.RenderingHints
import java.awt.image.BufferedImage
import java.io.ByteArrayOutputStream
import java.io.File
import javax.imageio.ImageIO
import javax.net.ssl.SSLException
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

/**
 * アプリが使う通信コードで、起動中の認識サーバと結合する。
 * BSSCOUTER_TEST_URL が空なら何もしない。
 */
class ServerIntegrationTest {
    private fun setting(name: String) = System.getProperty(name).orEmpty()

    private fun jpeg(source: BufferedImage, longSide: Int): ByteArray {
        val scale = minOf(1.0, longSide.toDouble() / maxOf(source.width, source.height))
        val image = BufferedImage((source.width * scale).toInt(), (source.height * scale).toInt(), BufferedImage.TYPE_INT_RGB)
        val g = image.createGraphics()
        g.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BILINEAR)
        g.drawImage(source, 0, 0, image.width, image.height, null)
        g.dispose()
        return ByteArrayOutputStream().also { ImageIO.write(image, "jpg", it) }.toByteArray()
    }

    @Test
    fun liveFramesThenHiresPhotoIdentifyCards() {
        val url = setting("BSSCOUTER_TEST_URL")
        if (url.isEmpty()) {
            println("BSSCOUTER_TEST_URL 未設定のため省略")
            return
        }
        val still = File(setting("BSSCOUTER_TEST_STILL"))
        val token = setting("BSSCOUTER_TEST_TOKEN")
        val pin = setting("BSSCOUTER_TEST_CERT_SHA256")
        val client = ScoutClient(url, token, "jvm-test", pin)
        val live = jpeg(ImageIO.read(still), 960)

        var result = client.sendFrame(live)
        assertEquals(6, result.cards.size)

        val hires = client.sendHires(still.readBytes())
        assertEquals(6, hires.detected)

        val deadline = System.currentTimeMillis() + 120_000
        while (System.currentTimeMillis() < deadline) {
            Thread.sleep(500)
            result = client.sendFrame(live)
            if (result.cards.count { it.cardNo != null } == 6 && result.cards.none { it.status == "pending" }) break
        }
        println(result.cards.joinToString { "${it.label} [${it.status}]" })
        assertTrue(result.cards.count { it.status == "recognized" || it.status == "confirmed" } >= 4)
        client.sendStatus(mapOf("app" to "jvm-test", "battery" to 80, "charging" to true))

        if (url.startsWith("https://")) {
            val wrong = ScoutClient(url, token, "jvm-test", "00".repeat(32))
            assertFailsWith<SSLException> { wrong.sendFrame(live) }
        }
    }
}
