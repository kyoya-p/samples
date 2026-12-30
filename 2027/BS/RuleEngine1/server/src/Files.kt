// 🤖 AI 生成: ファイルの読み書き (Kotlin/Native)
@file:OptIn(ExperimentalForeignApi::class)

import kotlinx.cinterop.ExperimentalForeignApi
import kotlinx.cinterop.addressOf
import kotlinx.cinterop.pointed
import kotlinx.cinterop.toKString
import kotlinx.cinterop.usePinned
import platform.posix.SEEK_END
import platform.posix.SEEK_SET
import platform.posix.closedir
import platform.posix.fclose
import platform.posix.fopen
import platform.posix.fread
import platform.posix.fseek
import platform.posix.ftell
import platform.posix.fwrite
import platform.posix.opendir
import platform.posix.readdir

fun readFileBytes(path: String): ByteArray? {
    val f = fopen(path, "rb") ?: return null
    try {
        fseek(f, 0, SEEK_END)
        val size = ftell(f)
        if (size < 0) return null
        fseek(f, 0, SEEK_SET)
        val data = ByteArray(size)
        if (size == 0) return data
        var off = 0
        data.usePinned { p ->
            while (off < size) {
                val n = fread(p.addressOf(off), 1u, (size - off).toULong(), f).toInt()
                if (n <= 0) break
                off += n
            }
        }
        return if (off == size) data else null
    } finally {
        fclose(f)
    }
}

fun readTextFile(path: String): String? {
    val bytes = readFileBytes(path) ?: return null
    val text = bytes.decodeToString()
    return if (text.startsWith("\uFEFF")) text.substring(1) else text
}

fun writeFileBytes(path: String, bytes: ByteArray): Boolean {
    val f = fopen(path, "wb") ?: return false
    try {
        if (bytes.isEmpty()) return true
        val n = bytes.usePinned { fwrite(it.addressOf(0), 1u, bytes.size.toULong(), f) }
        return n.toInt() == bytes.size
    } finally {
        fclose(f)
    }
}

fun listDir(path: String): List<String> {
    val d = opendir(path) ?: return emptyList()
    val out = ArrayList<String>()
    try {
        while (true) {
            val e = readdir(d) ?: break
            out.add(e.pointed.d_name.toKString())
        }
    } finally {
        closedir(d)
    }
    return out.sorted()
}
