// AI: TLA+ 仕様 (spec/BSEngineChoices.tla) を TLC で評価して局面の選択肢を列挙する。AI 生成。
package bstools.tla

import bstools.model.*
import kotlinx.cinterop.*
import platform.posix.*

/** AI: TLC の PrintT が出力する TLA+ の値 (文字列・整数・真偽値・タプル・集合) */
sealed class TlaValue {
    data class Str(val v: String) : TlaValue()
    data class Num(val v: Long) : TlaValue()
    data class Bool(val v: Boolean) : TlaValue()
    data class Tuple(val items: List<TlaValue>) : TlaValue()
    data class SetV(val items: List<TlaValue>) : TlaValue()

    val str: String get() = (this as Str).v
    val int: Int get() = (this as Num).v.toInt()
    val bool: Boolean get() = (this as Bool).v
    val elems: List<TlaValue> get() = when (this) { is Tuple -> items; is SetV -> items; else -> error("not a collection: $this") }
}

class TlaException(message: String) : Exception(message)

/** AI: TLC 出力の TLA+ 値のパーサー (改行・インデントを含む整形出力に対応) */
object TlaValueParser {
    fun parse(text: String, start: Int): Pair<TlaValue, Int> {
        var i = skipWs(text, start)
        return when {
            text.startsWith("<<", i) -> {
                i += 2
                val items = mutableListOf<TlaValue>()
                i = skipWs(text, i)
                if (text.startsWith(">>", i)) return TlaValue.Tuple(items) to i + 2
                while (true) {
                    val (v, next) = parse(text, i)
                    items.add(v)
                    i = skipWs(text, next)
                    if (text.startsWith(">>", i)) return TlaValue.Tuple(items) to i + 2
                    if (text[i] != ',') throw TlaException("タプルの解析に失敗 (位置 $i)")
                    i++
                }
                @Suppress("UNREACHABLE_CODE") error("unreachable")
            }
            text[i] == '{' -> {
                i++
                val items = mutableListOf<TlaValue>()
                i = skipWs(text, i)
                if (text[i] == '}') return TlaValue.SetV(items) to i + 1
                while (true) {
                    val (v, next) = parse(text, i)
                    items.add(v)
                    i = skipWs(text, next)
                    if (text[i] == '}') return TlaValue.SetV(items) to i + 1
                    if (text[i] != ',') throw TlaException("集合の解析に失敗 (位置 $i)")
                    i++
                }
                @Suppress("UNREACHABLE_CODE") error("unreachable")
            }
            text[i] == '"' -> {
                val sb = StringBuilder()
                i++
                while (text[i] != '"') {
                    if (text[i] == '\\' && i + 1 < text.length) { sb.append(text[i + 1]); i += 2 } else { sb.append(text[i]); i++ }
                }
                TlaValue.Str(sb.toString()) to i + 1
            }
            text.startsWith("TRUE", i) -> TlaValue.Bool(true) to i + 4
            text.startsWith("FALSE", i) -> TlaValue.Bool(false) to i + 5
            text[i] == '-' || text[i].isDigit() -> {
                var j = i + 1
                while (j < text.length && text[j].isDigit()) j++
                TlaValue.Num(text.substring(i, j).toLong()) to j
            }
            else -> throw TlaException("未対応の値 (位置 $i): ${text.substring(i, minOf(text.length, i + 30))}")
        }
    }

    private fun skipWs(text: String, start: Int): Int {
        var i = start
        while (i < text.length && text[i].isWhitespace()) i++
        return i
    }

    /** AI: `<<"TAG", 値>>` の形で PrintT された値をすべて取り出す */
    fun extractTagged(output: String, tag: String): List<TlaValue> {
        val result = mutableListOf<TlaValue>()
        val needle = "\"$tag\""
        var from = 0
        while (true) {
            val pos = output.indexOf(needle, from)
            if (pos < 0) break
            val open = output.lastIndexOf("<<", pos)
            if (open < 0 || output.substring(open + 2, pos).isNotBlank()) { from = pos + needle.length; continue }
            val (v, end) = parse(output, open)
            result.add((v as TlaValue.Tuple).items[1])
            from = end
        }
        return result
    }
}

/**
 * AI: TLC 実行環境と局面→TLA+ モジュール変換。
 * AI: java は [javaCommand] (既定 PATH 上の java)、tla2tools.jar は [jarPath] → 環境変数 TLA2TOOLS_JAR → `mise where http:tla2tools` の順に探す。
 * AI: 仕様ファイルは [specDir] → 環境変数 BS_TLA_SPEC_DIR → カレントから親へ `tlaengine/spec` を探す。
 */
@OptIn(ExperimentalForeignApi::class)
object TlaChoiceEngine {
    var javaCommand: String = "java"
    var jarPath: String? = null
    var specDir: String? = null
    var workDir: String? = null
    /** 直近の TLC 実行時間 (ms) と選択肢数 */
    var lastElapsedMs: Long = 0
    var lastChoiceCount: Int = 0
    var runCount: Long = 0

