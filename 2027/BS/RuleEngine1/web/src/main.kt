// 🤖 AI 生成: 盤面表示 UI (サーバーからの配信を受けて描画し、選んだ選択肢を送る)。デッキ検討ページの描画は deck.kt
// 配信に "watch": true がある時は、PC 同士の自動進行の表示 (操作できる部品を出さない。選ばれた手ごとの評価値の表を出す)
import kotlinx.browser.document
import kotlinx.browser.window
import org.w3c.dom.EventSource
import org.w3c.dom.HTMLElement
import org.w3c.fetch.RequestInit
import kotlin.js.json

private var currentGame = -1
private var loggedVersion = -1

private fun byId(id: String): HTMLElement = document.getElementById(id).unsafeCast<HTMLElement>()

private fun el(tag: String, cls: String, text: String = ""): HTMLElement {
    val e = document.createElement(tag).unsafeCast<HTMLElement>()
    if (cls != "") e.className = cls
    if (text != "") e.textContent = text
    return e
}

private fun arr(x: dynamic): Array<dynamic> = if (x == null) emptyArray() else x.unsafeCast<Array<dynamic>>()

/** {text, nums} の {0} {1} … を nums の値で置き換える */
private fun fmt(t: dynamic): String {
    if (t == null) return ""
    var s = t.text.unsafeCast<String>()
    val nums = arr(t.nums)
    for (i in nums.indices) s = s.replace("{$i}", nums[i].toString())
    return s
}

/** 評価値 (0〜1) を小数 2 桁の文字にする。値が無ければ空 */
private fun valueText(v: dynamic): String {
    if (v == null) return ""
    val hundredths = kotlin.math.round(v.unsafeCast<Double>() * 100.0).toInt()
    return "${hundredths / 100}." + (hundredths % 100).toString().padStart(2, '0')
}

/** 評価値の表示。best は、PC が選ぶ候補の中で最大の値か (topChoices) */
private fun valueBadge(text: String, best: Boolean, watch: Boolean): HTMLElement {
    val e = el("span", if (best) "value best" else "value", text)
    e.title = if (watch) "評価値: 選んだ後に、選ぶ席が勝つ見込み (0〜1)" else "評価値: 選んだ後に自分が勝つ見込み (0〜1)"
    return e
}

/** 選択肢 c を選ぶと、すでに現れた局面と同じ局面になるか (配信の repeat) */
private fun isRepeat(c: dynamic): Boolean = c.repeat == true

/** 選択肢 c が、評価値が今の局面より上がる時だけ PC が選ぶもの (コアの移動・交換) で、上がらないか (配信の noGain) */
private fun isNoGain(c: dynamic): Boolean = c.noGain == true

/** PC が選ばない選択肢 c に付ける印を、box に足す (同一局面 / 上がらない) */
private fun addMarks(box: HTMLElement, c: dynamic) {
    if (isRepeat(c)) {
        val e = el("span", "repeat", "同一局面")
        e.title = "選ぶと、すでに現れた局面と同じ局面になる。PC は選ばない"
        box.appendChild(e)
    }
    if (isNoGain(c)) {
        val e = el("span", "nogain", "上がらない")
        e.title = "評価値が今の局面より上がらないコアの移動・交換。PC は選ばない"
        box.appendChild(e)
    }
}

/**
 * PC が選ぶ候補のうち、表示の評価値が最大の選択肢の番号。候補の決め方はサーバーの bestIndex と同じ:
 * 印の無い選択肢。それが 1 つも無ければ、同一局面にならない選択肢
 */
private fun topChoices(choices: Array<dynamic>): Set<Int> {
    val open = choices.filter { it.value != null && !isRepeat(it) }
    val rising = open.filter { !isNoGain(it) }
    val pool = if (rising.isEmpty()) open else rising
    val best = pool.maxOfOrNull { it.value.unsafeCast<Double>() } ?: return emptySet()
    return pool.filter { valueText(it.value) == valueText(best) }.map { it.index.unsafeCast<Int>() }.toSet()
}

/** 席の表示名 (盤面の、その席の側の名前) */
private fun sideName(sides: Array<dynamic>, seat: Int): String =
    if (seat >= 0 && seat < sides.size) sides[seat].name.unsafeCast<String>() else "席 $seat"

private fun showError(text: String) {
    val e = byId("error")
    e.textContent = text
    e.hidden = text == ""
}

private fun post(path: String, body: String) {
    val init = RequestInit(method = "POST", headers = json("Content-Type" to "application/json"), body = body)
    window.fetch(path, init).then { r ->
        if (!r.ok) r.text().then { t -> showError("送信が受け付けられなかった: $t") }
    }.catch { showError("送信に失敗") }
}

private fun choose(version: Int, index: Int) {
    post("/api/game/choose", "{\"version\":$version,\"index\":$index}")
}

