// 🤖 AI 生成
package jp.local.bscardscouter

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.util.Log
import android.view.View
import android.view.View.MeasureSpec
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * 端末内の画像を実モデルで認識し、枠と番号を描いた files/overlay.png を保存する。
 * アプリの files/ に gemma-4-E2B-it.litertlm と sample.jpg を置いて実行 (無ければスキップ)。
 * sample.txt (正解のカード番号を 1 行 1 件) があれば照合する
 */
@RunWith(AndroidJUnit4::class)
class CardScannerTest {
    @Test
    fun readsSampleImage() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val model = File(context.filesDir, "gemma-4-E2B-it.litertlm")
        val image = File(context.filesDir, "sample.jpg")
        assumeTrue(model.exists() && image.exists())

        val frame = BitmapFactory.decodeFile(image.path)
        val tracker = CardTracker()
        var cards = tracker.update(CardDetector.detect(frame))
        CardScanner.create(model.path, context.cacheDir.path).use { scanner ->
            cards.forEach { cards = tracker.setCardNo(it.id, scanner.read(CardDetector.crop(frame, it.quad))) }
        }
        cards.forEach { Log.i("BSCardScouter", "result ${it.cardNo} ${it.quad}") }
        Log.i("BSCardScouter", "result detected=${cards.size}")
        saveOverlay(context, frame, cards)

        val expected = File(context.filesDir, "sample.txt")
        if (!expected.exists()) return
        val answers = expected.readLines().map { it.trim() }.filter { it.isNotEmpty() }
        assertEquals(answers.sorted(), cards.mapNotNull { it.cardNo }.sorted())
    }

    // 画面と同じ OverlayView で描画
    private fun saveOverlay(context: Context, frame: Bitmap, cards: List<TrackedCard>) {
        val width = 1080
        val height = frame.height * width / frame.width
        val result = Bitmap.createScaledBitmap(frame, width, height, true).copy(Bitmap.Config.ARGB_8888, true)
        OverlayView(context).apply {
            this.cards = cards
            measure(
                MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                MeasureSpec.makeMeasureSpec(height, View.MeasureSpec.EXACTLY),
            )
            layout(0, 0, width, height)
        }.draw(Canvas(result))
        File(context.filesDir, "overlay.png").outputStream().use { result.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }
}
