import kotlinx.cinterop.*
import platform.posix.*

@OptIn(ExperimentalForeignApi::class)
actual fun platformInitNetwork(): Boolean = memScoped {
    val wsaData = alloc<WSADATA>()
    if (WSAStartup(0x0202u, wsaData.ptr) != 0) {
        println("WSAStartup failed")
        return@memScoped false
    }
    true
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformCleanupNetwork() {
    WSACleanup()
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformCreateListenSocket(port: Int): SocketHandle? = memScoped {
    val serverSocket = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP)
    if (serverSocket == INVALID_SOCKET) {
        println("Socket creation failed")
        return@memScoped null
    }
    val nonBlocking = alloc<UIntVar>(); nonBlocking.value = 1u
    platform.windows.ioctlsocket(serverSocket, platform.windows.FIONBIO.convert(), nonBlocking.ptr)
    val serverAddr = alloc<sockaddr_in>()
    serverAddr.sin_family = AF_INET.convert()
    serverAddr.sin_port = htons(port.toShort()).toUShort()
    serverAddr.sin_addr.S_un.S_addr = INADDR_ANY
    var bindOk = false
    for (retry in 0 until 120) {
        if (bind(serverSocket, serverAddr.ptr.reinterpret(), sizeOf<sockaddr_in>().convert()) == 0) {
            bindOk = true; break
        }
        platform.windows.Sleep(500u)
    }
    if (!bindOk) {
        println("Bind failed on port $port")
        closesocket(serverSocket)
        return@memScoped null
    }
    if (listen(serverSocket, SOMAXCONN) != 0) {
        println("Listen failed")
        closesocket(serverSocket)
        return@memScoped null
    }
    SocketHandle(serverSocket.toLong())
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformAcceptNonBlocking(serverSock: SocketHandle): SocketHandle? = memScoped {
    val newSock = accept(serverSock.fd.convert(), null, null)
    if (newSock == INVALID_SOCKET) return@memScoped null
    val nonBlocking = alloc<UIntVar>(); nonBlocking.value = 1u
    platform.windows.ioctlsocket(newSock, platform.windows.FIONBIO.convert(), nonBlocking.ptr)
    SocketHandle(newSock.toLong())
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformCloseSocket(sock: SocketHandle) {
    closesocket(sock.fd.convert())
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformSleepMs(ms: Int) {
    platform.windows.Sleep(ms.toUInt())
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformWaitReadable(sock: SocketHandle, ms: Int): Boolean = memScoped {
    val fds = alloc<fd_set>()
    fds.fd_count = 1u
    fds.fd_array[0] = sock.fd.convert()
    val tv = alloc<timeval>()
    tv.tv_sec = ms / 1000
    tv.tv_usec = (ms % 1000) * 1000
    platform.windows.select(0, fds.ptr, null, null, tv.ptr) > 0
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformSelectReadable(
    serverSock: SocketHandle,
    clientSockets: List<SocketHandle>,
    timeoutMs: Int
): Set<SocketHandle>? = memScoped {
    val readFds = alloc<fd_set>()
    val tv = alloc<timeval>()
    readFds.fd_count = 0u
    readFds.fd_array[readFds.fd_count.toInt()] = serverSock.fd.convert()
    readFds.fd_count++
    for (cs in clientSockets) {
        if (readFds.fd_count.toInt() < 64) {
            readFds.fd_array[readFds.fd_count.toInt()] = cs.fd.convert()
            readFds.fd_count++
        }
    }
    tv.tv_sec = timeoutMs / 1000
    tv.tv_usec = (timeoutMs % 1000) * 1000
    val sel = platform.windows.select(0, readFds.ptr, null, null, tv.ptr)
    if (sel < 0) return@memScoped null
    if (sel == 0) return@memScoped emptySet()
    val ready = mutableSetOf<SocketHandle>()
    for (i in 0 until readFds.fd_count.toInt()) {
        ready.add(SocketHandle(readFds.fd_array[i].toLong()))
    }
    ready
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformRecvNonBlocking(sock: SocketHandle, buf: CArrayPointer<ByteVar>, len: Int): Int {
    val n = recv(sock.fd.convert(), buf, len.convert(), 0)
    if (n >= 0) return n
    return if (WSAGetLastError() == WSAEWOULDBLOCK) -1 else -2
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformSendNonBlocking(sock: SocketHandle, bytes: ByteArray, offset: Int, len: Int): Int {
    bytes.usePinned { p ->
        val n = send(sock.fd.convert(), p.addressOf(offset), len, 0)
        if (n >= 0) return n
        return if (WSAGetLastError() == WSAEWOULDBLOCK) -1 else -2
    }
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformDisableStdoutBuffering() {
    platform.posix.setvbuf(platform.posix.stdout, null, platform.posix._IONBF, 0u)
    platform.posix.setvbuf(platform.posix.stderr, null, platform.posix._IONBF, 0u)
}
