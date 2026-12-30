// 🤖 AI 生成: HTTP サーバー (ルールエンジン API、盤面の配信、デッキ検討の画面のデータ、画面のファイル)
import engine.EvalError
import engine.Json
import engine.Value
import engine.cmp
import engine.fromJson
import engine.toJson
import kotlin.random.Random
import kotlin.time.TimeMark
import kotlin.time.TimeSource

/**
 * ルールエンジン API (POST、本文は JSON、Content-Type: application/json):
 *   /api/rule/initial  {"seed": 整数 (省略可)}             → {"state", "actor", "winner"}
 *   /api/rule/choices  {"state": 局面}                     → {"actor", "now": 今の局面の評価値, "choices": [{"choice", "value": 評価値, "repeat", "noGain"}]}
 *                      (評価値は対戦の PC と同じ方法で、選ぶ番の席から見た値。先読みの指定があれば value は先読みした値。now は先読みなし。
 *                      repeat が true の選択肢は、選ぶとすでに現れた局面と同じになる。noGain が true の選択肢は、評価値が今の局面より上がる時だけ
 *                      PC が選ぶもの (コアの移動・交換) で、上がらない。どちらも PC は選ばない。/api/rule/next では選べる)
 *   /api/rule/next     {"state": 局面, "choice": 選択肢}   → {"state", "actor", "winner"}
 * 対戦 (席 0 が人、席 1 が PC):
 *   GET  /api/events        盤面の配信 (Server-Sent Events。変わるたびに全体を送る。人の選択肢には評価値 value と、PC が選ばないものの印 repeat / noGain が付く)
 *   POST /api/game/new      {"seed": 整数 (省略可)}
 *   POST /api/game/choose   {"version": 配信された version, "index": 選択肢の番号}
 * PC 同士の自動進行 (serve --mode watch。両方の席が PC):
 *   GET  /api/events        配信の内容は Game.kt の snapshotJson の注記 (選ぶ番の席の選択肢と評価値、選ばれた手の一覧が付く)
 *   POST /api/game/new と /api/game/choose は 409 で断る (操作は受け付けない)
 * デッキ検討 (デッキの指定がある時):
 *   GET  /api/deck          デッキの一覧と集計 (形は Deck.kt の deckJson の注記)
 * それ以外の GET は画面のファイル (/app/ 以下は Kotlin/JS の出力)。
 * ルールの指定が無い時は、ルールエンジン API と対戦の要求には 404 を返す。
 */
class ServerOptions(
    val port: Int,
    val webDir: String,
    val appDir: String,
    /** 「/」で出すページ */
    val home: String = "/index.html",
    /** 検査用: この秒数が過ぎたら自分で終了する (null なら終了しない) */
    val exitAfter: Int? = null
)

private const val MAX_HEADER = 16 * 1024
private const val MAX_BODY = 1024 * 1024

private class Conn(val sock: ULong) {
    var input = ByteArray(0)
    val out = ArrayDeque<ByteArray>()
    var outOffset = 0
    var sse = false
    var closeWhenSent = false
    var dead = false
    /** 「書ける」と知らされた直後の送信が、続けて失敗した回数 */
    var sendFails = 0
    var sentVersion = -1
    var lastSent: TimeMark = TimeSource.Monotonic.markNow()
}

