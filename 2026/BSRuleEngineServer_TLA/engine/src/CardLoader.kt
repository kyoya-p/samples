package bstools.model

import kotlinx.cinterop.*
import platform.posix.*

@OptIn(ExperimentalForeignApi::class)
object CardLoader {
    private val cardCache = mutableMapOf<String, CardData>()
    private var cachedTlaCards: Map<String, CardData>? = null
    private var cachedAllCards: Map<String, CardData>? = null

    /** AI: テスト等で TLA+ 仕様ディレクトリを切り替えるための上書き先 (変更時にキャッシュを再読込) */
    var specDirOverride: String? = null
        set(value) {
            field = value
            cachedTlaCards = null
            cachedAllCards = null
            cardCache.clear()
            deckCache.clear()
        }

    /** AI: TLA+ 文字列リテラル ("...") を壊さずに `\*` 行コメントと `(* ... *)` ブロックコメントを取り除く */
    fun stripTlaComments(src: String): String {
        val sb = StringBuilder(src.length)
        var i = 0
        var blockDepth = 0
        var inString = false
        while (i < src.length) {
            val ch = src[i]
            if (inString) {
                sb.append(ch)
                if (ch == '\\' && i + 1 < src.length) {
                    sb.append(src[i + 1])
                    i += 2
                    continue
                }
                if (ch == '"') inString = false
                i++
                continue
            }
            if (blockDepth > 0) {
                if (i + 1 < src.length && ch == '(' && src[i + 1] == '*') {
                    blockDepth++
                    i += 2
                } else if (i + 1 < src.length && ch == '*' && src[i + 1] == ')') {
                    blockDepth--
                    i += 2
                } else {
                    if (ch == '\n' || ch == '\r') sb.append(ch)
                    i++
                }
                continue
            }
            if (ch == '"') {
                inString = true
                sb.append(ch)
                i++
            } else if (i + 1 < src.length && ch == '\\' && src[i + 1] == '*') {
                while (i < src.length && src[i] != '\n' && src[i] != '\r') i++
            } else if (i + 1 < src.length && ch == '(' && src[i + 1] == '*') {
                blockDepth = 1
                i += 2
            } else {
                sb.append(ch)
                i++
            }
        }
        return sb.toString()
    }

    private sealed class TlaInfoVal {
        data class Str(val v: String) : TlaInfoVal()
        data class Num(val v: Int) : TlaInfoVal()
        data class ListV(val items: List<TlaInfoVal>) : TlaInfoVal()
        data class Rec(val fields: Map<String, TlaInfoVal>) : TlaInfoVal()
    }

