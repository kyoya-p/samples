import kotlinx.cinterop.ByteVar
import kotlinx.cinterop.CArrayPointer
import kotlinx.cinterop.ExperimentalForeignApi

/** Cross-platform socket descriptor wrapper (WinSock SOCKET / POSIX fd) */
data class SocketHandle(val fd: Long)

expect fun platformInitNetwork(): Boolean
expect fun platformCleanupNetwork()
expect fun platformCreateListenSocket(port: Int): SocketHandle?
expect fun platformAcceptNonBlocking(serverSock: SocketHandle): SocketHandle?
expect fun platformCloseSocket(sock: SocketHandle)
expect fun platformSleepMs(ms: Int)
expect fun platformWaitReadable(sock: SocketHandle, ms: Int): Boolean
expect fun platformSelectReadable(serverSock: SocketHandle, clientSockets: List<SocketHandle>, timeoutMs: Int): Set<SocketHandle>?

@OptIn(ExperimentalForeignApi::class)
expect fun platformRecvNonBlocking(sock: SocketHandle, buf: CArrayPointer<ByteVar>, len: Int): Int

expect fun platformSendNonBlocking(sock: SocketHandle, bytes: ByteArray, offset: Int, len: Int): Int
expect fun platformDisableStdoutBuffering()
