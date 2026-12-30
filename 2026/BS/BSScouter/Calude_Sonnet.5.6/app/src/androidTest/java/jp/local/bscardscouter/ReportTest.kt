// 🤖 AI 生成
package jp.local.bscardscouter

import android.graphics.BitmapFactory
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** files/sample.jpg を認識し、途中経過をテスト Web サーバへ送信 (引数 report_url がある時のみ) */
@RunWith(AndroidJUnit4::class)
class ReportTest {
    @Test
    fun sendsResultsToServer() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val url = InstrumentationRegistry.getArguments().getString("report_url")
        val model = File(context.filesDir, "gemma-4-E2B-it.litertlm")
        val image = File(context.filesDir, "sample.jpg")
        assumeTrue(url != null && model.exists() && image.exists())

        val frame = BitmapFactory.decodeFile(image.path)
        val tracker = CardTracker()
        var cards = tracker.update(CardDetector.detect(frame))
        assertEquals(200, Reporter.post(url!!, frame, cards))
        CardScanner.create(model.path, context.cacheDir.path).use { scanner ->
            cards.forEach {
                cards = tracker.setCardNo(it.id, scanner.read(CardDetector.crop(frame, it.quad)))
                assertEquals(200, Reporter.post(url, frame, cards))
            }
        }
    }
}