class Server(
    private val opt: ServerOptions,
    /** ルール (無ければ null。その時は対戦なし) */
    private val host: RuleHost?,
    private val model: Model?,
    private val game: Game?,
    private val search: SearchOptions,
    /** GET /api/deck で返す JSON (デッキの指定が無ければ null) */
    private val deck: String? = null
) {
    private val conns = ArrayList<Conn>()
    private val buf = ByteArray(65536)

    // 検査用の集計 (--exit-after で終了する時に出力する)
    /** 受け付けた接続の数 */
    private var accepted = 0L
    /** 送れずに「書けるようになるのを待つ」ことにした回数 */
    private var sendWaits = 0L
    /** 送信の失敗が続いたために閉じた接続の数 */
    private var closedOnSend = 0L

    fun run(): Int {
        if (!Net.init()) {
            println("error: network init failed")
            return 1
        }
        val server = Net.listenLocal(opt.port)
        if (server == null) {
            println("error: cannot listen on 127.0.0.1:${opt.port}")
            return 1
        }
        println("playmat: http://127.0.0.1:${opt.port}/")
        val started = TimeSource.Monotonic.markNow()
        while (true) {
            if (opt.exitAfter != null && started.elapsedNow().inWholeSeconds >= opt.exitAfter) {
                println("net: connections=$accepted send-waits=$sendWaits closed-on-send-failure=$closedOnSend")
                println("exit: ${opt.exitAfter} s (--exit-after)")
                return 0
            }
            val read = ArrayList<ULong>(conns.size + 1)
            val write = ArrayList<ULong>()
            read.add(server)
            for (c in conns) {
                read.add(c.sock)
                if (c.out.isNotEmpty()) write.add(c.sock)
            }
            val ready = Net.select(read, write, if (game != null && game.aiPending) 20 else 250)
            if (ready == null) {
                println("error: select failed")
                return 1
            }
            if (server in ready.first) {
                while (true) {
                    val s = Net.acceptOne(server) ?: break
                    accepted++
                    if (conns.size >= MAX_CONNECTIONS) Net.close(s) else conns.add(Conn(s))
                }
            }
            for (c in conns) {
                if (c.sock in ready.first) receive(c)
            }
            game?.tick()
            for (c in conns) {
                if (c.dead) continue
                if (c.sse) pushEvents(c)
                flush(c, c.sock in ready.second)
            }
            val it = conns.iterator()
            while (it.hasNext()) {
                val c = it.next()
                if (c.dead) {
                    Net.close(c.sock)
                    it.remove()
                }
            }
        }
    }

    /**
     * select が「読める」と知らせた接続から、届いているぶんを読む。
     * 読めると知らされたのに届いているバイトが無いのは、相手が閉じたか接続が切れた時 (Net.kt の注記)
     */
    private fun receive(c: Conn) {
        var got = false
        while (true) {
            if (Net.available(c.sock) <= 0) {
                if (!got) {
                    c.dead = true
                    return
                }
                break
            }
            val n = Net.receive(c.sock, buf)
            if (n <= 0) {
                c.dead = true
                return
            }
            got = true
            // 応答済み・配信中の接続に届いた入力は読み捨てる
            if (c.sse || c.closeWhenSent) continue
            c.input = c.input + buf.copyOf(n)
            if (c.input.size > MAX_HEADER + MAX_BODY) {
                respondError(c, 413, "request too large")
                return
            }
        }
        if (!c.sse && !c.closeWhenSent) tryHandle(c)
    }

    private fun headerEnd(data: ByteArray): Int {
        var i = 0
        val r = '\r'.code.toByte()
        val n = '\n'.code.toByte()
        while (i + 3 < data.size) {
            if (data[i] == r && data[i + 1] == n && data[i + 2] == r && data[i + 3] == n) return i
            i++
        }
        return -1
    }

    private fun tryHandle(c: Conn) {
        val data = c.input
        val end = headerEnd(data)
        if (end < 0) {
            if (data.size > MAX_HEADER) respondError(c, 431, "header too large")
            return
        }
        val lines = data.decodeToString(0, end).split("\r\n")
        val parts = lines[0].split(" ")
        if (parts.size != 3) {
            respondError(c, 400, "bad request")
            return
        }
        val headers = HashMap<String, String>()
        for (i in 1 until lines.size) {
            val k = lines[i].indexOf(':')
            if (k > 0) headers[lines[i].substring(0, k).trim().lowercase()] = lines[i].substring(k + 1).trim()
        }
        val length = (headers["content-length"] ?: "0").toIntOrNull() ?: -1
        if (length < 0 || length > MAX_BODY) {
            respondError(c, 413, "body too large")
            return
        }
        val bodyStart = end + 4
        if (data.size < bodyStart + length) return
        val body = data.copyOfRange(bodyStart, bodyStart + length)
        c.input = ByteArray(0)
        handle(c, parts[0], parts[1], headers, body)
    }

    private fun handle(c: Conn, method: String, target: String, headers: Map<String, String>, body: ByteArray) {
        // このサーバー宛て以外の名前で届いた要求は断る
        val hostHeader = headers["host"] ?: ""
        if (hostHeader != "127.0.0.1:${opt.port}" && hostHeader != "localhost:${opt.port}") {
            respondError(c, 403, "forbidden host")
            return
        }
        val q = target.indexOf('?')
        val path = if (q >= 0) target.substring(0, q) else target
        try {
            if (path.startsWith("/api/")) {
                api(c, method, path, headers, body)
            } else if (method == "GET") {
                static(c, path)
            } else {
                respondError(c, 405, "method not allowed")
            }
        } catch (e: Exception) {
            respondError(c, 400, e.message ?: "error")
        }
    }

    private fun stateInfo(host: RuleHost, s: Value): Map<String, Any?> {
        val j = LinkedHashMap<String, Any?>()
        j["state"] = toJson(s)
        j["actor"] = host.actor(s)
        j["winner"] = host.winner(s)
        return j
    }

    private fun api(c: Conn, method: String, path: String, headers: Map<String, String>, body: ByteArray) {
        if (path == "/api/deck") {
            if (method != "GET") {
                respondError(c, 405, "method not allowed")
            } else if (deck == null) {
                respondError(c, 404, "not found")
            } else {
                respond(c, 200, "application/json; charset=utf-8", deck.encodeToByteArray())
            }
            return
        }
        // ここから下は、ルールの指定がある時だけ
        val host = host
        val game = game
        if (host == null || game == null) {
            respondError(c, 404, "not found")
            return
        }
        if (path == "/api/events") {
            if (method != "GET") {
                respondError(c, 405, "method not allowed")
                return
            }
            c.sse = true
            c.sentVersion = -1
            c.out.add(
                ("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream; charset=utf-8\r\n" +
                    "Cache-Control: no-store\r\nConnection: keep-alive\r\n\r\nretry: 1000\n\n").encodeToByteArray()
            )
            return
        }
        if (method != "POST") {
            respondError(c, 405, "method not allowed")
            return
        }
        if (!(headers["content-type"] ?: "").lowercase().startsWith("application/json")) {
            respondError(c, 415, "content-type must be application/json")
            return
        }
        val text = body.decodeToString()
        val parsed = if (text.isBlank()) emptyMap<String, Any?>() else Json.parse(text)
        val req = parsed as? Map<*, *> ?: throw EvalError("本文が JSON のオブジェクトではない")
        when (path) {
            "/api/rule/initial" -> {
                val seed = (req["seed"] as? Number)?.toLong() ?: Random.nextLong(1L shl 30)
                respondJson(c, 200, stateInfo(host, host.initial(seed)))
            }
            "/api/rule/choices" -> {
                val s = fromJson(req["state"])
                val j = LinkedHashMap<String, Any?>()
                j["actor"] = host.actor(s)
                j["now"] = if (host.actor(s) < 0) null else currentValue(host, model, s)
                j["choices"] = searchChoices(host, model, s, search, game.humanSeat) { Random.nextLong(1L shl 30) }.map {
                    val e = LinkedHashMap<String, Any?>()
                    e["choice"] = toJson(it.choice)
                    e["value"] = it.value
                    e["repeat"] = it.repeat
                    e["noGain"] = it.noGain
                    e
                }
                respondJson(c, 200, j)
            }
            "/api/rule/next" -> {
                val s = fromJson(req["state"])
                val choice = fromJson(req["choice"])
                if (host.choices(s).none { cmp(it, choice) == 0 }) throw EvalError("その局面の選択肢に無い")
                respondJson(c, 200, stateInfo(host, host.next(s, choice)))
            }
            "/api/game/new" -> {
                if (game.watch) {
                    respondError(c, 409, "PC 同士の自動進行では操作できない")
                    return
                }
                game.newGame((req["seed"] as? Number)?.toLong())
                respondJson(c, 200, mapOf("ok" to true, "game" to game.gameNo))
            }
            "/api/game/choose" -> {
                if (game.watch) {
                    respondError(c, 409, "PC 同士の自動進行では操作できない")
                    return
                }
                val version = (req["version"] as? Number)?.toInt() ?: -1
                val index = (req["index"] as? Number)?.toInt() ?: -1
                val err = game.choose(version, index)
                if (err == null) respondJson(c, 200, mapOf("ok" to true)) else respondError(c, 409, err)
            }
            else -> respondError(c, 404, "not found")
        }
    }

    private fun safePath(p: String): Boolean {
        if (!p.startsWith("/") || p.contains("..") || p.contains("//")) return false
        for (ch in p) {
            val ok = ch in 'a'..'z' || ch in 'A'..'Z' || ch in '0'..'9' || ch == '/' || ch == '.' || ch == '_' || ch == '-'
            if (!ok) return false
        }
        return true
    }

    private fun mime(p: String): String = when (p.substringAfterLast('.', "")) {
        "html" -> "text/html; charset=utf-8"
        "css" -> "text/css; charset=utf-8"
        "mjs", "js" -> "text/javascript; charset=utf-8"
        "json", "map" -> "application/json; charset=utf-8"
        "svg" -> "image/svg+xml"
        "png" -> "image/png"
        else -> "application/octet-stream"
    }

    private fun static(c: Conn, path: String) {
        val rel = if (path == "/") opt.home else path
        val bytes = if (!safePath(rel)) {
            null
        } else if (rel.startsWith("/app/")) {
            readFileBytes(opt.appDir + rel.substring(4))
        } else {
            readFileBytes(opt.webDir + rel)
        }
        if (bytes == null) respondError(c, 404, "not found") else respond(c, 200, mime(rel), bytes)
    }

    private fun reason(status: Int): String = when (status) {
        200 -> "OK"
        400 -> "Bad Request"
        403 -> "Forbidden"
        404 -> "Not Found"
        405 -> "Method Not Allowed"
        409 -> "Conflict"
        413 -> "Payload Too Large"
        415 -> "Unsupported Media Type"
        431 -> "Request Header Fields Too Large"
        else -> "Error"
    }

    private fun respond(c: Conn, status: Int, contentType: String, body: ByteArray) {
        val head = "HTTP/1.1 $status ${reason(status)}\r\nContent-Type: $contentType\r\n" +
            "Content-Length: ${body.size}\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n" +
            "Connection: close\r\n\r\n"
        c.out.add(head.encodeToByteArray())
        if (body.isNotEmpty()) c.out.add(body)
        c.closeWhenSent = true
    }

    private fun respondJson(c: Conn, status: Int, body: Any?) {
        respond(c, status, "application/json; charset=utf-8", Json.stringify(body).encodeToByteArray())
    }

    private fun respondError(c: Conn, status: Int, message: String) {
        respondJson(c, status, mapOf("error" to message))
    }

    private fun pushEvents(c: Conn) {
        val game = game ?: return
        if (c.sentVersion != game.version) {
            c.out.add(("data: " + game.snapshotJson() + "\n\n").encodeToByteArray())
            c.sentVersion = game.version
            c.lastSent = TimeSource.Monotonic.markNow()
        } else if (c.lastSent.elapsedNow().inWholeSeconds >= 15) {
            c.out.add(": ping\n\n".encodeToByteArray())
            c.lastSent = TimeSource.Monotonic.markNow()
        }
        // 受け取らない相手に溜め続けない
        if (c.out.size > 200) c.dead = true
    }

    /**
     * 送れるだけ送る。writable は、select がこの接続を「書ける」と知らせたか。
     * 送れなかった時は、書けるようになるのを待つ。「書ける」と知らされた直後の送信が 3 回続けて失敗した時だけ、接続を閉じる
     * (相手が切った接続は、receive の側で閉じる)
     */
    private fun flush(c: Conn, writable: Boolean) {
        var first = true
        while (c.out.isNotEmpty()) {
            val head = c.out.first()
            val n = Net.sendSome(c.sock, head, c.outOffset)
            if (n < 0) {
                sendWaits++
                if (writable && first) {
                    c.sendFails++
                    if (c.sendFails >= 3) {
                        c.dead = true
                        closedOnSend++
                    }
                }
                return
            }
            first = false
            c.sendFails = 0
            c.outOffset += n
            if (c.outOffset >= head.size) {
                c.out.removeFirst()
                c.outOffset = 0
            }
        }
        if (c.closeWhenSent) c.dead = true
    }
}