    private const val SPEC = "BSEngineChoices"
    private const val STATE = "BSEngineState"
    private const val CARD_RULES = "BSCardRules"
    /**
     * AI: 仕様ディレクトリの .tla / .cfg 一式 (トップ・基本ルール・カード共通・カードごとのルール BSCard_*.tla・TLC 設定)。
     * AI: BSCardRules.tla と BSEngineState.tla は実行時に動的生成するためコピー対象から除外する。
     */
    private fun specFiles(dir: String): List<String> {
        val d = opendir(dir) ?: throw TlaException("仕様ディレクトリを開けません: $dir")
        val names = mutableListOf<String>()
        try {
            while (true) {
                val ent = readdir(d) ?: break
                val name = ent.pointed.d_name.toKString()
                if (name.endsWith(".tla") || name.endsWith(".cfg")) names.add(name)
            }
        } finally {
            closedir(d)
        }
        if ("$SPEC.tla" !in names) throw TlaException("$SPEC.tla がありません: $dir")
        return names.filter { it != "$STATE.tla" && it != "$CARD_RULES.tla" }.sorted()
    }

    // ---------------- 局面 → TLA+ モジュール ----------------

    /** AI: TLA+ 1.8.0 の文字列リテラル (UTF-8 直接表現。'\', '"', 制御文字のみエスケープ) */
    private fun q(s: String): String {
        val sb = StringBuilder("\"")
        for (ch in s) {
            when {
                ch == '\\' -> sb.append("\\\\")
                ch == '"' -> sb.append("\\\"")
                ch == '\n' -> sb.append("\\n")
                ch == '\r' -> sb.append("\\r")
                ch == '\t' -> sb.append("\\t")
                ch.code < 0x20 -> sb.append(' ')
                else -> sb.append(ch)
            }
        }
        return sb.append('"').toString()
    }

    private fun bool(b: Boolean): String = if (b) "TRUE" else "FALSE"

    private fun colorRecord(colors: List<CardColor>): String =
        CardColor.entries.joinToString(", ", "[", "]") { c -> "${c.name} |-> ${colors.count { it == c }}" }

    /** AI: 系統名集合 (TLA+ 1.8.0 UTF-8 日本語文字列をそのまま書き出す) */
    private fun systemsSet(systems: List<String>): String = systems.joinToString(", ", "{", "}") { q(it) }

    private fun kindOf(category: CardCategory): String = when (category) {
        CardCategory.SPIRIT -> "spirit"
        CardCategory.NEXUS -> "nexus"
        CardCategory.MAGIC -> "magic"
        CardCategory.BRAVE -> "brave"
        CardCategory.ULTIMATE -> "ultimate"
    }

    private fun fieldRecord(f: FieldCard, pos: Int): String {
        val redColors = OFFICIAL_CARDS[f.cardNo]?.reductionSymbols ?: emptyList()
        return "[id |-> ${q(f.instanceId)}, pos |-> $pos, cardNo |-> ${q(f.cardNo)}, name |-> ${q(f.name)}, kind |-> ${q(kindOf(f.category))}, " +
            "cost |-> ${f.cost}, red |-> ${colorRecord(redColors)}, minPlace |-> ${f.lvCosts.firstOrNull() ?: 0}, " +
            "cores |-> [n |-> ${f.cores.normal}, s |-> ${f.cores.soul}], lvCosts |-> ${f.lvCosts.joinToString(", ", "<<", ">>")}, " +
            "shinkai |-> ${bool(f.shinkai)}, sym |-> ${colorRecord(f.baseSymbols)}, exh |-> ${bool(f.isExhausted)}, " +
            "soulState |-> ${bool(f.isSoulState)}, tenshin |-> ${bool(f.tenshinBp > 0)}, contract |-> ${bool(f.isContract)}, " +
            "systems |-> ${systemsSet(f.systems)}]"
    }

