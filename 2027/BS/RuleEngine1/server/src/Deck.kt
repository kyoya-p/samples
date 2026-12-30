// 🤖 AI 生成: デッキの集計 (deck コマンドの表示と、デッキ検討の画面に渡す JSON)
import engine.EvalError
import engine.IntV
import engine.Json
import engine.ListV
import engine.RecV
import engine.Rules
import engine.StrV
import engine.Value
import engine.recGet
import engine.show
import kotlin.math.roundToInt

private fun itemsOf(what: String, v: Value): List<Value> =
    (v as? ListV)?.items ?: throw EvalError("$what がリストではない: ${show(v)}")

private fun intOf(what: String, v: Value): Int =
    ((v as? IntV) ?: throw EvalError("$what が整数ではない: ${show(v)}")).v.toInt()

private fun strOf(what: String, v: Value): String =
    ((v as? StrV) ?: throw EvalError("$what が文字列ではない: ${show(v)}")).v

/** { text, nums } の {0} {1} … を nums の値で置き換える */
private fun textOf(what: String, v: Value): String {
    var s = strOf("$what の text", recGet(v, "text"))
    val nums = itemsOf("$what の nums", recGet(v, "nums"))
    for (i in nums.indices) s = s.replace("{$i}", intOf("$what の nums の要素", nums[i]).toString())
    return s
}

/** Text の並び (1 行ぶんの表示) を続けて 1 つの文字列にする */
private fun lineOf(what: String, v: Value): String = itemsOf(what, v).joinToString("") { textOf(what, it) }

/** 表のセルに入れる文字 (区切りの | と改行を置き換える) */
private fun cell(s: String): String = s.replace("|", "／").replace("\n", " ")

/**
 * count 枚入っているカードが、size 枚の山札から引いた hand 枚の中に 1 枚以上ある確率。
 * 1 - (1 枚も無い確率)。1 枚も無い確率 = (size-count)/size × (size-count-1)/(size-1) × … を hand 回
 */
fun drawChance(size: Int, count: Int, hand: Int): Double {
    if (count <= 0 || hand <= 0) return 0.0
    if (hand > size - count) return 1.0
    var none = 1.0
    for (i in 0 until hand) none *= (size - count - i).toDouble() / (size - i).toDouble()
    return 1.0 - none
}

private fun percent(p: Double): String {
    val tenths = (p * 1000.0).roundToInt()
    return "${tenths / 10}.${tenths % 10}%"
}

class DeckRow(val label: String, val values: List<Int>)
class DeckTable(val title: String, val columns: List<String>, val rows: List<DeckRow>)
class DeckListRow(val cells: List<String>, val notes: List<String>)
class DeckListing(val title: String, val columns: List<String>, val rows: List<DeckListRow>)
class DeckDraw(val label: String, val count: Int, val percent: String)

/** ルール (Quint) の deckReport の値を、表示する文字と数にしたもの */
class DeckData(
    val title: String,
    val size: Int,
    val hand: Int,
    val cards: DeckListing?,
    val tables: List<DeckTable>,
    val draws: List<DeckDraw>
) {
    val drawsTitle: String get() = "最初の手札 ($hand 枚) に 1 枚以上ある確率"
}

/**
 * ルール (Quint) の deckReport を読む。deckReport の形:
 *   { title: str, size: int (デッキ枚数), hand: int (最初の手札の枚数),
 *     cards: { title: str, columns: List[str], rows: List[{ cells: List[Line], notes: List[Line] }] } (省略可),
 *     tables: List[{ title: str, columns: List[str], rows: List[{ label: Text, values: List[int] }] }],
 *     draws: List[{ label: Text, count: int }] }
 *   Text = { text: str, nums: List[int] } (text の {0} {1} … を nums の値で置き換えて表示)
 *   Line = List[Text] (続けて並べて 1 行ぶんの表示にする)
 * cards はカードの一覧 (cells は columns の各列の表示、notes はその行の下に出す行)。画面だけが表示する。
 * tables はそのまま表にする (columns の先頭は label の列の見出し)。
 * draws は行ごとに「最初の手札に 1 枚以上ある確率」を計算する。
 * handOverride があれば、最初の手札の枚数をその値にする。
 */