    private fun parseTlaVal(text: String, pos0: Int): Pair<TlaInfoVal, Int> {
        fun skipWs(idx0: Int): Int {
            var idx = idx0
            while (idx < text.length && text[idx].isWhitespace()) idx++
            return idx
        }
        var i = skipWs(pos0)
        return when {
            text.getOrNull(i) == '[' -> {
                i = skipWs(i + 1)
                val map = linkedMapOf<String, TlaInfoVal>()
                if (text.getOrNull(i) == ']') return TlaInfoVal.Rec(map) to i + 1
                while (i < text.length) {
                    val kStart = i
                    while (i < text.length && (text[i].isLetterOrDigit() || text[i] == '_')) i++
                    val key = text.substring(kStart, i)
                    i = skipWs(i)
                    if (!text.startsWith("|->", i)) break
                    val (v, next) = parseTlaVal(text, i + 3)
                    map[key] = v
                    i = skipWs(next)
                    if (text.getOrNull(i) == ',') { i = skipWs(i + 1); continue }
                    if (text.getOrNull(i) == ']') { i++; break }
                    break
                }
                TlaInfoVal.Rec(map) to i
            }
            text.getOrNull(i) == '{' -> {
                i = skipWs(i + 1)
                val items = mutableListOf<TlaInfoVal>()
                if (text.getOrNull(i) == '}') return TlaInfoVal.ListV(items) to i + 1
                while (i < text.length) {
                    val (v, next) = parseTlaVal(text, i)
                    items.add(v)
                    i = skipWs(next)
                    if (text.getOrNull(i) == ',') { i = skipWs(i + 1); continue }
                    if (text.getOrNull(i) == '}') { i++; break }
                    break
                }
                TlaInfoVal.ListV(items) to i
            }
            text.startsWith("<<", i) -> {
                i = skipWs(i + 2)
                val items = mutableListOf<TlaInfoVal>()
                if (text.startsWith(">>", i)) return TlaInfoVal.ListV(items) to i + 2
                while (i < text.length) {
                    val (v, next) = parseTlaVal(text, i)
                    items.add(v)
                    i = skipWs(next)
                    if (text.getOrNull(i) == ',') { i = skipWs(i + 1); continue }
                    if (text.startsWith(">>", i)) { i += 2; break }
                    break
                }
                TlaInfoVal.ListV(items) to i
            }
            text.getOrNull(i) == '"' -> {
                val sb = StringBuilder()
                i++
                while (i < text.length && text[i] != '"') {
                    if (text[i] == '\\' && i + 1 < text.length) {
                        when (val esc = text[i + 1]) {
                            'n' -> sb.append('\n')
                            'r' -> sb.append('\r')
                            't' -> sb.append('\t')
                            '\\', '"' -> sb.append(esc)
                            else -> sb.append(esc)
                        }
                        i += 2
                    } else {
                        sb.append(text[i])
                        i++
                    }
                }
                TlaInfoVal.Str(sb.toString()) to (if (i < text.length) i + 1 else i)
            }
            else -> {
                val nStart = i
                if (text.getOrNull(i) == '-') i++
                while (i < text.length && text[i].isDigit()) i++
                val num = text.substring(nStart, i).toIntOrNull() ?: 0
                TlaInfoVal.Num(num) to i
            }
        }
    }

