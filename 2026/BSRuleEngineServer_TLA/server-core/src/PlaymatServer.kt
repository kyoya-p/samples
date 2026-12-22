// AI: クロスプラットフォーム (mingwX64 / linuxX64) 共通 HTTP/SSE サーバー本体
import bstools.model.*
import bstools.tla.TlaChoiceEngine
import kotlinx.cinterop.*
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import platform.posix.*

/**
 * AI: BS Rule Engine Server (playmat2.html + TLA+ 選択肢列挙専用)
 *   server [--port 8090] [--java <path>] [--tla-jar <path>] [--tla-spec <dir>]
 */

val jsonFormat = Json { prettyPrint = true; ignoreUnknownKeys = true; encodeDefaults = true }
val compactJson = Json { prettyPrint = false; ignoreUnknownKeys = true; encodeDefaults = true }
val laxJson = Json { prettyPrint = false; ignoreUnknownKeys = true; isLenient = true; encodeDefaults = true }

/**
 * HTTPリクエストをヘッダ終端と Content-Length 分まで読み切る。
 * ノンブロッキングソケットでは、ブラウザがヘッダと本文を別々のパケットで送ると途中で
 * EAGAIN/WSAEWOULDBLOCK になるため、そこで打ち切らず残りが届くまで待つ (最大2秒)。
 */
@OptIn(ExperimentalForeignApi::class)
fun readHttpRequest(sock: SocketHandle, buffer: CArrayPointer<ByteVar>, bufSize: Int): String? {
    var acc = ByteArray(0)
    var waits = 0
    while (true) {
        val n = platformRecvNonBlocking(sock, buffer, bufSize - 1)
        if (n == 0) break // 相手が切断
        if (n == -1) {
            if (waits >= 20) break
            waits++
            platformWaitReadable(sock, 100)
            continue
        }
        if (n < 0) break
        acc += ByteArray(n) { buffer[it] }
        val headerEnd = indexOfHeaderEnd(acc)
        if (headerEnd < 0) continue
        val header = acc.copyOfRange(0, headerEnd).decodeToString()
        val contentLength = header.lines()
            .firstOrNull { it.startsWith("Content-Length:", ignoreCase = true) }
            ?.substringAfter(":")?.trim()?.toIntOrNull() ?: 0
        if (acc.size - (headerEnd + 4) >= contentLength) break
    }
    return if (acc.isEmpty()) null else acc.decodeToString()
}

/** 全バイトを送り切る。送信バッファが一杯なら少し待って続きを送る (最大約5秒) */
fun sendAll(sock: SocketHandle, bytes: ByteArray): Boolean {
    var off = 0
    var waits = 0
    while (off < bytes.size) {
        val n = platformSendNonBlocking(sock, bytes, off, bytes.size - off)
        if (n > 0) { off += n; continue }
        if (n == -1 && waits < 500) {
            waits++
            platformSleepMs(10)
            continue
        }
        return false
    }
    return true
}

fun indexOfHeaderEnd(data: ByteArray): Int {
    for (i in 0..data.size - 4) {
        if (data[i] == 13.toByte() && data[i + 1] == 10.toByte() && data[i + 2] == 13.toByte() && data[i + 3] == 10.toByte()) return i
    }
    return -1
}

/** AI: BSCard_*.tla を毎回再読込し、全カードカタログと対応状況を動的に返す (サーバー再起動不要で新規 .tla 反映) */
private fun buildCardCatalog(): List<CardCatalogEntryDto> {
    val tlaMap = CardLoader.tlaCardMap(refresh = true)
    return CardLoader.allCards().values
        .sortedBy { it.cardNo }
        .map { c ->
            val hasTla = c.cardNo in tlaMap
            CardCatalogEntryDto(
                card_no = c.cardNo,
                name = c.name,
                cost = c.cost,
                category = c.category.name,
                systems = c.systems,
                supported = hasTla || c.effect.isBlank()
            )
        }
}