fun readDeck(path: String, handOverride: Int?): DeckData {
    val text = readTextFile(path) ?: throw EvalError("ルールが読めない: $path")
    val rules = Rules(Json.parse(text))
    if (!rules.has("deckReport")) throw EvalError("ルールに deckReport の定義が無い: $path")
    val r = rules.call("deckReport", emptyList())
    val size = intOf("size", recGet(r, "size"))
    val hand = handOverride ?: intOf("hand", recGet(r, "hand"))
    if (size < 1) throw EvalError("デッキ枚数 ($size) が不正")
    if (hand < 1 || hand > size) throw EvalError("最初の手札の枚数 ($hand) が不正")
    val cards = if ((r as? RecV)?.names?.contains("cards") == true) {
        val c = recGet(r, "cards")
        val columns = itemsOf("cards の columns", recGet(c, "columns")).map { strOf("cards の columns の要素", it) }
        if (columns.isEmpty()) throw EvalError("cards の columns が空")
        DeckListing(
            strOf("cards の title", recGet(c, "title")),
            columns,
            itemsOf("cards の rows", recGet(c, "rows")).map { row ->
                val cells = itemsOf("cells", recGet(row, "cells")).map { lineOf("cells の要素", it) }
                if (cells.size != columns.size) throw EvalError("cells の個数が cards の columns と合わない")
                DeckListRow(cells, itemsOf("notes", recGet(row, "notes")).map { lineOf("notes の要素", it) })
            }
        )
    } else null
    val tables = itemsOf("tables", recGet(r, "tables")).map { t ->
        val columns = itemsOf("columns", recGet(t, "columns")).map { strOf("columns の要素", it) }
        if (columns.isEmpty()) throw EvalError("columns が空")
        DeckTable(
            strOf("表の title", recGet(t, "title")),
            columns,
            itemsOf("rows", recGet(t, "rows")).map { row ->
                val values = itemsOf("values", recGet(row, "values")).map { intOf("values の要素", it) }
                if (values.size != columns.size - 1) throw EvalError("values の個数が columns と合わない")
                DeckRow(textOf("label", recGet(row, "label")), values)
            }
        )
    }
    val draws = itemsOf("draws", recGet(r, "draws")).map { d ->
        val count = intOf("count", recGet(d, "count"))
        if (count < 0 || count > size) throw EvalError("draws の count ($count) が不正")
        DeckDraw(textOf("label", recGet(d, "label")), count, percent(drawChance(size, count, hand)))
    }
    return DeckData(strOf("title", recGet(r, "title")), size, hand, cards, tables, draws)
}

/** デッキの集計を Markdown の表にして出力する (カードの一覧は出さない) */
fun deckCommand(path: String, handOverride: Int?): Int {
    val d = readDeck(path, handOverride)
    say("# " + d.title)
    say("")
    say("- デッキ枚数: ${d.size}")
    say("- 最初の手札: ${d.hand} 枚")
    for (t in d.tables) {
        say("")
        say("## " + t.title)
        say("")
        say("| " + t.columns.joinToString(" | ") { cell(it) } + " |")
        say("|---" + "|---:".repeat(t.columns.size - 1) + "|")
        for (row in t.rows) say("| " + cell(row.label) + " | " + row.values.joinToString(" | ") + " |")
    }
    if (d.draws.isNotEmpty()) {
        say("")
        say("## " + d.drawsTitle)
        say("")
        say("| カード | 枚数 | 確率 |")
        say("|---|---:|---:|")
        for (x in d.draws) say("| " + cell(x.label) + " | ${x.count} | " + x.percent + " |")
    }
    return 0
}

/**
 * デッキ検討の画面に渡す JSON (GET /api/deck の応答):
 *   { "title", "size", "hand",
 *     "cards": { "title", "columns": [文字], "rows": [{ "cells": [文字], "notes": [文字] }] } (deckReport に無ければ null),
 *     "tables": [{ "title", "columns": [文字], "rows": [{ "label": 文字, "values": [整数] }] }],
 *     "draws": { "title", "columns": [文字], "rows": [{ "label": 文字, "count": 整数, "percent": 文字 }] } }
 */
fun deckJson(d: DeckData): String {
    val j = LinkedHashMap<String, Any?>()
    j["title"] = d.title
    j["size"] = d.size
    j["hand"] = d.hand
    j["cards"] = d.cards?.let { c ->
        linkedMapOf<String, Any?>(
            "title" to c.title,
            "columns" to c.columns,
            "rows" to c.rows.map { linkedMapOf<String, Any?>("cells" to it.cells, "notes" to it.notes) }
        )
    }
    j["tables"] = d.tables.map { t ->
        linkedMapOf<String, Any?>(
            "title" to t.title,
            "columns" to t.columns,
            "rows" to t.rows.map { linkedMapOf<String, Any?>("label" to it.label, "values" to it.values) }
        )
    }
    j["draws"] = linkedMapOf<String, Any?>(
        "title" to d.drawsTitle,
        "columns" to listOf("カード", "枚数", "確率"),
        "rows" to d.draws.map { linkedMapOf<String, Any?>("label" to it.label, "count" to it.count, "percent" to it.percent) }
    )
    return Json.stringify(j)
}