    /** AI: `BSCard_*.tla` 内の `CardInfo == [ ... ]` を単一情報源として解析し [CardData] を生成する */
    fun parseTlaCardInfo(tlaSource: String): CardData? {
        val clean = stripTlaComments(tlaSource)
        val match = Regex("(?m)^\\s*CardInfo\\s*==\\s*\\[").find(clean) ?: return null
        val bracketIdx = clean.indexOf('[', match.range.first)
        if (bracketIdx < 0) return null
        val rec = (parseTlaVal(clean, bracketIdx).first as? TlaInfoVal.Rec)?.fields ?: return null
        val cardNo = (rec["cardNo"] as? TlaInfoVal.Str)?.v?.takeIf { it.isNotEmpty() } ?: return null
        val name = (rec["name"] as? TlaInfoVal.Str)?.v?.takeIf { it.isNotEmpty() } ?: return null
        val catStr = (rec["category"] as? TlaInfoVal.Str)?.v ?: "SPIRIT"
        val category = CardCategory.entries.find { it.name == catStr } ?: CardCategory.SPIRIT
        fun colorList(key: String): List<CardColor> =
            (rec[key] as? TlaInfoVal.ListV)?.items
                ?.mapNotNull { (it as? TlaInfoVal.Str)?.v }
                ?.mapNotNull { s -> CardColor.entries.find { it.name == s } }
                ?: emptyList()
        fun strList(key: String): List<String> =
            (rec[key] as? TlaInfoVal.ListV)?.items?.mapNotNull { (it as? TlaInfoVal.Str)?.v } ?: emptyList()
        fun intList(key: String): List<Int> =
            (rec[key] as? TlaInfoVal.ListV)?.items?.mapNotNull { (it as? TlaInfoVal.Num)?.v } ?: emptyList()
        val colors = colorList("colors").ifEmpty { listOf(CardColor.GREEN) }
        val reductionSymbols = colorList("reductionSymbols")
        val symbols = colorList("symbols")
        val cost = (rec["cost"] as? TlaInfoVal.Num)?.v ?: 0
        val systems = strList("systems")
        val rawLvCosts = intList("lvCosts")
        val lvCosts = if (rawLvCosts.isEmpty() && category == CardCategory.MAGIC) listOf(0) else rawLvCosts
        val lvBps = intList("lvBps")
        val timings = strList("timings").mapNotNull { s -> EffectTiming.entries.find { it.name == s } }.toSet()
        val keywords = strList("keywords").toSet()
        val treatAsColors = Regex("(?m)^\\s*TreatAsColors\\s*==\\s*\\{").find(clean)?.let { m ->
            val bIdx = clean.indexOf('{', m.range.first)
            if (bIdx >= 0) {
                (parseTlaVal(clean, bIdx).first as? TlaInfoVal.ListV)?.items
                    ?.mapNotNull { (it as? TlaInfoVal.Str)?.v }
                    ?.mapNotNull { s -> CardColor.entries.find { it.name == s } }
                    ?: emptyList()
            } else emptyList()
        } ?: emptyList()
        val treatAsColorsMinLv = Regex("(?m)^\\s*TreatAsColorsMinLv\\s*==\\s*(\\d+)").find(clean)?.groupValues?.get(1)?.toIntOrNull() ?: 1
        val openToHandStr = Regex("(?m)^\\s*OpenToHand\\s*==\\s*\"([^\"]*)\"").find(clean)?.groupValues?.get(1)
        val destroyRetSys = Regex("(?m)^\\s*DestroyReturnHandSystem\\s*==\\s*\"([^\"]*)\"").find(clean)?.groupValues?.get(1)
        val destroyRetMinLv = Regex("(?m)^\\s*DestroyReturnHandMinLv\\s*==\\s*(\\d+)").find(clean)?.groupValues?.get(1)?.toIntOrNull() ?: 0
        val fieldCostThresh = Regex("(?m)^\\s*FieldCostCountThreshold\\s*==\\s*(\\d+)").find(clean)?.groupValues?.get(1)?.toIntOrNull() ?: 0
        val fieldCostOv = Regex("(?m)^\\s*FieldCostOverride\\s*==\\s*(\\d+)").find(clean)?.groupValues?.get(1)?.toIntOrNull() ?: 0
        return CardData(
            cardNo = cardNo,
            name = name,
            cost = cost,
            colors = colors,
            reductionSymbols = reductionSymbols,
            category = category,
            lvCosts = lvCosts,
            symbols = symbols,
            systems = systems,
            effect = "",
            lvBps = lvBps,
            shinkai = "真界放" in keywords,
            isContract = "契約カード" in keywords,
            timings = timings,
            treatAsColors = treatAsColors,
            treatAsColorsMinLv = treatAsColorsMinLv,
            openToHandOnGreenSpirit = openToHandStr == "GREEN_SPIRIT_HAND_LE_5",
            protectDestroyToHandSystem = destroyRetSys,
            protectDestroyToHandMinLv = destroyRetMinLv,
            fieldCostCountThreshold = fieldCostThresh,
            fieldCostOverride = fieldCostOv
        )
    }

    /** AI: `tlaengine/spec` ディレクトリを探索する */
    fun resolveSpecDir(): String? {
        specDirOverride?.let { if (access("$it/BSEngineChoices.tla", F_OK) == 0 || access("$it\\BSEngineChoices.tla", F_OK) == 0) return it }
        getenv("BS_TLA_SPEC_DIR")?.toKString()?.takeIf { it.isNotBlank() }?.let {
            if (access("$it/BSEngineChoices.tla", F_OK) == 0 || access("$it\\BSEngineChoices.tla", F_OK) == 0) return it
        }
        val cwd = memScoped {
            val buf = allocArray<ByteVar>(1024)
            getcwd(buf, 1024.convert())?.toKString()
        } ?: "."
        var dir = cwd.replace('\\', '/').trimEnd('/')
        repeat(6) {
            val base = dir
            for (cand in listOf("$base/tlaengine/spec", "$base/spec", "$base/BSRuleEngineServer_TLA/tlaengine/spec")) {
                if (access("$cand/BSEngineChoices.tla", F_OK) == 0) return cand
            }
            val parent = dir.substringBeforeLast('/', "")
            if (parent == dir) return null
            dir = parent
        }
        return null
    }