@OptIn(ExperimentalForeignApi::class)
fun runPlaymatServer(port: Int) {
    if (!platformInitNetwork()) return
    val serverSocket = platformCreateListenSocket(port)
    if (serverSocket == null) {
        platformCleanupNetwork()
        return
    }

    println("=== BS Rule Engine Server: http://localhost:$port/ ===")

    memScoped {
        val sessions = mutableMapOf<String, GameSession>()
        fun session(id: String) = sessions.getOrPut(id) { GameSession(id) }
        val clientSockets = mutableListOf<SocketHandle>()
        val bufSize = 65536
        val buffer = allocArray<ByteVar>(bufSize)

        /** そのセッションを見ているタブ (SSE) だけに最新の盤面を送る */
        fun broadcast(s: GameSession) {
            val payloads = mutableMapOf<Int, ByteArray>()
            val dead = mutableListOf<SocketHandle>()
            for ((sock, viewer) in s.subscribers) {
                val bytes = payloads.getOrPut(viewer) { "data: ${compactJson.encodeToString(s.dto(viewer))}\n\n".encodeToByteArray() }
                if (!sendAll(sock, bytes)) dead.add(sock)
            }
            for (d in dead) { s.subscribers.remove(d); clientSockets.remove(d); platformCloseSocket(d) }
        }
        fun isSubscriber(sock: SocketHandle) = sessions.values.any { it.subscribers.containsKey(sock) }

        while (true) {
            try {
                val readySet = platformSelectReadable(serverSocket, clientSockets, 10)
                if (readySet == null) {
                    platformSleepMs(10)
                    continue
                }
                if (readySet.isEmpty()) continue

                if (serverSocket in readySet) {
                    val newSock = platformAcceptNonBlocking(serverSocket)
                    if (newSock != null) {
                        clientSockets.add(newSock)
                    }
                }

                for (cs in clientSockets.toList()) {
                    if (isSubscriber(cs) || cs !in readySet) continue
                    try {
                        val requestText = readHttpRequest(cs, buffer, bufSize)
                        if (requestText == null) { clientSockets.remove(cs); platformCloseSocket(cs); continue }

                        val parts = (requestText.lines().firstOrNull() ?: "").split(" ")
                        val method = parts.getOrNull(0) ?: "GET"
                        val path = parts.getOrNull(1) ?: "/"
                        val cleanPath = path.substringBefore("?")
                        val body = requestText.substringAfter("\r\n\r\n", "")
                        var keepAlive = false
                        var responseBody = ""
                        var contentType = "application/json"
                        var statusCode = "200 OK"
                        val viewer = parseViewer(path, requestText)
                        val sid = parseSessionId(path, body)
                        println("[HTTP] $method $cleanPath (sid=$sid)")

                        when {
                            cleanPath == "/" || cleanPath == "/playmat2" || cleanPath == "/playmat2.html" -> { responseBody = loadHtmlFile("playmat2.html"); contentType = "text/html; charset=UTF-8" }
                            cleanPath == "/favicon.ico" -> { statusCode = "204 No Content"; contentType = "" }
                            cleanPath == "/api/events" || cleanPath == "/api/subscribe" -> {
                                keepAlive = true
                                val s = session(sid)
                                val header = "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nCache-Control: no-cache\r\n" +
                                    "Connection: keep-alive\r\nAccess-Control-Allow-Origin: *\r\n\r\n"
                                if (sendAll(cs, header.encodeToByteArray()) &&
                                    sendAll(cs, "data: ${compactJson.encodeToString(s.dto(viewer))}\n\n".encodeToByteArray())
                                ) {
                                    s.subscribers[cs] = viewer
                                    clientSockets.remove(cs)
                                } else {
                                    clientSockets.remove(cs)
                                    platformCloseSocket(cs)
                                }
                            }
                            cleanPath == "/api/state" -> responseBody = jsonFormat.encodeToString(session(sid).dto(viewer))
                            // AI: 機械学習向けの正規化・非公開マスク済み盤面/行動 JSON
                            cleanPath == "/api/ml-state" -> responseBody = compactJson.encodeToString(buildMlStateDto(session(sid).state, sid, parseMlViewer(path)))
                            cleanPath == "/api/act" -> {
                                val s = session(sid)
                                val st = s.state
                                val idx = Regex("\"?index\"?\\s*:\\s*(-?\\d+)").find(body)?.groupValues?.get(1)?.toIntOrNull()
                                val msgs = mutableListOf<String>()
                                when {
                                    st.winner != null -> msgs.add("ℹ️ ゲームは終了しています")
                                    viewer != VIEWER_GOD && viewer != st.choosingPlayerId -> msgs.add("⚠️ いまはプレイヤー${st.choosingPlayerId}の選択中です")
                                    // AI: 解決すべき効果が残っている・ブロック宣言/フラッシュ中は「ステップ終了」を受け付けない
                                    idx == 999 && !PlaymatEval.canSelectStepEndNow(st) -> msgs.add("⚠️ いまはステップ終了を選べません (解決すべき効果があるか、ブロック/フラッシュの選択中です)")
                                    idx == 999 -> {
                                        // AI: listActions は評価キャッシュを使うため TLC の二重実行を防ぐ (END_STEP 込み件数)
                                        val step = replayStepOf(s, null, PlaymatEval.listActions(st).size)
                                        s.beforeChange()
                                        advanceStep(st, msgs); st.visitedPositions.add(positionHash(st))
                                        s.steps.add(step)
                                    }
                                    idx != null -> {
                                        val listed = PlaymatEval.listActions(st)
                                        val a = listed.find { it.index == idx }
                                        if (a == null) msgs.add("⚠️ 選択肢 #$idx は現在の局面では選べません")
                                        else {
                                            val step = replayStepOf(s, a, listed.size)
                                            s.beforeChange()
                                            applyActionAndRecord(st, a, msgs)
                                            s.steps.add(step)
                                        }
                                    }
                                    else -> msgs.add("⚠️ 不正なリクエストです")
                                }
                                responseBody = jsonFormat.encodeToString(s.dto(viewer, msgs))
                                broadcast(s)
                            }
                            cleanPath == "/api/new" || cleanPath == "/api/restart" -> {
                                val s = session(sid)
                                val restart = cleanPath == "/api/restart"
                                val req = if (!restart && body.isNotBlank()) {
                                    runCatching { laxJson.decodeFromString<NewGameRequestDto>(body) }.getOrNull() ?: NewGameRequestDto()
                                } else {
                                    NewGameRequestDto()
                                }
                                val d1 = if (restart) s.deck1 else req.deck1.trim().ifBlank { "deck-kogyo.yaml" }
                                val d2 = if (restart) s.deck2 else req.deck2.trim().ifBlank { "deck-kogyo.yaml" }
                                val d1Name = if (restart) s.deck1Name else req.deck1Name.trim()
                                val d2Name = if (restart) s.deck2Name else req.deck2Name.trim()
                                val seed = if (restart) s.state.seed else (req.seed ?: kotlin.random.Random.nextLong(1, 1_000_000))
                                val format = if (restart) s.state.format else GameFormat.fromString(req.format.ifBlank { "STANDARD" })
                                s.reset(d1, d2, seed, format, d1Name, d2Name)
                                responseBody = jsonFormat.encodeToString(s.dto(viewer))
                                broadcast(s)
                            }
                            cleanPath == "/api/undo" || cleanPath == "/api/redo" -> {
                                val s = session(sid)
                                val ok = if (cleanPath == "/api/undo") s.undo() else s.redo()
                                val msg = if (ok) (if (cleanPath == "/api/undo") "◀ 1手戻しました (自動対戦を停止しました。別の手を検討できます)" else "進む ▶ 1手進めました")
                                          else (if (cleanPath == "/api/undo") "これ以上戻れません" else "これ以上進めません")
                                responseBody = jsonFormat.encodeToString(s.dto(viewer, listOf(msg)))
                                broadcast(s)
                            }
                            cleanPath == "/api/load" -> {
                                val s = session(sid)
                                val jsonInBody = if (body.contains("\"state\"")) body else if (body.startsWith("{") && body.contains("\"turn\"")) body else null
                                val ok = when {
                                    !jsonInBody.isNullOrBlank() -> s.loadBoardFromJson(jsonInBody)
                                    body.isNotBlank() && body.startsWith("{") -> s.loadBoardFromJson(body)
                                    else -> false
                                }
                                if (ok) {
                                    val msg = "📂 盤面を復帰しました (ターン: ${s.state.turn}, ステップ: ${s.state.step.displayName})"
                                    responseBody = jsonFormat.encodeToString(s.dto(viewer, listOf(msg)))
                                    broadcast(s)
                                } else {
                                    statusCode = "400 Bad Request"
                                    // AI: 手で編集した JSON の誤りを直せるよう、パースエラーの内容を返す
                                    val reason = (s.lastLoadError ?: "").replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", " ").replace("\r", " ")
                                    responseBody = """{"status":"error","message":"盤面データの復元に失敗しました: $reason"}"""
                                }
                            }
                            cleanPath == "/api/state-json" -> {
                                val s = session(sid)
                                val dto = SavedBoardDto(
                                    version = 1,
                                    session = s.id,
                                    deck1 = s.deck1,
                                    deck2 = s.deck2,
                                    deck1Name = s.deck1Name,
                                    deck2Name = s.deck2Name,
                                    savedAt = GameSession.timestamp(),
                                    state = s.state
                                )
                                responseBody = jsonFormat.encodeToString(dto)
                            }
                            cleanPath == "/api/cards" -> responseBody = compactJson.encodeToString(buildCardCatalog())
                            cleanPath == "/api/status" -> responseBody = """{"status":"ok","service":"BS Rule Engine Server","sessions":${sessions.size},"subscribers":${sessions.values.sumOf { it.subscribers.size }}}"""
                            else -> { statusCode = "404 Not Found"; responseBody = """{"error":"Not Found"}""" }
                        }

                        if (!keepAlive) {
                            val bodyBytes = responseBody.encodeToByteArray()
                            val header = "HTTP/1.1 $statusCode\r\nContent-Type: $contentType\r\nContent-Length: ${bodyBytes.size}\r\n" +
                                "Cache-Control: no-cache, no-store, must-revalidate\r\nPragma: no-cache\r\n" +
                                "Connection: close\r\nAccess-Control-Allow-Origin: *\r\n\r\n"
                            sendAll(cs, header.encodeToByteArray())
                            if (bodyBytes.isNotEmpty()) sendAll(cs, bodyBytes)
                            clientSockets.remove(cs)
                            platformCloseSocket(cs)
                        }
                    } catch (t: Throwable) {
                        println("⚠️ リクエスト処理エラー: ${t.message}")
                        clientSockets.remove(cs)
                        platformCloseSocket(cs)
                    }
                }
            } catch (t: Throwable) {
                println("⚠️ サーバーメインループ例外: ${t.message}")
                t.printStackTrace()
                platformSleepMs(50)
            }
        }
    }
}