private fun renderItem(item: dynamic, choices: Array<dynamic>, version: Int, best: Set<Int>, watch: Boolean): HTMLElement {
    val face = item.face.unsafeCast<Boolean>()
    val id = item.id.unsafeCast<Int>()
    val label = fmt(item.label)
    // この札に対応する選択肢が 1 件だけなら、札を押して選べる (自動進行の表示では押せない。印と評価値だけ出す)
    val mine = if (id < 0) emptyList() else choices.filter { it.desc.item.unsafeCast<Int>() == id }
    val card: HTMLElement
    if (mine.size == 1 && !watch) {
        val index = mine[0].index.unsafeCast<Int>()
        card = el("button", "card")
        card.setAttribute("type", "button")
        card.title = fmt(mine[0].desc.label)
        card.addEventListener("click", { choose(version, index) })
    } else {
        card = el("div", if (!face) "card back" else if (mine.size == 1) "card option" else "card")
        if (face && mine.size == 1) card.title = fmt(mine[0].desc.label)
    }
    if (face) {
        card.appendChild(el("span", "", label))
        val detail = fmt(item.detail)
        if (detail != "") card.appendChild(el("span", "detail", detail))
        for (t in arr(item.tags)) card.appendChild(el("span", "tag", t.unsafeCast<String>()))
        // 選択肢に対応する札には、その選択肢の評価値も出す
        if (mine.size == 1) {
            val v = valueText(mine[0].value)
            if (v != "") card.appendChild(valueBadge(v, mine[0].index.unsafeCast<Int>() in best, watch))
            addMarks(card, mine[0])
        }
    } else {
        card.setAttribute("aria-label", "裏向きの札")
    }
    return card
}

private fun renderSide(
    side: dynamic, index: Int, seat: Int, choices: Array<dynamic>, version: Int, best: Set<Int>, watch: Boolean
): HTMLElement {
    val box = el("section", if (index == seat) "side mine" else "side")
    val head = el("div", "side-head")
    head.appendChild(el("span", "side-name", side.name.unsafeCast<String>() + (if (index == seat) " (あなた)" else " (PC)")))
    for (c in arr(side.counters)) {
        val chip = el("span", "counter")
        chip.appendChild(el("span", "counter-name", c.name.unsafeCast<String>()))
        chip.appendChild(el("span", "counter-value", c.value.toString()))
        head.appendChild(chip)
    }
    box.appendChild(head)
    for (z in arr(side.zones)) {
        val row = el("div", "zone")
        row.appendChild(el("span", "zone-name", z.name.unsafeCast<String>()))
        val cards = el("div", "cards")
        val items = arr(z.items)
        for (item in items) cards.appendChild(renderItem(item, choices, version, best, watch))
        if (items.isEmpty()) cards.appendChild(el("span", "empty", "なし"))
        row.appendChild(cards)
        box.appendChild(row)
    }
    return box
}

/** 自動進行の表示: その対戦で選ばれた手ごとの評価値の表 */
private fun renderMoves(game: Int, moves: Array<dynamic>, sides: Array<dynamic>) {
    byId("moves-title").textContent = "手ごとの評価値 (対戦 $game)"
    val body = byId("moves")
    body.innerHTML = ""
    for (i in moves.indices) {
        val m = moves[i]
        val tr = el("tr", "")
        tr.appendChild(el("td", "num", (i + 1).toString()))
        tr.appendChild(el("td", "", sideName(sides, m.seat.unsafeCast<Int>())))
        tr.appendChild(el("td", "", fmt(m.label)))
        tr.appendChild(el("td", "num", valueText(m.value)))
        body.appendChild(tr)
    }
    val scroll = byId("moves-scroll")
    scroll.scrollTop = scroll.scrollHeight.toDouble()
}

