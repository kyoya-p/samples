import kotlinx.cinterop.*
import platform.posix.*

@OptIn(ExperimentalForeignApi::class)
actual fun platformInitNetwork(): Boolean {
    signal(SIGPIPE, SIG_IGN)
    return true
}

actual fun platformCleanupNetwork() {
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformCreateListenSocket(port: Int): SocketHandle? = memScoped {
    val fd = socket(AF_INET, SOCK_STREAM, 0)
    if (fd < 0) {
        println("Socket creation failed (errno=$errno)")
        return@memScoped null
    }
    val yes = alloc<IntVar>(); yes.value = 1
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, yes.ptr, sizeOf<IntVar>().convert())
    val flags = fcntl(fd, F_GETFL, 0)
    if (flags >= 0) fcntl(fd, F_SETFL, flags or O_NONBLOCK)

    val serverAddr = alloc<sockaddr_in>()
    memset(serverAddr.ptr, 0, sizeOf<sockaddr_in>().convert())
    serverAddr.sin_family = AF_INET.convert()
    serverAddr.sin_port = (((port and 0xFF) shl 8) or ((port ushr 8) and 0xFF)).toUShort()
    serverAddr.sin_addr.s_addr = 0u

    var bindOk = false
    for (retry in 0 until 120) {
        if (bind(fd, serverAddr.ptr.reinterpret(), sizeOf<sockaddr_in>().convert()) == 0) {
            bindOk = true; break
        }
        usleep(500_000u)
    }
    if (!bindOk) {
        println("Bind failed on port $port (errno=$errno)")
        close(fd)
        return@memScoped null
    }
    if (listen(fd, SOMAXCONN) != 0) {
        println("Listen failed (errno=$errno)")
        close(fd)
        return@memScoped null
    }
    SocketHandle(fd.toLong())
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformAcceptNonBlocking(serverSock: SocketHandle): SocketHandle? {
    val fd = accept(serverSock.fd.toInt(), null, null)
    if (fd < 0) return null
    val flags = fcntl(fd, F_GETFL, 0)
    if (flags >= 0) fcntl(fd, F_SETFL, flags or O_NONBLOCK)
    return SocketHandle(fd.toLong())
}

actual fun platformCloseSocket(sock: SocketHandle) {
    close(sock.fd.toInt())
}

actual fun platformSleepMs(ms: Int) {
    usleep((ms * 1000).toUInt())
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformWaitReadable(sock: SocketHandle, ms: Int): Boolean = memScoped {
    val pfd = alloc<pollfd>()
    pfd.fd = sock.fd.toInt()
    pfd.events = POLLIN.convert()
    pfd.revents = 0
    val r = poll(pfd.ptr, 1u, ms)
    r > 0 && (pfd.revents.toInt() and (POLLIN or POLLHUP or POLLERR)) != 0
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformSelectReadable(
    serverSock: SocketHandle,
    clientSockets: List<SocketHandle>,
    timeoutMs: Int
): Set<SocketHandle>? = memScoped {
    val count = 1 + clientSockets.size
    val pfds = allocArray<pollfd>(count)
    pfds[0].fd = serverSock.fd.toInt()
    pfds[0].events = POLLIN.convert()
    pfds[0].revents = 0
    for (i in clientSockets.indices) {
        pfds[i + 1].fd = clientSockets[i].fd.toInt()
        pfds[i + 1].events = POLLIN.convert()
        pfds[i + 1].revents = 0
    }
    val sel = poll(pfds, count.convert(), timeoutMs)
    if (sel < 0) return@memScoped null
    if (sel == 0) return@memScoped emptySet()
    val ready = mutableSetOf<SocketHandle>()
    val mask = POLLIN or POLLHUP or POLLERR
    for (i in 0 until count) {
        if ((pfds[i].revents.toInt() and mask) != 0) {
            ready.add(SocketHandle(pfds[i].fd.toLong()))
        }
    }
    ready
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformRecvNonBlocking(sock: SocketHandle, buf: CArrayPointer<ByteVar>, len: Int): Int {
    val n = recv(sock.fd.toInt(), buf, len.convert(), 0).toInt()
    if (n >= 0) return n
    return if (errno == EAGAIN || errno == EWOULDBLOCK) -1 else -2
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformSendNonBlocking(sock: SocketHandle, bytes: ByteArray, offset: Int, len: Int): Int {
    bytes.usePinned { p ->
        val n = send(sock.fd.toInt(), p.addressOf(offset), len.convert(), MSG_NOSIGNAL.convert()).toInt()
        if (n >= 0) return n
        return if (errno == EAGAIN || errno == EWOULDBLOCK) -1 else -2
    }
}

@OptIn(ExperimentalForeignApi::class)
actual fun platformDisableStdoutBuffering() {
    setvbuf(stdout, null, _IONBF, 0u)
    setvbuf(stderr, null, _IONBF, 0u)
}