@OptIn(kotlin.experimental.ExperimentalNativeApi::class)
fun serverMain(args: Array<String>) {
    platformDisableStdoutBuffering()
    kotlin.native.setUnhandledExceptionHook { t ->
        println("💥 UNHANDLED EXCEPTION: $t")
        t.printStackTrace()
    }
    try {
        fun arg(flag: String): String? = args.indexOf(flag).let { if (it >= 0 && it + 1 < args.size) args[it + 1] else null }
        // AI: TLA+ 列挙で使う java コマンド・tla2tools.jar・仕様ディレクトリ
        arg("--java")?.let { TlaChoiceEngine.javaCommand = it }
        arg("--tla-jar")?.let { TlaChoiceEngine.jarPath = it }
        arg("--tla-spec")?.let {
            TlaChoiceEngine.specDir = it
            CardLoader.specDirOverride = it
        }
        val jar = TlaChoiceEngine.resolveJar()
        val spec = TlaChoiceEngine.resolveSpecDir()
        println("TLA+ 列挙: jar=${jar ?: "(未検出)"} spec=${spec ?: "(未検出)"} java=${TlaChoiceEngine.javaCommand}")
        runPlaymatServer(arg("--port")?.toIntOrNull() ?: 8090)
    } catch (t: Throwable) {
        println("FATAL ERROR IN SERVER: ${t.message}")
        t.printStackTrace()
    }
}