private fun render(s: dynamic) {
    val view = s.view
    val watch = s.watch == true
    val seat = s.seat.unsafeCast<Int>()
    val version = s.version.unsafeCast<Int>()
    val over = s.over.unsafeCast<Boolean>()
    val actor = s.actor.unsafeCast<Int>()
    val winner = s.winner.unsafeCast<Int>()
    val game = s.game.unsafeCast<Int>()
    if (game != currentGame) {
        currentGame = game
        loggedVersion = -1
        byId("log").innerHTML = ""
    }
    // 「新しい対戦」のボタンは、人と PC の対戦の時だけページに置く (自動進行の表示には、操作できる部品を置かない)
    val newButton = document.getElementById("new")
    if (watch) {
        newButton?.remove()
    } else if (newButton == null) {
        val b = el("button", "", "新しい対戦")
        b.id = "new"
        b.setAttribute("type", "button")
        b.addEventListener("click", { post("/api/game/new", "{}") })
        byId("header").appendChild(b)
    }
    val bodyElement = document.body.unsafeCast<HTMLElement>()
    bodyElement.className = if (watch) "watch" else ""
    // 表示している配信の番号 (画面の確認用)
    bodyElement.setAttribute("data-game", game.toString())
    bodyElement.setAttribute("data-version", version.toString())

    showError(if (s.error == null) "" else "ルールの評価でエラー: " + s.error.unsafeCast<String>())
    val sides = if (view == null) emptyArray() else arr(view.sides)
    val title = if (view == null) "Playmat" else view.title.unsafeCast<String>()
    byId("title").textContent = if (watch) "$title (PC 同士の自動進行)" else title
    if (watch) document.title = "$title (PC 同士の自動進行)"
    byId("message").textContent = if (view == null) "" else fmt(view.message)

    val turn = byId("turn")
    turn.className = if (!watch && !over && actor == seat) "turn mine" else "turn"
    turn.textContent = if (watch) {
        if (over) {
            (if (winner < 0) "引き分け" else sideName(sides, winner) + " の勝ち") + "。次の対戦は自動で始まる"
        } else {
            sideName(sides, actor) + " (PC) が選択中…"
        }
    } else if (over) {
        if (winner == seat) "あなたの勝ち" else if (winner < 0) "引き分け" else "PC の勝ち"
    } else if (actor == seat) {
        "あなたの番"
    } else {
        "PC が選択中…"
    }

    val choices = arr(s.choices)
    val best = topChoices(choices)
    val board = byId("board")
    board.innerHTML = ""
    if (watch) {
        // 席の順に並べる
        for (i in sides.indices) board.appendChild(renderSide(sides[i], i, seat, choices, version, best, true))
    } else {
        // 相手側を上、自分側を下に並べる
        for (i in sides.indices) if (i != seat) board.appendChild(renderSide(sides[i], i, seat, choices, version, best, false))
        for (i in sides.indices) if (i == seat) board.appendChild(renderSide(sides[i], i, seat, choices, version, best, false))
    }

    byId("choices-title").textContent = if (watch && !over) {
        "選択肢 (" + sideName(sides, actor) + "、今の局面の評価値 " + valueText(s.now) + ")"
    } else "選択肢"
    byId("hint").textContent = if (watch) {
        "数字は評価値 (選んだ後に、選ぶ席が勝つ見込み。0〜1)。PC は値が最大の選択肢を選ぶ (同じ値なら無作為)。" +
            "「同一局面」(すでに現れた局面と同じになる選択肢) と「上がらない」(評価値が今の局面より上がらないコアの移動・交換) は選ばない"
    } else {
        "数字は評価値 (選んだ後に自分が勝つ見込み。0〜1)"
    }
    val list = byId("choices")
    list.innerHTML = ""
    for (c in choices) {
        val index = c.index.unsafeCast<Int>()
        // 自動進行の表示では、押せない行として出す
        val b = if (watch) el("div", "choice") else el("button", "")
        if (!watch) b.setAttribute("type", "button")
        b.appendChild(el("span", "choice-label", fmt(c.desc.label)))
        val v = valueText(c.value)
        addMarks(b, c)
        if (v != "") b.appendChild(valueBadge(v, index in best, watch))
        if (!watch) b.addEventListener("click", { choose(version, index) })
        list.appendChild(b)
    }
    if (choices.isEmpty()) list.appendChild(el("span", "none", if (over) "対戦終了" else "選択肢なし"))

    byId("moves-panel").hidden = !watch
    if (watch) renderMoves(game, arr(s.moves), sides)

    if (view != null && version != loggedVersion) {
        loggedVersion = version
        // 1 手の中で起きた出来事の一覧 (notes) があれば、起きた順にすべて出す。無いルールでは note の 1 行
        val notes = arr(view.notes).map { fmt(it) }.filter { it != "" }
        val lines = if (notes.isNotEmpty()) notes else listOf(fmt(view.note)).filter { it != "" }
        if (lines.isNotEmpty()) {
            val log = byId("log")
            for (line in lines) log.appendChild(el("li", "", line))
            log.scrollTop = log.scrollHeight.toDouble()
        }
    }
}

fun main() {
    // デッキ検討ページ (deck.html) では、デッキの表示だけを行う (deck.kt)
    val deckRoot = document.getElementById("deck")
    if (deckRoot != null) {
        deckMain(deckRoot.unsafeCast<HTMLElement>())
        return
    }
    val conn = byId("conn")
    val events = EventSource("/api/events")
    events.addEventListener("open", {
        conn.textContent = "接続中"
        conn.className = "conn on"
    })
    events.addEventListener("error", {
        conn.textContent = "再接続中…"
        conn.className = "conn off"
    })
    events.addEventListener("message", { e -> render(JSON.parse(e.asDynamic().data.unsafeCast<String>())) })
}
