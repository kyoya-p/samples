// 🤖 AI 生成: ソケット (Winsock) の薄い包み
//
// エラーコード (WSAGetLastError) は使わない。「読めるものが無い / 今は送れない」と「失敗」の区別は、select の結果と
// 届いているバイト数 (available) で行う (Server.kt の receive / flush)。
// 理由 (2026-12-30 に確認): Kotlin/Native (mingwX64) では、呼び出しの直後に読んだ WSAGetLastError が 0 になっていることがある。
//   データの届いていない非ブロッキングのソケットに recv を 200 万回 (戻り値はすべて -1): 直後の値が 10035 (WSAEWOULDBLOCK) でなく
//   0 だったのは、メモリを確保しない繰り返しで 9 回と 7 回、毎回メモリを確保する繰り返しで 920 回。
//   以前はこの値で区別していたため、要求を受け取った接続を「失敗」と見なして応答せずに閉じることがあった (要求 28000 回のうち 1 回)
@file:OptIn(ExperimentalForeignApi::class)

import kotlinx.cinterop.ExperimentalForeignApi
import kotlinx.cinterop.UIntVar
import kotlinx.cinterop.addressOf
import kotlinx.cinterop.alloc
import kotlinx.cinterop.convert
import kotlinx.cinterop.get
import kotlinx.cinterop.memScoped
import kotlinx.cinterop.ptr
import kotlinx.cinterop.reinterpret
import kotlinx.cinterop.set
import kotlinx.cinterop.sizeOf
import kotlinx.cinterop.usePinned
import kotlinx.cinterop.value
import platform.posix.AF_INET
import platform.posix.INVALID_SOCKET
import platform.posix.IPPROTO_TCP
import platform.posix.SOCK_STREAM
import platform.posix.SOMAXCONN
import platform.posix.WSADATA
import platform.posix.WSAStartup
import platform.posix.accept
import platform.posix.bind
import platform.posix.closesocket
import platform.posix.fd_set
import platform.posix.listen
import platform.posix.recv
import platform.posix.send
import platform.posix.sockaddr_in
import platform.posix.socket
import platform.posix.timeval

/** 同時に扱える接続数の上限 (Winsock の select は 1 回に 64 個まで。待ち受け用の 1 個を除く) */
const val MAX_CONNECTIONS = 60

/** ioctlsocket の命令 FIONREAD (winsock2.h の _IOR('f', 127, u_long) の値) */
private const val FIONREAD_COMMAND = 0x4004667F

object Net {
    fun init(): Boolean = memScoped {
        val data = alloc<WSADATA>()
        WSAStartup(0x0202u, data.ptr) == 0
    }

    private fun setNonBlocking(sock: ULong) = memScoped {
        val on = alloc<UIntVar>()
        on.value = 1u
        platform.windows.ioctlsocket(sock, platform.windows.FIONBIO.convert(), on.ptr)
    }

    /** 127.0.0.1 の port で待ち受ける。失敗なら null */
    fun listenLocal(port: Int): ULong? = memScoped {
        val sock = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP)
        if (sock == INVALID_SOCKET) return@memScoped null
        setNonBlocking(sock)
        val addr = alloc<sockaddr_in>()
        addr.sin_family = AF_INET.convert()
        addr.sin_port = (((port and 0xff) shl 8) or ((port shr 8) and 0xff)).toUShort()
        addr.sin_addr.S_un.S_addr = 0x0100007Fu
        if (bind(sock, addr.ptr.reinterpret(), sizeOf<sockaddr_in>().convert()) != 0 || listen(sock, SOMAXCONN) != 0) {
            closesocket(sock)
            return@memScoped null
        }
        sock
    }

    fun acceptOne(server: ULong): ULong? {
        val sock = accept(server, null, null)
        if (sock == INVALID_SOCKET) return null
        setNonBlocking(sock)
        return sock
    }

    fun close(sock: ULong) {
        closesocket(sock)
    }

    /** 今すぐ読めるバイト数 (ioctlsocket の FIONREAD)。失敗なら -1 */
    fun available(sock: ULong): Int = memScoped {
        val n = alloc<UIntVar>()
        n.value = 0u
        if (platform.windows.ioctlsocket(sock, FIONREAD_COMMAND.convert(), n.ptr) != 0) -1 else n.value.toInt()
    }

    /** 受信したバイト数。0 は相手が閉じた。負の数は「読めるものが無い」か失敗 (どちらかは区別しない。上の注記) */
    fun receive(sock: ULong, buf: ByteArray): Int =
        buf.usePinned { recv(sock, it.addressOf(0), buf.size, 0) }

    /** 送ったバイト数。負の数は「今は送れない」か失敗 (どちらかは区別しない。上の注記) */
    fun sendSome(sock: ULong, bytes: ByteArray, offset: Int): Int =
        bytes.usePinned { send(sock, it.addressOf(offset), bytes.size - offset, 0) }

    /** 読める・書けるようになったソケットを待つ。戻り値は (読めるもの, 書けるもの)。失敗なら null */
    fun select(read: List<ULong>, write: List<ULong>, timeoutMs: Int): Pair<Set<ULong>, Set<ULong>>? = memScoped {
        val rs = alloc<fd_set>()
        val ws = alloc<fd_set>()
        rs.fd_count = 0u
        ws.fd_count = 0u
        for (s in read) {
            if (rs.fd_count < 64u) {
                rs.fd_array[rs.fd_count.toInt()] = s
                rs.fd_count++
            }
        }
        for (s in write) {
            if (ws.fd_count < 64u) {
                ws.fd_array[ws.fd_count.toInt()] = s
                ws.fd_count++
            }
        }
        val tv = alloc<timeval>()
        tv.tv_sec = timeoutMs / 1000
        tv.tv_usec = (timeoutMs % 1000) * 1000
        val n = platform.windows.select(0, rs.ptr, if (write.isEmpty()) null else ws.ptr, null, tv.ptr)
        if (n < 0) return@memScoped null
        val readable = HashSet<ULong>()
        val writable = HashSet<ULong>()
        if (n > 0) {
            for (i in 0 until rs.fd_count.toInt()) readable.add(rs.fd_array[i])
            if (write.isNotEmpty()) for (i in 0 until ws.fd_count.toInt()) writable.add(ws.fd_array[i])
        }
        Pair(readable, writable)
    }
}
