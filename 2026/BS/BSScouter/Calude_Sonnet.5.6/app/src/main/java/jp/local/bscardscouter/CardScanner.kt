// 🤖 AI 生成
package jp.local.bscardscouter

import android.graphics.Bitmap
import android.graphics.Matrix
import android.os.SystemClock
import android.util.Log
import com.google.ai.edge.litertlm.Backend
import com.google.ai.edge.litertlm.Content
import com.google.ai.edge.litertlm.Contents
import com.google.ai.edge.litertlm.ConversationConfig
import com.google.ai.edge.litertlm.Engine
import com.google.ai.edge.litertlm.EngineConfig
import com.google.ai.edge.litertlm.SamplerConfig
import java.io.ByteArrayOutputStream

/** Gemma4 (端末内) で切り出したカード画像の番号を読む。同一スレッドから使用 */
class CardScanner private constructor(private val engine: Engine) : AutoCloseable {

    /** 番号はカード右下に小さく印字。card は縦向きで上下が不明なため、読めなければ逆向きで試行 */
    fun read(card: Bitmap): String? =
        listOf(0f, 180f).firstNotNullOfOrNull { degrees ->
            val area = numberArea(rotate(card, degrees))
            val answer = ask(area, READ_PROMPT, READ_TOKENS)
            Log.d(TAG, "read ${area.width}x${area.height} rot $degrees: $answer")
            CardParser.parseCardNo(answer)
        }

    // 番号のある右下を切り出して拡大し、文字の解像度を確保
    private fun numberArea(card: Bitmap): Bitmap {
        val left = (card.width * NUMBER_LEFT).toInt()
        val top = (card.height * NUMBER_TOP).toInt()
        val area = Bitmap.createBitmap(card, left, top, card.width - left, card.height - top)
        return Bitmap.createScaledBitmap(area, area.width * 3, area.height * 3, true)
    }

    private fun rotate(image: Bitmap, degrees: Float): Bitmap =
        Bitmap.createBitmap(image, 0, 0, image.width, image.height, Matrix().apply { postRotate(degrees) }, true)

    // 画像ごとに会話を作り直し、前の回答の影響を排除
    private fun ask(image: Bitmap, prompt: String, maxTokens: Int): String {
        val start = SystemClock.elapsedRealtime()
        // 毎回同じ結果になるよう topK = 1
        val config = ConversationConfig(samplerConfig = SamplerConfig(topK = 1, topP = 1.0, temperature = 1.0), maxOutputToken = maxTokens)
        return engine.createConversation(config).use { conversation ->
            val jpeg = ByteArrayOutputStream().also { image.compress(Bitmap.CompressFormat.JPEG, 95, it) }
            conversation.sendMessage(
                Contents.of(Content.ImageBytes(jpeg.toByteArray()), Content.Text(prompt))
            ).toString()
        }.also { Log.d(TAG, "inference ${SystemClock.elapsedRealtime() - start}ms") }
    }

    override fun close() = engine.close()

    companion object {
        private const val TAG = "BSCardScouter"
        // 具体的な番号を例示すると読めない時にそのまま回答するため、形式のみ提示
        private const val READ_PROMPT =
            "This is the bottom right corner of a Battle Spirits trading card. Read the card number " +
                "printed in small text (a set code, a hyphen and a number, like BS##-### or " +
                "##RBS##-###, # is a digit). Answer with the card number only. " +
                "If there is no readable card number, answer NONE."
        private const val READ_TOKENS = 32
        private const val NUMBER_LEFT = 0.55f
        private const val NUMBER_TOP = 0.83f
        private const val CPU_THREADS = 4

        /** GPU で初期化できない端末は CPU を使用 */
        fun create(modelPath: String, cacheDir: String): CardScanner =
            runCatching { open(modelPath, cacheDir, Backend.GPU()) }
                .getOrElse { open(modelPath, cacheDir, Backend.CPU(threadCount = CPU_THREADS)) }

        private fun open(modelPath: String, cacheDir: String, backend: Backend): CardScanner {
            val engine = Engine(
                EngineConfig(
                    modelPath = modelPath,
                    backend = backend,
                    visionBackend = backend,
                    cacheDir = cacheDir,
                )
            )
            try {
                engine.initialize()
            } catch (e: Exception) {
                engine.close()
                throw e
            }
            return CardScanner(engine)
        }
    }
}
