// 🤖 AI 生成
package jp.local.bscardscouter

object CardParser {
    const val MAX_CARDS = 6

    private const val SET_CODE =
        """(?:\d{2}R(?:BS|SD|DB|CB)\d{2}|(?:BSC|BS|SD|CBX|CB|PB|PC)\d{2}|(?:RPX|RP|PX|P)\d{2})"""
    private const val SERIAL = """[A-Z]{0,3}\d{2,3}(?![A-Z0-9])"""
    private val CARD_NO = Regex("""(?<![A-Z0-9])$SET_CODE-$SERIAL""")

    // OCR で欠けるハイフン、BS の取り違え (8S, 85, B5) の補正用
    private val SPACE_AS_HYPHEN = Regex("""(?<![A-Z0-9])($SET_CODE) +(?=$SERIAL)""")
    private val MISREAD_BS = Regex("""(?<![A-Z0-9])(?:8S|85|B5)(?=\d{2}[- ])""")

    private val SERIES_26R = Regex("""(?<![A-Z0-9])(\d{2})[RP4]([B8][S5]|[S5]D|D[B8]|C[B8])(?=\d{2}-)""")

    fun parseCardNo(response: String): String? {
        val normalized = response.map { c ->
            when (c) {
                in '！'..'～' -> c - 0xFEE0
                '‐', '‑', '–', '—', '−', 'ー' -> '-'
                else -> c
            }
        }.joinToString("").uppercase()
        // 26RBS01 形式の英字部分は字形が固定のため、OCR の取り違え (R→P/4, B→8, S→5) を補正
        val letters = SERIES_26R.replace(MISREAD_BS.replace(normalized, "BS")) { m ->
            val code = m.groupValues[2].replace('8', 'B').replace('5', 'S')
            "${m.groupValues[1]}R$code"
        }
        val fixed = SPACE_AS_HYPHEN.replace(letters) { "${it.groupValues[1]}-" }
        return CARD_NO.find(fixed)?.value
    }
}