    /** AI: 選択するプレイヤー P (と相手 O) 視点の局面を BSEngineState モジュールとして書き出す */
    fun stateModule(state: GameState): String {
        val p = state.choosingPlayer
        val o = state.notChoosingPlayer
        val firstIdx = p.hand.indices.distinctBy { p.hand[it].cardNo }.toSet()
        val hand = p.hand.indices.map { idx ->
            val c = p.hand[idx]
            "[hidx |-> $idx, first |-> ${bool(idx in firstIdx)}, cardNo |-> ${q(c.cardNo)}, name |-> ${q(c.name)}, kind |-> ${q(kindOf(c.category))}, " +
                "cost |-> ${c.cost}, red |-> ${colorRecord(c.reductionSymbols)}, minPlace |-> ${c.lvCosts.firstOrNull() ?: 0}, " +
                "flash |-> ${bool(EffectTiming.FLASH in c.timings)}, systems |-> ${systemsSet(c.systems)}]"
        }
        val opened = state.openedCards.indices.map { idx ->
            val c = state.openedCards[idx]
            "[oidx |-> $idx, cardNo |-> ${q(c.cardNo)}, name |-> ${q(c.name)}, kind |-> ${q(kindOf(c.category))}, " +
                "cost |-> ${c.cost}, systems |-> ${systemsSet(c.systems)}]"
        }
        val field = p.field.mapIndexed { i, f -> fieldRecord(f, i) }
        val oppField = o.field.mapIndexed { i, f -> fieldRecord(f, i) }
        return buildString {
            appendLine("---- MODULE $STATE ----")
            appendLine("\\* AI: tlaengine が自動生成した局面 (選択するプレイヤー P の視点、相手 O)")
            appendLine("Colors == ${CardColor.entries.joinToString(", ", "{", "}") { q(it.name) }}")
            appendLine("StepName == ${q(state.step.name)}")
            appendLine("MustBlockId == ${q(state.mustBlockInstanceId ?: "NONE")}")
            appendLine("ActiveIsP == ${bool(state.activePlayerId == p.playerId)}")
            appendLine("PIdStr == ${q(p.playerId.toString())}")
            appendLine("PDeckSize == ${p.deck.size}")
            appendLine("OLife == ${o.life}")
            val pendings = state.choosingPlayerPendingEffects()
            val firstPe = pendings.firstOrNull()
            val firstPeCardNo = firstPe?.let { pe -> pe.cardNo ?: p.field.find { it.instanceId == pe.cardInstanceId }?.cardNo }
            val pendingSetStr = pendings.joinToString(", ") { pe ->
                val cno = pe.cardNo ?: p.field.find { it.instanceId == pe.cardInstanceId }?.cardNo ?: "NONE"
                "[card |-> ${q(pe.cardInstanceId)}, cardNo |-> ${q(cno)}, type |-> ${q(pe.effectType)}]"
            }
            appendLine("UsedOnce == ${state.usedOncePerTurnEffects.sorted().joinToString(", ", "{", "}") { q(it) }}")
            appendLine("PendingCard == ${q(firstPe?.cardInstanceId ?: "NONE")}")
            appendLine("PendingCardNo == ${q(firstPeCardNo ?: "NONE")}")
            appendLine("PendingType == ${q(firstPe?.effectType ?: "NONE")}")
            appendLine("Pendings == {$pendingSetStr}")
            appendLine("Opened == ${opened.joinToString(",\n            ", "{", "}")}")
            appendLine("P == [reserve |-> [n |-> ${p.reserve.normal}, s |-> ${p.reserve.soul}],")
            appendLine("      hand |-> ${hand.joinToString(",\n               ", "{", "}")},")
            appendLine("      field |-> ${field.joinToString(",\n                ", "{", "}")}]")
            appendLine("O == [field |-> ${oppField.joinToString(",\n                ", "{", "}")}]")
            appendLine("====")
        }
    }

    // ---------------- ファイル・プロセス ----------------

    private fun env(name: String): String? = getenv(name)?.toKString()?.takeIf { it.isNotBlank() }

    private fun readText(path: String): String? {
        val f = fopen(path, "rb") ?: return null
        try {
            val sb = StringBuilder()
            memScoped {
                val buf = allocArray<ByteVar>(65536)
                while (true) {
                    val n = fread(buf, 1u, 65536u, f).toInt()
                    if (n <= 0) break
                    sb.append(buf.readBytes(n).decodeToString())
                }
            }
            return sb.toString()
        } finally {
            fclose(f)
        }
    }

    private fun writeText(path: String, text: String) {
        val f = fopen(path, "wb") ?: throw TlaException("書き込めません: $path")
        try {
            val bytes = text.encodeToByteArray()
            if (bytes.isNotEmpty()) bytes.usePinned { fwrite(it.addressOf(0), 1u, bytes.size.convert(), f) }
        } finally {
            fclose(f)
        }
    }

    private fun exists(path: String): Boolean = access(path, F_OK) == 0

    /** AI: コマンドを実行し標準出力 (2>&1 で標準エラーも) を返す。cmd.exe の引用符処理のため全体を引用符で囲む */
    fun runCommand(command: String): String {
        val pipe = _popen("\"$command\"", "r") ?: throw TlaException("プロセスを起動できません: $command")
        val sb = StringBuilder()
        memScoped {
            val buf = allocArray<ByteVar>(8192)
            while (fgets(buf, 8192, pipe) != null) sb.append(buf.toKString())
        }
        _pclose(pipe)
        return sb.toString()
    }

    fun resolveJar(): String? {
        jarPath?.let { return it }
        env("TLA2TOOLS_JAR")?.let { if (exists(it)) { jarPath = it; return it } }
        val dir = runCatching { runCommand("mise where http:tla2tools 2>NUL").trim().lines().lastOrNull()?.trim() }.getOrNull()
        if (!dir.isNullOrEmpty()) {
            val jar = "$dir\\tla2tools.jar"
            if (exists(jar)) { jarPath = jar; return jar }
        }
        return null
    }