    /** AI: `BSCard_*.tla` を全件スキャンして [cachedTlaCards] と [cachedAllCards] を最新化する */
    fun reloadTlaCards(): Map<String, CardData> {
        val tlaMap = linkedMapOf<String, CardData>()
        val dir = resolveSpecDir()
        if (dir != null) {
            val d = opendir(dir)
            if (d != null) {
                val files = mutableListOf<String>()
                try {
                    while (true) {
                        val ent = readdir(d) ?: break
                        val name = ent.pointed.d_name.toKString()
                        if (name.startsWith("BSCard_") && name.endsWith(".tla")) files.add(name)
                    }
                } finally {
                    closedir(d)
                }
                for (name in files.sorted()) {
                    val src = readFileText("$dir/$name") ?: readFileText("$dir\\$name") ?: continue
                    val card = parseTlaCardInfo(src) ?: continue
                    tlaMap[card.cardNo] = card
                }
            }
        }
        val merged = linkedMapOf<String, CardData>()
        for (def in LEGACY_CARD_DEFINITIONS) {
            merged[def.cardNo] = def.data
        }
        merged.putAll(tlaMap)
        if (cachedTlaCards != tlaMap) {
            cardCache.clear()
            deckCache.clear()
        }
        cachedTlaCards = tlaMap
        cachedAllCards = merged
        return tlaMap
    }

    fun tlaCardMap(refresh: Boolean = false): Map<String, CardData> {
        if (refresh || cachedTlaCards == null) return reloadTlaCards()
        return cachedTlaCards!!
    }

    fun allCards(refresh: Boolean = false): Map<String, CardData> {
        if (refresh || cachedAllCards == null) reloadTlaCards()
        return cachedAllCards!!
    }

    @OptIn(ExperimentalForeignApi::class)
    private fun readFileText(path: String): String? {
        val f = fopen(path, "rb") ?: return null
        fseek(f, 0, SEEK_END)
        val size = ftell(f)
        fseek(f, 0, SEEK_SET)
        if (size <= 0) {
            fclose(f)
            return ""
        }
        memScoped {
            val buf = allocArray<ByteVar>(size + 1)
            fread(buf, 1u, size.convert(), f)
            buf[size] = 0.toByte()
            fclose(f)
            return buf.toKString()
        }
    }

