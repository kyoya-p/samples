// 🤖 AI 生成: デッキ検討ページの描画 (サーバーの /api/deck の内容を表にする。操作はなし)
import kotlinx.browser.document
import kotlinx.browser.window
import org.w3c.dom.HTMLElement

private fun node(tag: String, cls: String = "", text: String = ""): HTMLElement {
    val e = document.createElement(tag).unsafeCast<HTMLElement>()
    if (cls != "") e.className = cls
    if (text != "") e.textContent = text
    return e
}

private fun items(x: dynamic): Array<dynamic> = if (x == null) emptyArray() else x.unsafeCast<Array<dynamic>>()

private fun isNumber(s: String): Boolean = s.isNotEmpty() && s.all { it in '0'..'9' }

/** 見出し付きの枠 */
private fun panel(title: String, id: String): HTMLElement {
    val box = node("section", "panel")
    box.id = id
    box.appendChild(node("h2", "", title))
    return box
}

/** 見出しの行。numeric(i) が真の列は、数の列として右に寄せる */
private fun headRow(columns: Array<dynamic>, numeric: (Int) -> Boolean): HTMLElement {
    val head = node("thead")
    val tr = node("tr")
    for (i in columns.indices) {
        val th = node("th", if (numeric(i)) "num" else "", columns[i].unsafeCast<String>())
        th.setAttribute("scope", "col")
        tr.appendChild(th)
    }
    head.appendChild(tr)
    return head
}

/** カードの一覧。1 種が 1 行。効果などの行 (notes) は、その下に全部の列をまたいで出す */
private fun cardsPanel(c: dynamic): HTMLElement {
    val box = panel(c.title.unsafeCast<String>(), "deck-cards")
    val columns = items(c.columns)
    val rows = items(c.rows)
    val table = node("table", "deck-table")
    // どの行も数だけの列は、数の列として扱う
    table.appendChild(headRow(columns) { i ->
        rows.isNotEmpty() && rows.all { isNumber(items(it.cells)[i].unsafeCast<String>()) }
    })
    val body = node("tbody")
    for (row in rows) {
        val tr = node("tr", "card-row")
        for (cell in items(row.cells)) {
            val text = cell.unsafeCast<String>()
            tr.appendChild(node("td", if (isNumber(text)) "num" else "", text))
        }
        body.appendChild(tr)
        val notes = items(row.notes)
        if (notes.isNotEmpty()) {
            val noteRow = node("tr", "note-row")
            val td = node("td")
            td.setAttribute("colspan", columns.size.toString())
            for (n in notes) td.appendChild(node("div", "note", n.unsafeCast<String>()))
            noteRow.appendChild(td)
            body.appendChild(noteRow)
        }
    }
    table.appendChild(body)
    box.appendChild(table)
    return box
}

/** 集計の表。先頭の列が見出し (label)、残りが数 */
private fun tablePanel(t: dynamic, index: Int): HTMLElement {
    val box = panel(t.title.unsafeCast<String>(), "deck-table-$index")
    val table = node("table", "deck-table")
    table.appendChild(headRow(items(t.columns)) { it > 0 })
    val body = node("tbody")
    for (row in items(t.rows)) {
        val tr = node("tr")
        val th = node("th", "", row.label.unsafeCast<String>())
        th.setAttribute("scope", "row")
        tr.appendChild(th)
        for (v in items(row.values)) tr.appendChild(node("td", "num", v.toString()))
        body.appendChild(tr)
    }
    table.appendChild(body)
    box.appendChild(table)
    return box
}

/** 最初の手札に 1 枚以上ある確率の表 */
private fun drawsPanel(d: dynamic): HTMLElement {
    val box = panel(d.title.unsafeCast<String>(), "deck-draws")
    val table = node("table", "deck-table")
    table.appendChild(headRow(items(d.columns)) { it > 0 })
    val body = node("tbody")
    for (row in items(d.rows)) {
        val tr = node("tr")
        val th = node("th", "", row.label.unsafeCast<String>())
        th.setAttribute("scope", "row")
        tr.appendChild(th)
        tr.appendChild(node("td", "num", row.count.toString()))
        tr.appendChild(node("td", "num", row.percent.unsafeCast<String>()))
        body.appendChild(tr)
    }
    table.appendChild(body)
    box.appendChild(table)
    return box
}

private fun renderDeck(root: HTMLElement, d: dynamic) {
    val title = d.title.unsafeCast<String>()
    document.title = title
    document.getElementById("deck-title").unsafeCast<HTMLElement>().textContent = title
    val kinds = if (d.cards == null) "" else " / カード ${items(d.cards.rows).size} 種"
    document.getElementById("deck-summary").unsafeCast<HTMLElement>().textContent =
        "デッキ枚数 ${d.size}$kinds / 最初の手札 ${d.hand} 枚"
    root.innerHTML = ""
    if (d.cards != null) root.appendChild(cardsPanel(d.cards))
    val grid = node("div", "deck-grid")
    val tables = items(d.tables)
    for (i in tables.indices) grid.appendChild(tablePanel(tables[i], i))
    if (items(d.draws.rows).isNotEmpty()) grid.appendChild(drawsPanel(d.draws))
    root.appendChild(grid)
}

private fun deckError(text: String) {
    val e = document.getElementById("error").unsafeCast<HTMLElement>()
    e.textContent = text
    e.hidden = false
}

/** デッキ検討ページの開始 (root は表示先) */
fun deckMain(root: HTMLElement) {
    window.fetch("/api/deck").then { r ->
        if (r.ok) {
            r.text().then { t -> renderDeck(root, JSON.parse(t)) }
        } else {
            deckError("デッキが読めなかった (HTTP ${r.status})")
        }
    }.catch { deckError("デッキの取得に失敗") }
}