    fun resolveSpecDir(): String? {
        specDir?.let { return it }
        env("BS_TLA_SPEC_DIR")?.let { if (exists("$it\\$SPEC.tla")) { specDir = it; return it } }
        val cwd = memScoped {
            val buf = allocArray<ByteVar>(1024)
            getcwd(buf, 1024)?.toKString()
        } ?: "."
        var dir = cwd
        repeat(6) {
            for (cand in listOf("$dir\\tlaengine\\spec", "$dir\\spec", "$dir\\BSRuleEngineServer_TLA\\tlaengine\\spec")) {
                if (exists("$cand\\$SPEC.tla")) { specDir = cand; return cand }
            }
            val parent = dir.substringBeforeLast('\\', "")
            if (parent.isEmpty() || parent == dir) return null
            dir = parent
        }
        return null
    }

    private fun resolveWorkDir(): String {
        workDir?.let { return it }
        val base = (env("TEMP") ?: env("TMP") ?: ".").replace('/', '\\')
        val dir = "$base\\bs_tla_${getpid()}"
        if (!exists(dir)) mkdir(dir)
        workDir = dir
        return dir
    }

    /**
     * AI: `specDir` 内の全 `BSCard_*.tla` を自動発見して [CARD_RULES] モジュールを生成する。
     * AI: 新規カードは `BSCard_<cardNo>.tla` を1ファイル置くだけで自動的に組み込まれる。
     */
    fun generateCardRulesModule(specDir: String): String {
        val d = opendir(specDir) ?: throw TlaException("仕様ディレクトリを開けません: $specDir")
        val cardFiles = mutableListOf<String>()
        try {
            while (true) {
                val ent = readdir(d) ?: break
                val name = ent.pointed.d_name.toKString()
                if (name.startsWith("BSCard_") && name.endsWith(".tla")) cardFiles.add(name)
            }
        } finally {
            closedir(d)
        }
        val mods = cardFiles.sorted()
        val instances = mutableListOf<String>()
        val cardInfoRefs = mutableListOf<String>()
        val pendingRefs = mutableListOf<String>()
        val stepStartRefs = mutableListOf<String>()
        val choiceRefs = mutableListOf<String>()
        val replacedRefs = mutableListOf<String>()
        val triggerRefs = mutableListOf<String>()

        val pendingRe = Regex("(?m)^Pending\\s*==")
        val stepStartRe = Regex("(?m)^StepStart\\s*==")
        val choicesRe = Regex("(?m)^Choices\\s*==")
        val replacedRe = Regex("(?m)^Replaced\\s*==")
        val triggersRe = Regex("(?m)^Triggers\\s*==")

        mods.forEachIndexed { idx, file ->
            val modName = file.removeSuffix(".tla")
            val alias = "M$idx"
            val src = readText("$specDir\\$file") ?: readText("$specDir/$file")
                ?: throw TlaException("読めません: $specDir\\$file")
            val clean = CardLoader.stripTlaComments(src)
            instances.add("LOCAL $alias == INSTANCE $modName")
            cardInfoRefs.add("$alias!CardInfo")
            if (pendingRe.containsMatchIn(clean)) pendingRefs.add("$alias!Pending")
            if (stepStartRe.containsMatchIn(clean)) stepStartRefs.add("$alias!StepStart")
            if (choicesRe.containsMatchIn(clean)) choiceRefs.add("$alias!Choices")
            if (replacedRe.containsMatchIn(clean)) replacedRefs.add("$alias!Replaced")
            if (triggersRe.containsMatchIn(clean)) triggerRefs.add("$alias!Triggers")
        }

        val infoSet = if (cardInfoRefs.isEmpty()) "{}" else cardInfoRefs.joinToString(", ", "{ ", " }")
        val pendingExpr = (listOf("ContractLeaveChoices") + pendingRefs).joinToString(" \\cup ")
        val stepStartExpr = stepStartRefs.ifEmpty { listOf("{}") }.joinToString(" \\cup ")
        val choicesExpr = choiceRefs.ifEmpty { listOf("{}") }.joinToString(" \\cup ")
        val replacedExpr = replacedRefs.ifEmpty { listOf("{}") }.joinToString(" \\cup ")
        val triggersExpr = triggerRefs.ifEmpty { listOf("{}") }.joinToString(" \\cup ")

        return buildString {
            appendLine("---- MODULE $CARD_RULES ----")
            appendLine("\\* AI: tlaengine が BSCard_*.tla を走査して自動生成するモジュール")
            appendLine("EXTENDS BSCardCommon, BSCardSchema")
            appendLine()
            instances.forEach { appendLine(it) }
            appendLine()
            appendLine("AllCardInfos == $infoSet")
            appendLine("CardInfoOf(no) == CHOOSE c \\in AllCardInfos : c.cardNo = no")
            appendLine("CardSchemaValid ==")
            appendLine("  /\\ \\A c \\in AllCardInfos : CardInfoInvariant(c)")
            appendLine("  /\\ Cardinality({ c.cardNo : c \\in AllCardInfos }) = ${mods.size}")
            appendLine("ASSUME CardSchemaValid")
            appendLine()
            appendLine("PendingChoices == $pendingExpr")
            appendLine("StepStartChoices == $stepStartExpr")
            appendLine("CardChoices == $choicesExpr")
            appendLine("CardReplaced == $replacedExpr")
            appendLine("CardTriggers == $triggersExpr")
            appendLine("====")
        }
    }

