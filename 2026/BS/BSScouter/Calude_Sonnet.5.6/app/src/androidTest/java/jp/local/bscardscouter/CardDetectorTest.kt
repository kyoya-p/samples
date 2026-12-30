// 🤖 AI 生成
package jp.local.bscardscouter

import android.graphics.BitmapFactory
import android.os.SystemClock
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** モデル不要。files/sample.jpg (カード 6 枚) の検出数、切り出しの向き、処理時間を確認 */
@RunWith(AndroidJUnit4::class)
class CardDetectorTest {
    @Test
    fun detectsSixCards() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val image = File(context.filesDir, "sample.jpg")
        assumeTrue(image.exists())

        val frame = BitmapFactory.decodeFile(image.path)
        val start = SystemClock.elapsedRealtime()
        val quads = CardDetector.detect(frame)
        Log.i("BSCardScouter", "detect ${SystemClock.elapsedRealtime() - start}ms ${quads.size}")
        assertEquals(6, quads.size)
        quads.forEachIndexed { i, quad ->
            val card = CardDetector.crop(frame, quad)
            assert(card.height > card.width)
            File(context.filesDir, "card$i.png").outputStream().use { card.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it) }
        }
    }
}