    fun loadCard(cardNo: String): CardData {
        if (cardCache.containsKey(cardNo)) {
            return cardCache[cardNo]!!
        }

        // 1. TLA+ 単独定義 (BSCard_*.tla の CardInfo) を最優先で参照 (未ロード・新規追加時は再スキャン)
        val tlaCard = tlaCardMap()[cardNo] ?: tlaCardMap(refresh = true)[cardNo]
        if (tlaCard != null) {
            cardCache[cardNo] = tlaCard
            return tlaCard
        }

        // 探索パス: ~/.bscards/yaml/$cardNo.yaml
        val userHome = getenv("USERPROFILE")?.toKString() ?: getenv("HOME")?.toKString() ?: "C:\\Users\\kyoya"
        val candidates = listOf(
            "$userHome\\.bscards\\yaml\\$cardNo.yaml",
            "$userHome/.bscards/yaml/$cardNo.yaml",
            ".bscards/yaml/$cardNo.yaml",
            "../.bscards/yaml/$cardNo.yaml"
        )

        var yamlText: String? = null
        for (cand in candidates) {
            val text = readFileText(cand)
            if (text != null && text.isNotEmpty()) {
                yamlText = text
                break
            }
        }

        if (yamlText != null) {
            var name = cardNo
            var cost = 3
            var symbols = "緑1"
            var reductionSymbols = "緑1"
            var categoryStr = "スピリット"
            val systems = mutableListOf<String>()
            val lvCosts = mutableListOf<Int>()
            val lvBps = mutableListOf<Int>()
            var imageUrl = "https://www.battlespirits.com/images/cardlist/$cardNo.webp"
            var effect = ""

            var inSideA = false
            var inSystems = false
            var inLvInfo = false

            for (rawLine in yamlText.lines()) {
                val line = rawLine.trim()
                if (line.startsWith("sideA:")) {
                    inSideA = true
                    continue
                }
                if (line.startsWith("sideB:")) {
                    inSideA = false
                    inSystems = false
                    inLvInfo = false
                    continue
                }

                if (inSideA) {
                    if (line.startsWith("name:")) {
                        name = line.substringAfter("name:").trim().trim('"', '\'')
                        inSystems = false
                        inLvInfo = false
                    } else if (line.startsWith("cost:")) {
                        cost = line.substringAfter("cost:").trim().toIntOrNull() ?: 3
                        inSystems = false
                        inLvInfo = false
                    } else if (line.startsWith("symbols:")) {
                        symbols = line.substringAfter("symbols:").trim().trim('"', '\'')
                        inSystems = false
                        inLvInfo = false
                    } else if (line.startsWith("reductionSymbols:")) {
                        reductionSymbols = line.substringAfter("reductionSymbols:").trim().trim('"', '\'')
                        inSystems = false
                        inLvInfo = false
                    } else if (line.startsWith("category:")) {
                        categoryStr = line.substringAfter("category:").trim().trim('"', '\'')
                        inSystems = false
                        inLvInfo = false
                    } else if (line.startsWith("imageUrl:")) {
                        imageUrl = line.substringAfter("imageUrl:").trim().trim('"', '\'')
                        inSystems = false
                        inLvInfo = false
                    } else if (line.startsWith("effect:")) {
                        effect = line.substringAfter("effect:").trim().trim('"', '\'')
                        inSystems = false
                        inLvInfo = false
                    } else if (line.startsWith("systems:")) {
                        inSystems = true
                        inLvInfo = false
                    } else if (line.startsWith("lvInfo:")) {
                        inLvInfo = true
                        inSystems = false
                    } else if (inSystems && line.startsWith("-")) {
                        systems.add(line.substringAfter("-").trim().trim('"', '\''))
                    } else if (inLvInfo && line.startsWith("-")) {
                        // "Lv,必要コア数,BP" 形式。BPを持たないネクサス等は3要素目が無い
                        val lvStr = line.substringAfter("-").trim().trim('"', '\'')
                        val parts = lvStr.split(",")
                        val reqCore = parts.getOrNull(1)?.trim()?.toIntOrNull()
                        if (reqCore != null) {
                            lvCosts.add(reqCore)
                            lvBps.add(parts.getOrNull(2)?.trim()?.toIntOrNull() ?: 0)
                        }
                    }
                }
            }

            val category = when {
                categoryStr.contains("ネクサス") -> CardCategory.NEXUS
                categoryStr.contains("マジック") -> CardCategory.MAGIC
                categoryStr.contains("ブレイヴ") -> CardCategory.BRAVE
                categoryStr.contains("アルティメット") -> CardCategory.ULTIMATE
                else -> CardCategory.SPIRIT
            }

            val card = CardData(
                cardNo = cardNo,
                name = name,
                cost = cost,
                colors = CardColor.fromString(symbols).ifEmpty { listOf(CardColor.GREEN) },
                reductionSymbols = CardColor.fromString(reductionSymbols),
                category = category,
                lvCosts = lvCosts.ifEmpty { if (category == CardCategory.SPIRIT) listOf(1) else listOf(0) },
                lvBps = lvBps,
                symbols = CardColor.fromString(symbols).ifEmpty { listOf(CardColor.GREEN) },
                systems = systems,
                effect = effect
            )
            cardCache[cardNo] = card
            return card
        }

        // カード個別マスタが見つからない場合は、公式カードリストから生成したデータ (OfficialCards.kt) を使う
        val official = OFFICIAL_CARDS[cardNo]
        if (official != null) {
            cardCache[cardNo] = official
            return official
        }

        println("⚠️ カード情報が見つかりません: $cardNo (仮の値で代用。engine/tools/fetch-official-cards.mjs で取得してください)")

        // 汎用フォールバック
        val fallback = CardData(
            cardNo = cardNo,
            name = cardNo,
            cost = 3,
            colors = listOf(CardColor.GREEN),
            reductionSymbols = listOf(CardColor.GREEN),
            category = CardCategory.SPIRIT,
            lvCosts = listOf(1),
            symbols = listOf(CardColor.GREEN),
            systems = listOf("甲魚")
        )
        cardCache[cardNo] = fallback
        return fallback
    }