    /** AI: TLC を実行し、その出力を返す */
    fun runTlc(state: GameState): String {
        val jar = resolveJar() ?: throw TlaException("tla2tools.jar が見つかりません (TLA2TOOLS_JAR を設定するか mise で http:tla2tools を導入)")
        val spec = resolveSpecDir() ?: throw TlaException("$SPEC.tla が見つかりません (BS_TLA_SPEC_DIR を設定)")
        val wd = resolveWorkDir()
        // AI: トップモジュールと、基本ルール・カード共通・カードごとのルール BSCard_*.tla を作業ディレクトリへ写す
        for (file in specFiles(spec)) {
            writeText("$wd\\$file", readText("$spec\\$file") ?: throw TlaException("読めません: $spec\\$file"))
        }
        writeText("$wd\\$CARD_RULES.tla", generateCardRulesModule(spec))
        writeText("$wd\\$STATE.tla", stateModule(state))
        // AI: 作業ディレクトリへ移動して相対名で起動 (設定は既定の BSEngineChoices.cfg)。
        // AI: TLC のメタディレクトリ名は秒単位の時刻なので、連続実行で衝突しないよう実行ごとに親ディレクトリを分ける
        val cmd = "cd /d \"$wd\" && \"$javaCommand\" -Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8 -Dstderr.encoding=UTF-8 " +
            "-XX:+UseSerialGC -XX:TieredStopAtLevel=1 -Xss16m -cp \"$jar\" tlc2.TLC " +
            "-nowarning -workers 1 -cleanup -metadir m$runCount $SPEC.tla 2>&1"
        val mark = kotlin.time.TimeSource.Monotonic.markNow()
        val out = runCommand(cmd)
        lastElapsedMs = mark.elapsedNow().inWholeMilliseconds
        runCount++
        return out
    }

    /** AI: TLC が列挙した選択肢 (BSCHOICE) とカードトリガ (BSTRIGGER: <<event, key, effectCmd>>) */
    fun choicesAndTriggers(state: GameState): Pair<List<TlaValue>, Map<Pair<String, String>, List<String>>> {
        val out = runTlc(state)
        val count = TlaValueParser.extractTagged(out, "BSCOUNT").firstOrNull()?.int
            ?: throw TlaException("TLC の出力に選択肢数がありません:\n" + out.takeLast(2000))
        val choices = TlaValueParser.extractTagged(out, "BSCHOICE")
        if (choices.size != count) throw TlaException("TLC の選択肢数 ($count) と出力件数 (${choices.size}) が一致しません")
        val triggers = TlaValueParser.extractTagged(out, "BSTRIGGER")
            .groupBy({ it.elems[0].str to it.elems[1].str }, { it.elems[2].str })
        lastChoiceCount = count
        return choices to triggers
    }

    /** AI: TLC が列挙した選択肢 (TLA+ のタプル) */
    fun choices(state: GameState): List<TlaValue> = choicesAndTriggers(state).first
}

private fun joinTriggers(triggers: Map<Pair<String, String>, List<String>>, event: String, key: String, extra: String? = null): String? {
    val parts = buildList {
        if (!extra.isNullOrBlank() && extra != "NONE") add(extra)
        triggers[event to key]?.forEach { if (it.isNotBlank() && it != "NONE") add(it) }
    }
    return if (parts.isEmpty()) null else parts.joinToString(";")
}

/** AI: TLC の選択肢タプル1件を、Kotlin エンジンと同じ形式の [GameAction] に変換する */
fun tlaChoiceToAction(
    state: GameState,
    choice: TlaValue,
    triggers: Map<Pair<String, String>, List<String>> = emptyMap()
): GameAction {
    val p = state.choosingPlayer
    val e = choice.elems
    val sources = coreSources(p)
    return when (e[0].str) {
        "PLAY" -> {
            val handIdx = e[1].int
            val card = p.hand[handIdx]
            val cost = e[2].int
            val place = e[3].int
            val take = e[4].elems.associate { it.elems[0].str to it.elems[1].int }
            val dist = sources.map { take[it.id] ?: 0 }
            val soulSrc = e[5].str.takeIf { it != "NONE" }
            val soulPlaced = e[6].str == "place"
            val (type, category) = if (state.step == Step.FLASH_TIMING) "USE_MAGIC" to flashMagicCategory(card)
                                   else mainPlayTypeAndCategory(state, card)
            val base = buildPlayAction(card, handIdx, category, type, cost, place, sources, dist, soulSrc, soulPlaced)
            val trigEvent = if (type == "USE_MAGIC") "MAGIC" else "SUMMON"
            val trig = joinTriggers(triggers, trigEvent, card.cardNo)
            if (trig != null) base.copy(tlaEffect = trig) else base
        }
        "MOVE" -> {
            val src = sources.first { it.id == e[1].str }
            val to = e[2].str
            buildCoreMoveAction(src, to, coreDestinationLabel(p, to), e[3].int, e[4].int)
        }
        "SWAP" -> {
            val src = sources.first { it.id == e[1].str }
            val to = e[2].str
            buildCoreSwapAction(src, to, coreDestinationLabel(p, to))
        }
        "ATTACK" -> {
            val attacker = p.field.first { it.instanceId == e[1].str }
            val base = buildAttackAction(state, attacker)
            val trig = joinTriggers(triggers, "ATTACK", attacker.instanceId)
            if (trig != null) base.copy(tlaEffect = trig) else base
        }
        "BLOCK" -> {
            val blocker = p.field.first { it.instanceId == e[1].str }
            val base = buildBlockAction(state, blocker, forced = e[2].bool)
            val trig = joinTriggers(triggers, "BLOCK", blocker.instanceId)
            if (trig != null) base.copy(tlaEffect = trig) else base
        }
        "PASS_BLOCK" -> buildPassBlockAction(state)
        "PASS_FLASH" -> buildPassFlashAction(state)
        else -> cardChoiceToAction(state, choice, triggers)
    }
}

