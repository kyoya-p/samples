// 🤖 AI 作成 (Claude Fable 5.2): 依存なしの小さな JSON 読み書き (Android でも PC の JVM でも同じ動作にするため)
package dev.bscs.core

/** JSON を Map / List / String / Double / Boolean / null に読む。壊れた入力は [JsonException]。 */
class JsonException(message: String) : Exception(message)

object MiniJson {
    fun parse(text: String): Any? {
        val p = Parser(text)
        p.skipSpace()
        val value = p.value()
        p.skipSpace()
        if (!p.atEnd()) throw JsonException("余分な文字があります (位置 ${p.pos})")
        return value
    }

    fun parseObject(text: String): Map<String, Any?> {
        @Suppress("UNCHECKED_CAST")
        return parse(text) as? Map<String, Any?> ?: throw JsonException("オブジェクトではありません")
    }

    fun stringify(value: Any?): String {
        val sb = StringBuilder()
        write(sb, value)
        return sb.toString()
    }

    private fun write(sb: StringBuilder, value: Any?) {
        when (value) {
            null -> sb.append("null")
            is String -> writeString(sb, value)
            is Boolean -> sb.append(if (value) "true" else "false")
            is Int, is Long -> sb.append(value.toString())
            is Number -> {
                val d = value.toDouble()
                if (d.isNaN() || d.isInfinite()) sb.append("null")
                else if (d == Math.rint(d) && Math.abs(d) < 1e15) sb.append(d.toLong().toString())
                else sb.append(d.toString())
            }
            is Map<*, *> -> {
                sb.append('{')
                var first = true
                for ((k, v) in value) {
                    if (!first) sb.append(',')
                    first = false
                    writeString(sb, k.toString())
                    sb.append(':')
                    write(sb, v)
                }
                sb.append('}')
            }
            is Iterable<*> -> {
                sb.append('[')
                var first = true
                for (v in value) {
                    if (!first) sb.append(',')
                    first = false
                    write(sb, v)
                }
                sb.append(']')
            }
            else -> writeString(sb, value.toString())
        }
    }

    private fun writeString(sb: StringBuilder, s: String) {
        sb.append('"')
        for (ch in s) {
            when (ch) {
                '"' -> sb.append("\\\"")
                '\\' -> sb.append("\\\\")
                '\n' -> sb.append("\\n")
                '\r' -> sb.append("\\r")
                '\t' -> sb.append("\\t")
                else -> if (ch < ' ') sb.append(String.format("\\u%04x", ch.code)) else sb.append(ch)
            }
        }
        sb.append('"')
    }

    private class Parser(private val s: String) {
        var pos = 0
        private var depth = 0

        fun atEnd() = pos >= s.length

        fun skipSpace() {
            while (pos < s.length && (s[pos] == ' ' || s[pos] == '\n' || s[pos] == '\r' || s[pos] == '\t')) pos++
        }

        fun value(): Any? {
            if (atEnd()) throw JsonException("値がありません")
            return when (val ch = s[pos]) {
                '{' -> obj()
                '[' -> arr()
                '"' -> str()
                't' -> literal("true", true)
                'f' -> literal("false", false)
                'n' -> literal("null", null)
                else -> if (ch == '-' || ch in '0'..'9') num() else throw JsonException("予期しない文字 '$ch' (位置 $pos)")
            }
        }

        private fun literal(word: String, value: Any?): Any? {
            if (!s.startsWith(word, pos)) throw JsonException("予期しない語 (位置 $pos)")
            pos += word.length
            return value
        }

        private fun num(): Double {
            val start = pos
            while (pos < s.length && (s[pos] in '0'..'9' || s[pos] in "+-.eE")) pos++
            return s.substring(start, pos).toDoubleOrNull() ?: throw JsonException("数値を読めません (位置 $start)")
        }

        private fun str(): String {
            pos++ // 開始の "
            val sb = StringBuilder()
            while (true) {
                if (atEnd()) throw JsonException("文字列が閉じていません")
                val ch = s[pos++]
                when (ch) {
                    '"' -> return sb.toString()
                    '\\' -> {
                        if (atEnd()) throw JsonException("文字列が閉じていません")
                        when (val e = s[pos++]) {
                            '"' -> sb.append('"')
                            '\\' -> sb.append('\\')
                            '/' -> sb.append('/')
                            'b' -> sb.append('\b')
                            'f' -> sb.append('\u000c')
                            'n' -> sb.append('\n')
                            'r' -> sb.append('\r')
                            't' -> sb.append('\t')
                            'u' -> {
                                if (pos + 4 > s.length) throw JsonException("\\u の後が足りません")
                                val code = s.substring(pos, pos + 4).toIntOrNull(16) ?: throw JsonException("\\u を読めません")
                                sb.append(code.toChar())
                                pos += 4
                            }
                            else -> throw JsonException("未知のエスケープ \\$e")
                        }
                    }
                    else -> sb.append(ch)
                }
            }
        }

        private fun enter() {
            if (++depth > 64) throw JsonException("入れ子が深すぎます")
        }

        private fun obj(): Map<String, Any?> {
            enter()
            pos++
            val out = LinkedHashMap<String, Any?>()
            skipSpace()
            if (!atEnd() && s[pos] == '}') { pos++; depth--; return out }
            while (true) {
                skipSpace()
                if (atEnd() || s[pos] != '"') throw JsonException("キーがありません (位置 $pos)")
                val key = str()
                skipSpace()
                if (atEnd() || s[pos] != ':') throw JsonException(": がありません (位置 $pos)")
                pos++
                skipSpace()
                out[key] = value()
                skipSpace()
                if (atEnd()) throw JsonException("オブジェクトが閉じていません")
                when (s[pos++]) {
                    ',' -> continue
                    '}' -> { depth--; return out }
                    else -> throw JsonException(", か } が必要です (位置 ${pos - 1})")
                }
            }
        }

        private fun arr(): List<Any?> {
            enter()
            pos++
            val out = ArrayList<Any?>()
            skipSpace()
            if (!atEnd() && s[pos] == ']') { pos++; depth--; return out }
            while (true) {
                skipSpace()
                out.add(value())
                skipSpace()
                if (atEnd()) throw JsonException("配列が閉じていません")
                when (s[pos++]) {
                    ',' -> continue
                    ']' -> { depth--; return out }
                    else -> throw JsonException(", か ] が必要です (位置 ${pos - 1})")
                }
            }
        }
    }
}
