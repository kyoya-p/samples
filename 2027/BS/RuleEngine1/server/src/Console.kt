// 🤖 AI 生成: 文字の出力 (コンソールでの文字化けを避ける)
@file:OptIn(ExperimentalForeignApi::class)

import kotlinx.cinterop.ExperimentalForeignApi
import kotlinx.cinterop.UIntVar
import kotlinx.cinterop.addressOf
import kotlinx.cinterop.alloc
import kotlinx.cinterop.memScoped
import kotlinx.cinterop.ptr
import kotlinx.cinterop.usePinned
import kotlinx.cinterop.wcstr
import platform.posix.fwrite
import platform.posix.stdout
import platform.windows.GetConsoleMode
import platform.windows.GetStdHandle
import platform.windows.STD_OUTPUT_HANDLE
import platform.windows.WriteConsoleW

/**
 * 1 行出力する。
 * 出力先がコンソールなら UTF-16 で直接書く (コンソールの文字コードの設定に依らず表示できる)。
 * ファイルやパイプなら UTF-8 で書く。
 */
fun say(line: String) {
    val text = line + "\n"
    val shown = memScoped {
        val handle = GetStdHandle(STD_OUTPUT_HANDLE)
        val mode = alloc<UIntVar>()
        if (handle == null || GetConsoleMode(handle, mode.ptr) == 0) {
            false
        } else {
            val written = alloc<UIntVar>()
            WriteConsoleW(handle, text.wcstr.getPointer(this), text.length.toUInt(), written.ptr, null) != 0
        }
    }
    if (shown) return
    val bytes = text.encodeToByteArray()
    bytes.usePinned { fwrite(it.addressOf(0), 1u, bytes.size.toULong(), stdout) }
}