/**
 * AI: カード固有ルール (BSCardRules.tla) の選択肢を [GameAction] に変換する (CardScript 非依存)。
 */
fun cardChoiceToAction(
    state: GameState,
    choice: TlaValue,
    triggers: Map<Pair<String, String>, List<String>> = emptyMap()
): GameAction {
    val p = state.choosingPlayer
    val opp = state.notChoosingPlayer
    val e = choice.elems
    val tag = e[0].str
    fun target(v: TlaValue): String? = v.str.takeIf { it != "NONE" }
    fun fieldCard(id: String) = p.field.firstOrNull { it.instanceId == id } ?: throw TlaException("$tag: フィールドに $id がありません")
    fun opLabel(op: String): String = when {
        op.contains("HEAVY_EXHAUST") -> "重疲労させる"
        op.contains("EXHAUST") -> "疲労させる"
        op.contains("REFRESH") -> "回復させる"
        op.contains("FORCE_BLOCK") -> "疲労ブロック強制"
        op.contains("VOID_CORE:TARGET") -> "ボイドからコアを置く"
        op.contains("VOID_CORE:Reserve") -> "ボイドからコアをリザーブに置く"
        op.contains("DEPLOY_OPENED") -> "オープンしたカードを召喚/配置する"
        op.contains("RETURN_OPENED") -> "召喚/配置せずデッキ下に戻す"
        op.contains("TENSHIN:") -> "【転神】このターンの間、コア3個をボイドに置き BP3000 のスピリットとしても扱う"
        op.contains("MILL_CHARGE:") -> "《真・神託》デッキ上3枚をトラッシュに置き、対象カードにつきコア+1"
        op.contains("OPP_LIFE_TO_RESERVE:") -> "コア3個をボイドに置き、相手のライフ1個をリザーブへ"
        op == "ENTER_SOUL_STATE" -> "魂状態にしてフィールドに残す"
        op == "SEND_TO_TRASH" -> "トラッシュに置く"
        op == "NONE" -> "指定しない"
        else -> op
    }

    return when (tag) {
        "CARD_REVIVE_DEPLOY" -> {
            val fc = fieldCard(e[1].str)
            val cardData = OFFICIAL_CARDS[fc.cardNo] ?: CardData(
                cardNo = fc.cardNo, name = fc.name, cost = fc.cost, colors = fc.colors,
                category = fc.category, lvCosts = fc.lvCosts, symbols = fc.baseSymbols,
                systems = fc.systems, lvBps = fc.lvBps, shinkai = fc.shinkai, isContract = fc.isContract
            )
            val sources = coreSources(p)
            val take = e[4].elems.associate { it.elems[0].str to it.elems[1].int }
            val dist = sources.map { take[it.id] ?: 0 }
            val prefix = if (state.step == Step.MAIN_2) "[第2メイン] " else ""
            val base = buildPlayAction(
                cardData, -1, "🌟【${prefix}復活配置】 ${fc.displayName}", "REVIVE_DEPLOY",
                e[2].int, e[3].int, sources, dist, target(e[5]), e[6].str == "place"
            ).copy(targetInstanceId = fc.instanceId)
            val combined = joinTriggers(triggers, "SUMMON", fc.cardNo, e[7].str)
            if (combined != null) base.copy(tlaEffect = combined) else base
        }
        "CARD_FLASH_SUMMON" -> {
            // リザーブのコアのみでフラッシュ召喚
            val handIdx = e[1].int
            val card = p.hand[handIdx]
            val sources = listOf(CoreSource("Reserve", "R", p.reserve.normal, p.reserve.soul, p.reserve.total, keep = 0))
            val take = e[4].elems.associate { it.elems[0].str to it.elems[1].int }
            val base = buildPlayAction(card, handIdx, "⚡【フラッシュ召喚】 ${card.name}", "FLASH_SUMMON", e[2].int, e[3].int,
                sources, sources.map { take[it.id] ?: 0 }, target(e[5]), e[6].str == "place")
            val trig = joinTriggers(triggers, "SUMMON", card.cardNo)
            if (trig != null) base.copy(tlaEffect = trig) else base
        }
        "CARD_SOUL_MAGIC" -> {
            // AI: 《ソウルマジック》: ソウルコア1個のみでマジックを使用
            val handIdx = e[1].int
            val card = p.hand[handIdx]
            val sources = coreSources(p)
            val category = if (state.step == Step.FLASH_TIMING) flashMagicCategory(card)
                           else mainPlayTypeAndCategory(state, card).second
            val base = buildPlayAction(card, handIdx, category, "USE_MAGIC", 1, 0, sources, List(sources.size) { 0 }, e[2].str, soulPlaced = false)
            val trig = joinTriggers(triggers, "MAGIC", card.cardNo)
            if (trig != null) base.copy(tlaEffect = trig) else base
        }
        "CARD_ATTACK_EFFECT" -> {
            val attacker = fieldCard(e[1].str)
            val tid = target(e[2])
            val op = e[3].str
            val combinedOp = joinTriggers(triggers, "ATTACK", attacker.instanceId, op) ?: op
            val tgt = tid?.let { id -> opp.field.find { it.instanceId == id } }
            val detail = if (tgt != null) {
                "${attacker.displayName} でアタック宣言 ➔ 指定: ${tgt.displayName} (${opLabel(op)}, Lv${attacker.level}, BP${attacker.effectiveBp(state, isAttackingHypothetical = true)})"
            } else {
                "${attacker.displayName} でアタック宣言 (指定なし, Lv${attacker.level}, BP${attacker.effectiveBp(state, isAttackingHypothetical = true)})"
            }
            GameAction(
                index = 0,
                type = "ATTACK",
                category = "🗡️【アタック】 ${attacker.displayName}",
                detail = detail,
                targetInstanceId = attacker.instanceId,
                effectTargetId = tid,
                tlaEffect = combinedOp
            )
        }
        "CARD_FIELD_EFFECT" -> {
            val src = fieldCard(e[1].str)
            val handIdx = e[2].int
            val op = e[3].str
            val hc = p.hand[handIdx]
            GameAction(
                index = 0,
                type = "ACTIVATE_FIELD",
                category = "🔮【起動：メイン】 ${src.displayName}",
                detail = "手札の「${hc.name}」(コスト${hc.cost}) をオープンしてデッキ下に戻し、1枚ドロー",
                targetInstanceId = src.instanceId,
                handIndex = handIdx,
                tlaEffect = op
            )
        }
        "CARD_STEP_START_EFFECT" -> {
            val src = fieldCard(e[1].str)
            val op = e[2].str
            GameAction(
                index = 0,
                type = "STEP_START_EFFECT",
                category = "🌀【効果発揮】 ${src.displayName}",
                detail = opLabel(op),
                targetInstanceId = src.instanceId,
                tlaEffect = op
            )
        }
        "CARD_FLASH_EFFECT_OP" -> {
            val self = fieldCard(e[1].str)
            val tid = target(e[2])
            val op = e[3].str
            val combinedOp = if (tid != null && op.contains("REFRESH")) {
                joinTriggers(triggers, "REFRESH", tid, op) ?: op
            } else op
            val tgt = tid?.let { id -> p.field.find { it.instanceId == id } ?: opp.field.find { it.instanceId == id } }
            GameAction(
                index = 0,
                type = "FLASH_EFFECT",
                category = "🌀【起動：フラッシュ】 ${self.displayName}",
                detail = if (tgt != null) "「${tgt.displayName}」を${opLabel(op)}" else opLabel(op),
                targetInstanceId = self.instanceId,
                effectTargetId = tid,
                tlaEffect = combinedOp
            )
        }
        "CARD_PENDING_EFFECT" -> {
            val srcId = e[1].str
            val pType = e[2].str
            val activePendings = state.choosingPlayerPendingEffects()
            val pending = activePendings.find { it.cardInstanceId == srcId && it.effectType == pType }
                ?: activePendings.firstOrNull()
                ?: throw TlaException("$tag: 未解決効果がありません ($srcId:$pType)")
            val fieldSrc = p.field.find { it.instanceId == srcId }
            val cardName = fieldSrc?.displayName
                ?: pending.cardNo?.let { OFFICIAL_CARDS[it]?.name }
                ?: pending.cardNo
                ?: srcId
            val tid = target(e[3])
            val op = e[4].str
            val combinedOp = when {
                tid != null && op.contains("REFRESH") -> joinTriggers(triggers, "REFRESH", tid, op) ?: op
                op == "DEPLOY_OPENED" -> {
                    val oidx = tid?.toIntOrNull()
                    val oc = oidx?.let { state.openedCards.getOrNull(it) }
                    oc?.let { joinTriggers(triggers, "SUMMON", it.cardNo, op) } ?: op
                }
                else -> op
            }
            val detail = when {
                op == "DEPLOY_OPENED" -> {
                    val oidx = tid?.toIntOrNull()
                    val oc = oidx?.let { state.openedCards.getOrNull(it) }
                    "オープンした「${oc?.name ?: tid}」を召喚/配置する"
                }
                op == "RETURN_OPENED" -> "召喚/配置せずデッキ下に戻す"
                op == "ENTER_SOUL_STATE" -> "魂状態にしてフィールドに残す"
                op == "SEND_TO_TRASH" -> "トラッシュに置く"
                op.contains("MILL_CHARGE:") -> "《真・神託》デッキ上3枚をトラッシュに置き、対象カード1枚につきコア+1"
                op.contains("OPP_LIFE_TO_RESERVE:") -> {
                    val payCard = tid?.let { id -> p.field.find { it.instanceId == id } }
                    "${payCard?.displayName ?: cardName} のコア3個をボイドに置き、相手ライフ1個をリザーブへ"
                }
                tid == null -> if (activePendings.size > 1) "${cardName}: 指定しない" else "指定しない"
                else -> {
                    val targetCard = opp.field.find { it.instanceId == tid } ?: p.field.find { it.instanceId == tid }
                    "${targetCard?.displayName ?: tid} を${opLabel(op)}"
                }
            }
            GameAction(
                index = 0,
                type = "RESOLVE_PENDING_EFFECT",
                category = "✨【効果解決】 $cardName",
                detail = detail,
                targetInstanceId = srcId,
                effectTargetId = tid,
                tlaEffect = combinedOp,
                pendingEffectType = pType
            )
        }
        else -> throw TlaException("未知の選択肢: $choice")
    }
}