    private val deckCache = mutableMapOf<String, List<CardData>>()

    fun loadDeck(deckPath: String): List<CardData> {
        reloadTlaCards()
        deckCache[deckPath]?.let { return it }

        val candidates = listOf(
            deckPath,
            "decks/$deckPath",
            "../decks/$deckPath",
            "../BS/BSRust/decks/$deckPath",
            "../../BS/BSRust/decks/$deckPath"
        )

        var text: String? = null
        for (cand in candidates) {
            val t = readFileText(cand)
            if (t != null && t.isNotEmpty()) {
                text = t
                break
            }
        }

        if (text == null) {
            return emptyList()
        }

        val deckCards = parseDeckText(text)
        val immutableDeck = deckCards.toList()
        deckCache[deckPath] = immutableDeck
        return immutableDeck
    }

    /**
     * AI: 現在の YAML 形式 (`cards:` セクション配下の `<カード番号>: <枚数> # <カード名>`, 任意で `tokens:`) のテキストを解析する。
     */
    fun parseDeckText(text: String): List<CardData> {
        val deckCards = mutableListOf<CardData>()
        var inCards = false

        for (rawLine in text.lines()) {
            val line = rawLine.trim()
            if (line.startsWith("cards:")) {
                inCards = true
                continue
            }
            if (line.startsWith("tokens:")) {
                inCards = false
                continue
            }

            if (inCards && line.contains(":")) {
                val commentName = if (line.contains("#")) line.substringAfter("#").trim() else ""
                val cleanLine = if (line.contains("#")) line.substringBefore("#").trim() else line
                val parts = cleanLine.split(":")
                if (parts.size >= 2) {
                    val cardNo = parts[0].trim().trim('"', '\'')
                    val count = parts[1].trim().toIntOrNull() ?: 1
                    if (cardNo.isNotEmpty() && count > 0) {
                        var card = loadCard(cardNo)
                        if (commentName.isNotEmpty() && (card.name == cardNo || card.name.isEmpty())) {
                            card = card.copy(name = commentName)
                            cardCache[cardNo] = card
                        }
                        repeat(count) {
                            deckCards.add(card)
                        }
                    }
                }
            }
        }
        return deckCards.toList()
    }

    /**
     * AI: デッキ指定文字列からカードリストを解決する (YAML定義テキストまたは YAMLファイルパス)。
     */
    fun resolveDeck(spec: String): List<CardData> {
        reloadTlaCards()
        val trimmed = spec.trim()
        if (trimmed.isEmpty()) return emptyList()
        if (trimmed.startsWith("cards:") || trimmed.contains('\n') || trimmed.contains('\r')) {
            return parseDeckText(trimmed)
        }
        return loadDeck(trimmed)
    }
}
