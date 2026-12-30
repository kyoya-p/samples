// 🤖 AI 生成: 依存ライブラリなしの JSON 読み書き
package engine

class JsonError(message: String) : Exception(message)

/**
 * JSON と Kotlin の値の対応:
 * null / Boolean / Long (整数) / Double (小数・64 bit を超える整数) / String / List<Any?> / Map<String, Any?>
 */
object Json {
    fun parse(text: String): Any? {
        val p = Parser(text)
        p.ws()
        val v = p.value()
        p.ws()
        if (p.i != text.length) p.fail("余分な文字がある")
        return v
    }

    fun stringify(v: Any?): String {
        val sb = StringBuilder()
        write(v, sb)
        return sb.toString()
    }

    fun write(v: Any?, sb: StringBuilder) {
        when (v) {
            null -> sb.append("null")
            is Boolean -> sb.append(if (v) "true" else "false")
            is Long -> sb.append(v)
            is Int -> sb.append(v)
            is Double -> sb.append(if (v.isNaN() || v.isInfinite()) "null" else v.toString())
            is String -> quote(v, sb)
            is List<*> -> {
                sb.append('[')
                var first = true
                for (x in v) {
                    if (!first) sb.append(',')
                    first = false
                    write(x, sb)
                }
                sb.append(']')
            }
            is Map<*, *> -> {
                sb.append('{')
                var first = true
                for ((k, x) in v) {
                    if (!first) sb.append(',')
                    first = false
                    quote(k.toString(), sb)
                    sb.append(':')
                    write(x, sb)
                }
                sb.append('}')
            }
            else -> throw JsonError("JSON にできない型")
        }
    }

    fun quote(s: String, sb: StringBuilder) {
        sb.append('"')
        for (c in s) {
            when {
                c == '"' -> sb.append("\\\"")
                c == '\\' -> sb.append("\\\\")
                c == '\n' -> sb.append("\\n")
                c == '\r' -> sb.append("\\r")
                c == '\t' -> sb.append("\\t")
                c < ' ' -> {
                    sb.append("\\u")
                    sb.append(c.code.toString(16).padStart(4, '0'))
                }
                else -> sb.append(c)
            }
        }
        sb.append('"')
    }

    private class Parser(val s: String) {
        var i = 0

        fun fail(m: String): Nothing = throw JsonError("JSON: $m (位置 $i)")

        fun ws() {
            while (i < s.length) {
                val c = s[i]
                if (c == ' ' || c == '\n' || c == '\r' || c == '\t') i++ else break
            }
        }

        fun value(): Any? {
            if (i >= s.length) fail("途中で終わっている")
            val c = s[i]
            return when {
                c == '{' -> obj()
                c == '[' -> arr()
                c == '"' -> str()
                c == 't' -> lit("true", true)
                c == 'f' -> lit("false", false)
                c == 'n' -> lit("null", null)
                c == '-' || (c in '0'..'9') -> num()
                else -> fail("想定外の文字 '$c'")
            }
        }

        fun lit(word: String, v: Any?): Any? {
            if (!s.startsWith(word, i)) fail("想定外の語")
            i += word.length
            return v
        }

        fun digits() {
            while (i < s.length && s[i] in '0'..'9') i++
        }

        fun num(): Any {
            val st = i
            if (s[i] == '-') i++
            digits()
            var isInt = true
            if (i < s.length && s[i] == '.') {
                isInt = false
                i++
                digits()
            }
            if (i < s.length && (s[i] == 'e' || s[i] == 'E')) {
                isInt = false
                i++
                if (i < s.length && (s[i] == '+' || s[i] == '-')) i++
                digits()
            }
            val t = s.substring(st, i)
            if (isInt) {
                val l = t.toLongOrNull()
                if (l != null) return l
            }
            return t.toDoubleOrNull() ?: fail("数値の形式が違う")
        }

        fun hex4(): Int {
            if (i + 4 > s.length) fail("\\u の形式が違う")
            var code = 0
            for (k in 0 until 4) {
                val c = s[i + k]
                val d = when (c) {
                    in '0'..'9' -> c - '0'
                    in 'a'..'f' -> c - 'a' + 10
                    in 'A'..'F' -> c - 'A' + 10
                    else -> fail("\\u の形式が違う")
                }
                code = code * 16 + d
            }
            i += 4
            return code
        }

        fun str(): String {
            i++
            val sb = StringBuilder()
            while (true) {
                if (i >= s.length) fail("文字列が閉じていない")
                val c = s[i++]
                when (c) {
                    '"' -> return sb.toString()
                    '\\' -> {
                        if (i >= s.length) fail("エスケープの形式が違う")
                        when (val e = s[i++]) {
                            '"' -> sb.append('"')
                            '\\' -> sb.append('\\')
                            '/' -> sb.append('/')
                            'b' -> sb.append('\b')
                            'f' -> sb.append('\u000C')
                            'n' -> sb.append('\n')
                            'r' -> sb.append('\r')
                            't' -> sb.append('\t')
                            'u' -> sb.append(hex4().toChar())
                            else -> fail("エスケープの形式が違う \\$e")
                        }
                    }
                    else -> sb.append(c)
                }
            }
        }

        fun arr(): List<Any?> {
            i++
            val out = ArrayList<Any?>()
            ws()
            if (i < s.length && s[i] == ']') {
                i++
                return out
            }
            while (true) {
                ws()
                out.add(value())
                ws()
                if (i >= s.length) fail("配列が閉じていない")
                val c = s[i++]
                if (c == ']') return out
                if (c != ',') fail(", か ] が必要")
            }
        }

        fun obj(): Map<String, Any?> {
            i++
            val out = LinkedHashMap<String, Any?>()
            ws()
            if (i < s.length && s[i] == '}') {
                i++
                return out
            }
            while (true) {
                ws()
                if (i >= s.length || s[i] != '"') fail("キーが必要")
                val k = str()
                ws()
                if (i >= s.length || s[i] != ':') fail(": が必要")
                i++
                ws()
                out[k] = value()
                ws()
                if (i >= s.length) fail("オブジェクトが閉じていない")
                val c = s[i++]
                if (c == '}') return out
                if (c != ',') fail(", か } が必要")
            }
        }
    }
}