/** AI: 表示順 (Kotlin エンジンの列挙順に合わせる): 未解決/開始時効果 → プレイ → コア移動 → コア交換 → 起動効果 → アタック → ブロック → フラッシュ効果 → パス */
private fun orderKey(choice: TlaValue, fieldPos: Map<String, Int>): List<Int> {
    val e = choice.elems
    return when (e[0].str) {
        "CARD_PENDING", "CARD_STEP_START", "CARD_STEP_START_EFFECT" -> listOf(0, 0, 0)
        "CARD_PENDING_EFFECT" -> listOf(0, fieldPos[e[1].str] ?: 999, if (e[3].str != "NONE") 0 else 1)
        "PLAY" -> listOf(1, e[1].int, e[3].int)
        "CARD_REVIVE_DEPLOY" -> listOf(1, 1, e[3].int)
        "CARD_SOUL_MAGIC" -> listOf(1, e[1].int, 0)
        "MOVE" -> listOf(2, 0, 0)
        "SWAP" -> listOf(3, 0, 0)
        "CARD_FIELD", "CARD_FIELD_EFFECT" -> listOf(4, e[2].int, 0)
        "ATTACK", "CARD_ATTACK", "CARD_ATTACK_EFFECT" -> listOf(5, 0, 0)
        "BLOCK" -> listOf(6, 0, 0)
        "PASS_BLOCK" -> listOf(7, 0, 0)
        "CARD_FLASH_SUMMON" -> listOf(8, e[1].int, e[3].int)
        "CARD_FLASH_EFFECT", "CARD_FLASH_EFFECT_OP" -> listOf(9, 0, 0)
        else -> listOf(10, 0, 0)
    }
}

private val orderComparator = Comparator<List<Int>> { a, b ->
    for (i in a.indices) { val c = a[i].compareTo(b[i]); if (c != 0) return@Comparator c }
    0
}

/**
 * AI: `--actions tla`: 基本ルール (BSEngineRules.tla) とカード固有ルール (BSCardRules.tla) の選択肢をすべて TLA+ (TLC) で列挙する。
 * AI: 未解決効果・ステップ開始時効果の優先も TLA+ 側 (BSEngineChoices.tla の Choices) で決める。Kotlin は表示形式への変換のみ。
 */
fun enumerateTlaActions(state: GameState): List<GameAction> {
    if (state.winner != null) return emptyList()
    val enumerable = setOf(Step.MAIN, Step.MAIN_2, Step.ATTACK_DECLARATION, Step.FLASH_TIMING, Step.BLOCK_DECLARATION)
    if (state.step !in enumerable && state.allPendingEffects().isEmpty()) return emptyList()

    var pair = TlaChoiceEngine.choicesAndTriggers(state)
    // AI: 選択肢が0件になった無効な未解決効果は除外し、残りが無ければ通常選択肢を再列挙する
    val activePendings = state.choosingPlayerPendingEffects()
    if (activePendings.isNotEmpty()) {
        val produced = pair.first.filter { it.elems[0].str == "CARD_PENDING_EFFECT" }
            .map { it.elems[1].str to it.elems[2].str }
            .toSet()
        for (pe in activePendings) {
            if ((pe.cardInstanceId to pe.effectType) !in produced) {
                state.removePendingEffect(pe.cardInstanceId, pe.effectType)
            }
        }
        if (state.choosingPlayerPendingEffects().isEmpty()) {
            pair = TlaChoiceEngine.choicesAndTriggers(state)
        }
    }
    val (rawChoices, triggers) = pair
    val fieldPos = state.choosingPlayer.field.withIndex().associate { it.value.instanceId to it.index }
    val choices = rawChoices.sortedWith(compareBy(orderComparator) { orderKey(it, fieldPos) })
    val acts = choices.map { tlaChoiceToAction(state, it, triggers) }
    return markRepetitions(state, acts.mapIndexed { i, a -> a.copy(index = i + 1) })
}
