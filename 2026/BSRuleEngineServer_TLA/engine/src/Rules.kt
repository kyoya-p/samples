package bstools.model

import kotlinx.serialization.Serializable

/**
 * バトルスピリッツ スタンダード 総合ルール Ver.1.0 に基づく共通ルール判定。
 *
 * GameServer (選択肢列挙) と Playmats (WebUI) の双方がここを参照することで、
 * 同じ局面に対して両者が別々のルールを適用してしまうのを防ぐ。
 */

/** 初期手札の枚数 (総合ルール 6-2-1-5: 各プレイヤーはデッキからカードを4枚ドローする) */
const val INITIAL_HAND_SIZE = 4

/** 自分のフィールドにあるシンボルを色別に集計する。Lv0のスピリットはシンボルを持たない (総合ルール 2-10-3) */
fun fieldSymbolCounts(p: PlayerState): MutableMap<CardColor, Int> {
    val counts = mutableMapOf<CardColor, Int>()
    for (fc in p.field) {
        for (sym in fc.symbols) counts[sym] = (counts[sym] ?: 0) + 1
    }
    return counts
}

/**
 * コスト軽減量を求める (総合ルール 2-3-3 / 11-1-1-4-1)。
 * 創界神の「神」シンボルや複数色扱いシンボル (treatAsColors) も、1つの物理シンボルにつき最大1軽減まで厳密にマッチングする。
 */
fun reductionFor(card: CardData, p: PlayerState): Int {
    if (card.reductionSymbols.isEmpty()) return 0
    val req = mutableMapOf<CardColor, Int>()
    var allReq = 0
    for (r in card.reductionSymbols) {
        if (r == CardColor.ALL) allReq++
        else req[r] = (req[r] ?: 0) + 1
    }
    val nonAllCount = card.reductionSymbols.size - allReq

    val flex = mutableListOf<Set<CardColor>>()
    var totalSyms = 0
    for (fc in p.field) {
        if (fc.isSoulState || fc.level <= 0 || fc.symbols.isEmpty()) continue
        totalSyms += fc.symbols.size
        val extra = fc.extraSymbolColors
        val hasFlex = extra.any { it in req.keys }
        for (sym in fc.symbols) {
            if (!hasFlex) {
                val n = req[sym] ?: 0
                if (n > 0) {
                    if (n == 1) req.remove(sym) else req[sym] = n - 1
                }
            } else {
                val opts = (setOf(sym) + extra).filter { (req[it] ?: 0) > 0 }.toSet()
                if (opts.isNotEmpty()) flex.add(opts)
            }
        }
    }

    val colorMatched = if (req.isEmpty() || flex.isEmpty()) {
        nonAllCount - req.values.sum()
    } else {
        fun maxMatch(idx: Int, rem: MutableMap<CardColor, Int>): Int {
            if (idx >= flex.size || rem.isEmpty()) return 0
            var best = maxMatch(idx + 1, rem)
            for (c in flex[idx]) {
                val n = rem[c] ?: 0
                if (n > 0) {
                    if (n == 1) rem.remove(c) else rem[c] = n - 1
                    val cur = 1 + maxMatch(idx + 1, rem)
                    if (cur > best) best = cur
                    rem[c] = n
                }
            }
            return best
        }
        val remCopy = req.toMutableMap()
        val fixedMatched = nonAllCount - remCopy.values.sum()
        fixedMatched + maxMatch(0, remCopy)
    }
    val allMatched = minOf(allReq, maxOf(0, totalSyms - colorMatched))
    return colorMatched + allMatched
}

/** 軽減後の召喚コスト。軽減可能な場合は必ず軽減する (総合ルール 2-3-3: 過剰な支払いは不可) */
fun summonCost(card: CardData, p: PlayerState): Int = maxOf(0, card.cost - reductionFor(card, p))

/** 召喚・配置時にカード上へ置く必要があるコア数 = 最低LvのLvコスト (総合ルール 11-1-1-6) */
fun requiredCoresOnSummon(card: CardData): Int = card.lvCosts.firstOrNull() ?: 0

/** アタック宣言できるスピリットがいるか (回復状態・Lv1以上) */
fun hasAttackableSpirit(p: PlayerState): Boolean =
    p.field.any { !it.isExhausted && it.level > 0 && it.isSpirit }

/**
 * 先攻プレイヤーの最初のターンか。
 * このターンにはコアステップ・アタックステップ・第2メインステップが存在しない
 * (総合ルール 7-3-3 / 7-7-2 / 7-8-2)。ドローステップには例外がなく、通常どおりドローする。
 */
fun isFirstTurn(state: GameState): Boolean = state.turn == 1

/** どの供給元から何個コアを取るか。sourceId は "Reserve" または FieldCard.instanceId */
@Serializable
data class CoreAlloc(
    val sourceId: String,
    val label: String,
    val normal: Int = 0,
    val soul: Int = 0
)

/** コア移動1件。交換は「逆向きの移動2件」として表現する */
@Serializable
data class CoreMove(
    val fromId: String,
    val toId: String,
    val fromLabel: String,
    val toLabel: String,
    val normal: Int = 0,
    val soul: Int = 0
)

/**
 * 供給元1件の在庫。
 * cap はそこから取り出せるコア数の上限、keep は消滅せずに残す必要があるコア数 (Lv1のLvコスト)。
 */
data class CoreSource(
    val id: String,
    val label: String,
    val availNormal: Int,
    val availSoul: Int,
    val cap: Int,
    val keep: Int
)

/**
 * 召喚コストの支払い・カード上への配置に使えるコアの供給元 (総合ルール 11-1-1-5 / 11-1-1-6)。
 * 「フィールドまたはリザーブ」のコアが使えるため、リザーブに加えて自分のフィールドのカードも供給元になる。
 * ライフのコアは使えない。
 *
 * フィールドのカードからはコアを全部抜くこともできる。Lv1のLvコストを下回ったスピリットは
 * 消滅する (3-2-5-4) が、それ自体は合法な手であり「コアをすべて取り除いて消滅させながら召喚」は
 * 公式Q&Aでも前提とされている。自壊する手は列挙したうえで評価値を下げる。
 * ネクサスはLv1のLvコストが0なので、コアを全部抜いても消滅しない (3-3-3-3)。
 */
fun coreSources(p: PlayerState): List<CoreSource> {
    val sources = mutableListOf(
        CoreSource("Reserve", "R", p.reserve.normal, p.reserve.soul, p.reserve.total, keep = 0)
    )
    for (fc in p.field) {
        // 創界神ネクサス上のコアおよび魂状態のカードは通常のコア移動・コスト支払いに使えない
        if (fc.cores.total <= 0 || fc.isGrandwalker || fc.isSoulState) continue
        sources.add(
            CoreSource(
                id = fc.instanceId,
                label = fc.displayName,
                availNormal = fc.cores.normal,
                availSoul = fc.cores.soul,
                cap = fc.cores.total,
                keep = fc.lvCosts.firstOrNull() ?: 0
            )
        )
    }
    return sources
}

/**
 * 列挙されたアクション1件。
 * WebUI は index だけをサーバーへ返すため、同じ局面を再列挙して index を引き直せば
 * 選択された手をそのまま復元できる。GameServer / Playmats はこの型をそのまま受け渡す。
 */
@Serializable
data class GameAction(
    val index: Int,
    val type: String,
    val category: String,
    val detail: String,
    /** 評価器 (価値ネットワーク) が付ける評価値。エンジン自身は評価しない (常に0.0で列挙する) */
    val eval: Double = 0.0,
    val handIndex: Int = -1,
    val targetInstanceId: String? = null,
    val costToPay: Int = 0,
    /** トラッシュへ移すコアの供給元 */
    val payFrom: List<CoreAlloc> = emptyList(),
    /** AI: ボイドへ支払うコアの供給元 (【音速】の創界神ネクサス等) */
    val payVoidFrom: List<CoreAlloc> = emptyList(),
    /** 召喚したカードの上に置くコアの供給元 */
    val placeFrom: List<CoreAlloc> = emptyList(),
    /** MOVE_CORE の移動内容。交換の場合は逆向きの2件が入る */
    val moves: List<CoreMove> = emptyList(),
    /** 選べない選択肢。UIには理由付きで表示する (現状このフラグを立てる箇所はない。将来の真に不可な手のために予約) */
    val forbidden: Boolean = false,
    val forbiddenReason: String? = null,
    /**
     * この手を選ぶと既訪問の局面に戻ることを示す。
     * ルール上は合法な手であり選択は妨げない (`forbidden` にはしない) が、盤面は進まないため
     * 評価値は0にし、UIでは必ず「同一局面」であることを明記する。
     */
    val repeatsPosition: Boolean = false,
    /** アタック時効果等の対象インスタンスID (例: ガリザロトの疲労ブロック強制対象) */
    val effectTargetId: String? = null,
    /** コアの一括再配置 ([enumerateRearrangements]) の最終配置 (場所ごとの通常コア・ソウルコア数)。それ以外の手は空 */
    val targetConfig: List<CoreAlloc> = emptyList(),
    /**
     * コアの再配置の対象キー ([GameState.coreWindow])。カードのLv変更はその instanceId、ソウルコアの移動は "SOUL"、
     * 一括再配置は "ALL"。再配置以外の手は null
     */
    val rearrangeKey: String? = null,
    /** AI: TLA+ 仕様が宣言した汎用効果命令 (例: "PENDING:MAGIC_EXHAUST", "EXHAUST", "HEAVY_EXHAUST", "REFRESH") */
    val tlaEffect: String? = null,
    /** AI: 解決する未解決効果の種類 (同時誘発時にどの未解決効果を解決したか識別するため) */
    val pendingEffectType: String? = null
)

/**
 * 局面のハッシュ。ステップ・ターン・手番に加え、両プレイヤーの見えている情報をすべて含める。
 *
 * これで「その手を指すと以前と同じ局面に戻るか」を判定できる。
 * コアを A➔B と B➔A に動かし続けるような、盤面が進まない循環を選択肢から除くために使う。
 * 手札とフィールドは並び順に意味がないので、正規化してから畳み込む。
 */
fun positionHash(state: GameState): Long {
    var hash = -3750763034362895579L
    fun mixByte(b: Int) {
        hash = (hash xor (b.toLong() and 0xFFL)) * 1099511628211L
    }
    fun mixInt(v: Int) {
        mixByte(v)
        mixByte(v ushr 8)
        mixByte(v ushr 16)
        mixByte(v ushr 24)
    }
    fun mixLong(v: Long) {
        mixInt(v.toInt())
        mixInt((v ushr 32).toInt())
    }
    fun mixStr(s: String) {
        for (i in 0 until s.length) {
            mixByte(s[i].code)
        }
        mixByte('|'.code)
    }

    mixInt(state.turn)
    mixInt(state.activePlayerId)
    mixInt(state.step.ordinal)
    mixInt(state.format.ordinal)
    mixInt(state.winner ?: -1)
    mixStr(state.attackingCardId ?: "-")

    for (p in listOf(state.player1, state.player2)) {
        mixInt(p.playerId)
        mixInt(p.life)
        mixInt(p.reserve.normal)
        mixInt(p.reserve.soul)
        mixInt(p.trash.normal)
        mixInt(p.trash.soul)
        mixInt(p.deckCount)
        mixInt(p.count)
        mixInt(p.exiledCards.size)

        val handHashes = LongArray(p.hand.size) { i ->
            var h = 0L
            val cn = p.hand[i].cardNo
            for (j in 0 until cn.length) h = h * 31L + cn[j].code
            h
        }
        handHashes.sort()
        for (h in handHashes) mixLong(h)

        val fieldHashes = LongArray(p.field.size) { i ->
            val fc = p.field[i]
            var h = 0L
            val cn = fc.cardNo
            for (j in 0 until cn.length) h = h * 31L + cn[j].code
            h = h * 31L + fc.cores.normal
            h = h * 31L + fc.cores.soul
            h = h * 31L + (if (fc.isHeavyExhausted) 2 else if (fc.isExhausted) 1 else 0)
            h = h * 31L + (if (fc.isSoulState) 1 else 0)
            h = h * 31L + fc.tenshinBp
            for (u in fc.underCards) {
                for (j in 0 until u.cardNo.length) h = h * 31L + u.cardNo[j].code
            }
            h
        }
        fieldHashes.sort()
        for (h in fieldHashes) mixLong(h)
    }
    for (eff in state.usedOncePerTurnEffects.sorted()) {
        mixStr(eff)
    }
    for (eff in state.usedOncePerGameEffects.sorted()) {
        mixStr("G:$eff")
    }
    mixInt(state.flashPriorityPlayerId ?: -1)
    mixInt(state.flashPassCount)
    for (peKey in state.allPendingEffects().map { "${it.cardInstanceId}:${it.effectType}" }.sorted()) {
        mixStr(peKey)
    }
    mixInt(if (state.oppNoBurstThisTurn) 1 else 0)
    mixInt(if (state.oppNoEndAttackStepThisTurn) 1 else 0)
    return hash
}

/**
 * 手を試すための局面コピー。デッキもコピーする: エンドステップで「ステップ終了」を試すと
 * advanceStep → beginTurn で次のターンのドローが起きるため、共有すると元の局面のデッキから
 * カードが抜けてしまう (評価するたびに実際のデッキが減る不具合の原因だった)。
 */
fun GameState.snapshot(): GameState = GameState(
    turn = turn,
    activePlayerId = activePlayerId,
    step = step,
    player1 = player1.snapshot(),
    player2 = player2.snapshot(),
    attackingCardId = attackingCardId,
    blockingCardId = blockingCardId,
    mustBlockInstanceId = mustBlockInstanceId,
    winner = winner,
    format = format,
    seed = seed,
    visitedPositions = visitedPositions,
    nextCardSeq = nextCardSeq,
    evaluatedCount = evaluatedCount,
    coreWindow = coreWindow.toMutableSet(),
    usedOncePerTurnEffects = usedOncePerTurnEffects.toMutableSet(),
    usedOncePerGameEffects = usedOncePerGameEffects.toMutableSet(),
    openedCards = openedCards.toMutableList(),
    flashPriorityPlayerId = flashPriorityPlayerId,
    flashPassCount = flashPassCount,
    pendingEffect = pendingEffect,
    pendingQueue = pendingQueue.toMutableList(),
    battleBpBonus = battleBpBonus,
    battleEndEffect = battleEndEffect,
    openedByGreenSpirit = openedByGreenSpirit,
    openedByGreenEffect = openedByGreenEffect,
    openedSourceSystems = openedSourceSystems.toMutableSet(),
    openedHandCount = openedHandCount,
    oppNoBurstThisTurn = oppNoBurstThisTurn,
    oppNoEndAttackStepThisTurn = oppNoEndAttackStepThisTurn
)

private fun PlayerState.snapshot(): PlayerState = PlayerState(
    playerId = playerId,
    name = name,
    life = life,
    reserve = Cores(reserve.normal, reserve.soul),
    trash = Cores(trash.normal, trash.soul),
    deckCount = deckCount,
    hand = hand.toMutableList(),
    deck = deck.toMutableList(),
    field = field.map {
        it.copy(
            cores = Cores(it.cores.normal, it.cores.soul),
            underCards = it.underCards.toMutableList()
        )
    }.toMutableList(),
    trashCards = trashCards.toMutableList(),
    count = count,
    exiledCards = exiledCards.toMutableList()
)

/** AI: オープン状態を一括クリアする */
private fun clearOpenedState(state: GameState) {
    state.openedCards.clear()
    state.openedByGreenSpirit = false
    state.openedByGreenEffect = false
    state.openedSourceSystems.clear()
    state.openedHandCount = 0
}

/**
 * AI: プレイ (召喚・配置・マジック使用) の選択肢1件を組み立てる (TLA+ 列挙との共通部品)。
 * AI: [dist] は [sources] と同じ並びで各供給元から取る通常コア数、[soulSourceId] はソウルコアを取る供給元 (null=使わない)、
 * AI: [soulPlaced] はソウルコアを配置に回すか (false なら支払い)。
 */
fun buildPlayAction(
    card: CardData,
    handIdx: Int,
    category: String,
    actionType: String,
    cost: Int,
    place: Int,
    sources: List<CoreSource>,
    dist: List<Int>,
    soulSourceId: String?,
    soulPlaced: Boolean
): GameAction {
    val placedSoul = if (soulSourceId != null && soulPlaced) 1 else 0
    val placedNormal = place - placedSoul
    // 通常コアはどれも同じなので、どの供給元の分を「配置」に回しても結果の盤面は変わらない。
    // 表示のためリザーブに近い順から配置分を割り当てる。
    var remainingPlace = placedNormal
    val payFrom = mutableListOf<CoreAlloc>()
    val placeFrom = mutableListOf<CoreAlloc>()
    val vanishing = mutableListOf<String>()

    for ((i, s) in sources.withIndex()) {
        val takenNormal = dist[i]
        val takenSoul = if (soulSourceId == s.id) 1 else 0

        val toPlace = minOf(takenNormal, remainingPlace)
        remainingPlace -= toPlace
        val toPay = takenNormal - toPlace

        val placeSoulHere = if (takenSoul > 0 && soulPlaced) 1 else 0
        val paySoulHere = takenSoul - placeSoulHere

        if (toPay > 0 || paySoulHere > 0) {
            payFrom.add(CoreAlloc(s.id, s.label, toPay, paySoulHere))
        }
        if (toPlace > 0 || placeSoulHere > 0) {
            placeFrom.add(CoreAlloc(s.id, s.label, toPlace, placeSoulHere))
        }

        // コアを抜いた結果 Lv1 を維持できなくなるカードは消滅する (総合ルール 3-2-5-4)
        if (s.keep > 0 && s.cap - (takenNormal + takenSoul) < s.keep) {
            vanishing.add(s.label)
        }
    }

    // コストは常に通常コアだけで払われるとは限らない (ソウルコアを支払いに回す組み合わせもある)。
    // 実際にこの選択肢が支払いに使う内訳 (payFrom の合計) を表示しないと、
    // 「配置コア」欄にソウルコアが出てこないパターンでソウルコアの使用がどこにも表示されなくなる。
    val paySoulTotal = payFrom.sumOf { it.soul }
    val payNormalTotal = payFrom.sumOf { it.normal }
    val costLabel = if (cost == 0) "コスト不要" else "コスト${coreIcons(payNormalTotal, paySoulTotal)}"
    val placeLabel = when {
        actionType == "USE_MAGIC" -> "コアは置かない"
        place == 0 -> "配置コアなし"
        else -> "配置コア${coreIcons(place - placedSoul, placedSoul)}"
    }
    val vanishLabel = if (vanishing.isEmpty()) "" else " ⚠️${vanishing.joinToString("・")}消滅"
    // WebUI はこの括弧内を解析して、クリックで選んだコアと選択肢を突き合わせる。
    // 消滅の注記は必ず括弧の外に置くこと (末尾の括弧が解析対象のため)
    val payStr = payFrom.joinToString(", ") { "${it.label}:${formatAlloc(it)}" }
    val placeStr = placeFrom.joinToString(", ") { "${it.label}:${formatAlloc(it)}" }
    val sourceStr = "(支払:${payStr.ifEmpty { "なし" }}, 配置:${placeStr.ifEmpty { "なし" }})"

    return GameAction(
        index = 0,
        type = actionType,
        category = category,
        detail = "$costLabel, ${placeLabel}${vanishLabel}, $sourceStr",
        handIndex = handIdx,
        costToPay = cost,
        payFrom = payFrom,
        placeFrom = placeFrom
    )
}

/**
 * AI: 【音速】によるフラッシュ召喚アクションを組み立てる。
 * AI: リザーブ支払 (payFrom → トラッシュ) と創界神支払 (payVoidFrom → ボイド) を分けて保持する。
 * AI: detail 末尾の括弧内は WebUI parseSummonOption が解析するため `[ボイド]` 表記を使う (丸括弧を入れ子にしない)。
 */
fun buildOnsokuPlayAction(
    card: CardData,
    handIdx: Int,
    category: String,
    cost: Int,
    place: Int,
    payFrom: List<CoreAlloc>,
    payVoidFrom: List<CoreAlloc>,
    placeFrom: List<CoreAlloc>,
    vanishingLabels: List<String> = emptyList()
): GameAction {
    val payNormalTotal = payFrom.sumOf { it.normal } + payVoidFrom.sumOf { it.normal }
    val paySoulTotal = payFrom.sumOf { it.soul } + payVoidFrom.sumOf { it.soul }
    val placeNormalTotal = placeFrom.sumOf { it.normal }
    val placeSoulTotal = placeFrom.sumOf { it.soul }
    val costLabel = if (cost == 0) "コスト不要" else "コスト${coreIcons(payNormalTotal, paySoulTotal)}"
    val placeLabel = if (place == 0) "配置コアなし" else "配置コア${coreIcons(placeNormalTotal, placeSoulTotal)}"
    val vanishLabel = if (vanishingLabels.isEmpty()) "" else " ⚠️${vanishingLabels.joinToString("・")}消滅"
    val payParts = buildList {
        payFrom.forEach { add("${it.label}:${formatAlloc(it)}") }
        payVoidFrom.forEach { add("${it.label}[ボイド]:${formatAlloc(it)}") }
    }
    val placeStr = placeFrom.joinToString(", ") { "${it.label}:${formatAlloc(it)}" }
    val sourceStr = "(支払:${payParts.joinToString(", ").ifEmpty { "なし" }}, 配置:${placeStr.ifEmpty { "なし" }})"
    return GameAction(
        index = 0,
        type = "FLASH_SUMMON",
        category = category,
        detail = "$costLabel, ${placeLabel}${vanishLabel}, $sourceStr",
        handIndex = handIdx,
        costToPay = cost,
        payFrom = payFrom,
        payVoidFrom = payVoidFrom,
        placeFrom = placeFrom
    )
}

/**
 * AI: 《顕現》による召喚アクションを組み立てる。
 * AI: ソウルコア1個と対象の創界神ネクサス上の通常コア1個をトラッシュへ支払う。
 */
fun buildKengenPlayAction(
    card: CardData,
    handIdx: Int,
    category: String,
    actionType: String,
    place: Int,
    payFrom: List<CoreAlloc>,
    placeFrom: List<CoreAlloc>,
    vanishingLabels: List<String> = emptyList()
): GameAction {
    val payNormalTotal = payFrom.sumOf { it.normal }
    val paySoulTotal = payFrom.sumOf { it.soul }
    val placeNormalTotal = placeFrom.sumOf { it.normal }
    val placeSoulTotal = placeFrom.sumOf { it.soul }
    val costLabel = if (payNormalTotal + paySoulTotal == 0) "コスト不要" else "コスト${coreIcons(payNormalTotal, paySoulTotal)}"
    val placeLabel = if (place == 0) "配置コアなし" else "配置コア${coreIcons(placeNormalTotal, placeSoulTotal)}"
    val vanishLabel = if (vanishingLabels.isEmpty()) "" else " ⚠️${vanishingLabels.joinToString("・")}消滅"
    val payStr = payFrom.joinToString(", ") { "${it.label}:${formatAlloc(it)}" }
    val placeStr = placeFrom.joinToString(", ") { "${it.label}:${formatAlloc(it)}" }
    val sourceStr = "(支払:${payStr.ifEmpty { "なし" }}, 配置:${placeStr.ifEmpty { "なし" }})"
    return GameAction(
        index = 0,
        type = actionType,
        category = category,
        detail = "$costLabel, ${placeLabel}${vanishLabel}, $sourceStr",
        handIndex = handIdx,
        costToPay = payNormalTotal + paySoulTotal,
        payFrom = payFrom,
        placeFrom = placeFrom
    )
}

/**
 * AI: 《超顕現》によるフラッシュ召喚アクションを組み立てる (公式 Q31396 準拠)。
 * AI: 召喚コストは支払わず、ソウルコア1個 (ライフ/フィールド/リザーブ/トラッシュ) と任意追加コアを配置する。
 */
fun buildChokengenPlayAction(
    card: CardData,
    handIdx: Int,
    category: String,
    place: Int,
    placeFrom: List<CoreAlloc>,
    vanishingLabels: List<String> = emptyList()
): GameAction {
    val placeNormalTotal = placeFrom.sumOf { it.normal }
    val placeSoulTotal = placeFrom.sumOf { it.soul }
    val placeLabel = if (place == 0) "配置コアなし" else "配置コア${coreIcons(placeNormalTotal, placeSoulTotal)}"
    val vanishLabel = if (vanishingLabels.isEmpty()) "" else " ⚠️${vanishingLabels.joinToString("・")}消滅"
    val placeStr = placeFrom.joinToString(", ") { "${it.label}:${formatAlloc(it)}" }
    val sourceStr = "(支払:なし, 配置:${placeStr.ifEmpty { "なし" }})"
    return GameAction(
        index = 0,
        type = "FLASH_SUMMON",
        category = category,
        detail = "コスト不要, ${placeLabel}${vanishLabel}, $sourceStr",
        handIndex = handIdx,
        costToPay = 0,
        payFrom = emptyList(),
        placeFrom = placeFrom
    )
}

/** AI: メインステップのプレイの種別 (スピリット/ネクサス/マジック) と分類名 (TLA+ 列挙との共通部品) */
fun mainPlayTypeAndCategory(state: GameState, card: CardData): Pair<String, String> {
    val prefix = if (state.step == Step.MAIN_2) "[第2メイン] " else ""
    val actionType = if (card.category == CardCategory.MAGIC) "USE_MAGIC" else "SUMMON"
    val category = when (card.category) {
        CardCategory.MAGIC -> "✨【${prefix}マジック使用】 ${card.name}"
        CardCategory.NEXUS -> "🌐【${prefix}配置】 ${card.name}"
        else -> "🎴【${prefix}召喚】 ${card.name}"
    }
    return actionType to category
}

/** AI: フラッシュタイミングで手札のフラッシュマジックを使う選択肢の分類名 */
fun flashMagicCategory(card: CardData): String = "✨【フラッシュ使用】 ${card.name}"

/**
 * コア数をアイコンで表記する。盤面と同じ 🔷(通常コア) / 🔶(ソウルコア) を使い、
 * 数字を読まなくても必要量が一目で分かるようにする。
 * WebUI の `parseDetailSources` もこのアイコン表記をそのまま数える。
 */
fun coreIcons(normal: Int, soul: Int): String =
    "🔷".repeat(maxOf(0, normal)) + "🔶".repeat(maxOf(0, soul))

/** 移動するコアの内訳 */
private fun describeCores(normal: Int, soul: Int): String = coreIcons(normal, soul)

/** AI: 移動先の表示名 ("Reserve" は "R") */
fun coreDestinationLabel(p: PlayerState, id: String): String =
    if (id == "Reserve") "R" else p.field.first { it.instanceId == id }.displayName

/** AI: コア移動 (供給元 [src] から [dstId] へ通常コア [normal] 個・ソウルコア [soul] 個) の選択肢。TLA+ 列挙と共通 */
fun buildCoreMoveAction(src: CoreSource, dstId: String, dstLabel: String, normal: Int, soul: Int): GameAction {
    val count = normal + soul
    val vanishes = src.keep > 0 && src.cap - count < src.keep
    return GameAction(
        index = 0,
        type = "MOVE_CORE",
        category = "🔷【コア移動】 ${src.label} ➔ $dstLabel",
        detail = describeCores(normal, soul) + "を移動" +
                (if (vanishes) " ⚠️${src.label}消滅" else ""),
        targetInstanceId = dstId,
        moves = listOf(CoreMove(src.id, dstId, src.label, dstLabel, normal, soul))
    )
}

/** AI: ソウルコア⇄通常コアの交換の選択肢。TLA+ 列挙と共通 */
fun buildCoreSwapAction(src: CoreSource, dstId: String, dstLabel: String): GameAction =
    GameAction(
        index = 0,
        type = "MOVE_CORE",
        category = "🔄【コア交換】 ${src.label} ⇄ $dstLabel",
        detail = "🔶 ⇄ 🔷 を交換",
        targetInstanceId = dstId,
        moves = listOf(
            CoreMove(src.id, dstId, src.label, dstLabel, normal = 0, soul = 1),
            CoreMove(dstId, src.id, dstLabel, src.label, normal = 1, soul = 0)
        )
    )

/**
 * AI: 解決しなければならない効果 (未解決の対象選択) が残っているか。
 * AI: 残っている間は「ステップ終了」を選べない (強制効果を飛ばしてしまうため)。
 */
fun hasMandatoryPendingEffects(state: GameState): Boolean =
    state.winner == null && state.pendingEffect != null

/**
 * AI: 「ステップ終了」を選べるか。ブロック宣言 (BLOCK / PASS_BLOCK で進む)・フラッシュタイミング (PASS_FLASH で進む)・
 * AI: 決着後・解決すべき効果が残っている間は選べない。
 */
fun canSelectStepEnd(state: GameState): Boolean =
    state.winner == null &&
        state.step != Step.BLOCK_DECLARATION &&
        state.step != Step.FLASH_TIMING &&
        !hasMandatoryPendingEffects(state)

/** 供給元から取るコアをアイコンで表す。WebUI 側の parseDetailSources がこの表記を解釈する */
private fun formatAlloc(alloc: CoreAlloc): String = coreIcons(alloc.normal, alloc.soul)

/**
 * その手を指した結果が既出の局面になるものに「同一局面」の印を付ける。
 *
 * コアを A➔B / B➔A と往復させるような手は総合ルール上禁止された手ではないため、**選択は妨げない**。
 * 自動対戦が無限に往復し続けないよう `repeatsPosition` で明示し、エージェント側で候補から除く。
 * (評価値は付けない。評価はすべて価値ネットワークが行う)
 */
// AI: tlaengine (TLA+ 列挙) から参照するため public
fun markRepetitions(state: GameState, actions: List<GameAction>): List<GameAction> {
    if (state.visitedPositions.isEmpty()) return actions
    return actions.map { action ->
        // ステップ進行、召喚、アタック等は必ず局面を進める（手札消費・疲労など）ので確認不要
        if (action.type != "MOVE_CORE" && action.type != "REARRANGE") return@map action
        val trial = state.snapshot()
        applyAction(trial, action, mutableListOf())
        if (positionHash(trial) in state.visitedPositions) {
            action.copy(repeatsPosition = true)
        } else {
            action
        }
    }
}

/** AI: アタック宣言の選択肢。TLA+ 列挙との共通部品 */
fun buildAttackAction(state: GameState, fc: FieldCard): GameAction {
    // AI: 減るライフはシンボル数そのもの (シンボル0なら0。最低1にはしない / 公式ルールマニュアル「バトル解決」)
    val symbolCount = fc.symbols.size
    return GameAction(
        index = 0,
        type = "ATTACK",
        category = "🗡️【アタック】 ${fc.displayName}",
        detail = "${fc.displayName} でアタック宣言 (Lv${fc.level}, BP${fc.effectiveBp(state, isAttackingHypothetical = true)}, 通ればライフ-${coreIcons(symbolCount, 0)})",
        targetInstanceId = fc.instanceId
    )
}

/** AI: ブロック宣言の選択肢 ([forced] = 強制ブロック)。BPが低い方が破壊され、同じなら相打ち (総合ルール 8-1-6-1) */
fun buildBlockAction(state: GameState, fc: FieldCard, forced: Boolean): GameAction {
    val attacker = state.notChoosingPlayer.field.find { it.instanceId == state.attackingCardId }
    val attackerBp = attacker?.effectiveBp(state) ?: 0
    val attackerName = attacker?.displayName ?: "相手"
    val blockerBp = fc.effectiveBp(state)
    val outcome = when {
        blockerBp > attackerBp -> if (!attacker!!.isGrandwalker || fc.isGrandwalker) "${attackerName}を破壊" else "BP勝敗 (破壊耐性)"
        blockerBp < attackerBp -> if (!fc.isGrandwalker || (attacker?.isGrandwalker == true)) "${fc.displayName}が破壊される" else "BP勝敗 (破壊耐性)"
        else -> {
            val aDest = attacker != null && (!attacker.isGrandwalker || fc.isGrandwalker)
            val bDest = !fc.isGrandwalker || (attacker?.isGrandwalker == true)
            when {
                aDest && bDest -> "相打ち"
                aDest -> "${attackerName}を破壊"
                bDest -> "${fc.displayName}が破壊される"
                else -> "引き分け (双方破壊耐性)"
            }
        }
    }
    return if (forced) {
        GameAction(
            index = 0,
            type = "BLOCK",
            category = "🛡️【強制ブロック】 ${fc.displayName}",
            detail = "${fc.displayName} でブロック (疲労強制ブロック, BP${blockerBp} vs BP${attackerBp} → $outcome)",
            targetInstanceId = fc.instanceId
        )
    } else {
        GameAction(
            index = 0,
            type = "BLOCK",
            category = "🛡️【ブロック】 ${fc.displayName}",
            detail = "${fc.displayName} でブロック (BP${blockerBp} vs BP${attackerBp} → $outcome)",
            targetInstanceId = fc.instanceId
        )
    }
}

/** AI: ブロックしない選択肢。ライフ減少はアタッカーのシンボル数 (アタッカーが場を離れていれば0) */
fun buildPassBlockAction(state: GameState): GameAction {
    val attacker = state.notChoosingPlayer.field.find { it.instanceId == state.attackingCardId }
    val lifeLoss = attacker?.symbols?.size ?: 0
    return GameAction(
        index = 0,
        type = "PASS_BLOCK",
        category = "💔【ブロックしない】",
        detail = "ライフでアタックを受ける (ライフ-${coreIcons(lifeLoss, 0)})"
    )
}

/** AI: フラッシュをパスする選択肢 (連続2回目なら次の手順へ進む) */
fun buildPassFlashAction(state: GameState): GameAction {
    val nextDesc = if (state.flashPassCount == 0) {
        "フラッシュをパス (相手へ優先権を移行)"
    } else if (state.blockingCardId != null) {
        "フラッシュをパス (バトル解決へ移行)"
    } else {
        "フラッシュをパス (ブロック宣言へ移行)"
    }
    return GameAction(
        index = 0,
        type = "PASS_FLASH",
        category = "⏩【フラッシュパス】",
        detail = nextDesc
    )
}
/** ターン開始時の非対話ステップ (スタート→コア→ドロー→リフレッシュ) をまとめて処理する */
fun beginTurn(state: GameState, messages: MutableList<String>) {
    val p = state.activePlayer
    state.coreWindow.clear()
    state.usedOncePerTurnEffects.clear()
    clearOpenedState(state)
    state.flashPriorityPlayerId = null
    state.flashPassCount = 0

    // スタートステップ: デッキ0枚なら敗北 (総合ルール 7-2-2 / 1-3-2-2)
    state.step = Step.START
    if (p.deck.isEmpty()) {
        state.winner = state.opponentPlayer.playerId
        messages.add("🏁 スタートステップ: プレイヤー${p.playerId} のデッキが0枚のため敗北")
        return
    }

    // コアステップ: ボイドからリザーブへコア1個 (先攻1ターン目は存在しない / 総合ルール 7-3-2, 7-3-3)
    if (!isFirstTurn(state)) {
        state.step = Step.CORE
        p.reserve.add(1)
        messages.add("🔷 コアステップ: ボイドからリザーブへコア1個")
    }

    // ドローステップ: 1枚ドロー。先攻1ターン目もドローする (総合ルール 7-4-2 に例外規定なし)
    state.step = Step.DRAW
    val drawn = p.deck.removeAt(0)
    p.hand.add(drawn)
    p.deckCount = p.deck.size
    messages.add("🃏 ドローステップ: 「${drawn.name}」をドロー (残り${p.deck.size}枚)")

    // リフレッシュステップ: トラッシュのコアをすべてリザーブへ戻し、自分のカードをすべて回復 (総合ルール 7-5-2)
    refreshStep(state, messages)

    state.step = Step.MAIN
}

/** リフレッシュステップ処理 (単体呼び出し・テスト可能) */
fun refreshStep(state: GameState, messages: MutableList<String>) {
    val p = state.activePlayer
    state.step = Step.REFRESH
    if (p.trash.total > 0) {
        messages.add("♻️ リフレッシュステップ: トラッシュのコア${p.trash.total}個をリザーブへ")
        p.reserve.add(p.trash.normal, p.trash.soul)
        p.trash = Cores(0, 0)
    }
    val recovered = p.field.count { it.isExhausted || it.isHeavyExhausted }
    if (recovered > 0) {
        p.field.forEach { it.refresh() }
        messages.add("♻️ リフレッシュステップ: ${recovered}体を回復")
    }
}

/**
 * AI: バトル解決 (公式ルールマニュアル「バトルの手順」: バトル解決 → スピリットの破壊 → バトル終了)。
 * AI: ブロックの有無にかかわらずこのステップを経由する。
 * AI: - ブロックなし: アタックしているスピリットのシンボル数だけ防御側のライフを減らし、そのコアをリザーブへ。
 * AI:   アタッカーが場を離れていればライフは減らない。
 * AI: - ブロックあり: BPを比較し、低い方を破壊する (同値は相打ち)。ブロッカーが場を離れてもブロック成立扱いでライフは減らない。
 * AI: - バトル終了時: アタッカー・ブロッカー双方の『バトル終了時』効果を発揮する。
 */
fun resolveBattle(state: GameState, messages: MutableList<String>) {
    state.step = Step.BATTLE_RESOLUTION
    val attackerOwner = state.activePlayer
    val blockerOwner = state.opponentPlayer
    val attacker = attackerOwner.field.find { it.instanceId == state.attackingCardId }
    val blocker = blockerOwner.field.find { it.instanceId == state.blockingCardId }

    if (state.blockingCardId == null) {
        // AI: ブロックされなかった場合、減るライフはアタックしているスピリットのシンボル数 (公式ルールマニュアル: 最低1の規定は無い)。
        // 減ったライフのコアは防御側のリザーブへ移る (公式ルールマニュアル page08)
        if (attacker != null) {
            val lost = minOf(attacker.symbols.size, blockerOwner.life)
            blockerOwner.life -= lost
            blockerOwner.reserve.add(lost)
            messages.add("💔 ブロックせず: プレイヤー${blockerOwner.playerId} のライフ-${lost} (コアはリザーブへ)")
            if (blockerOwner.life <= 0) {
                state.winner = attackerOwner.playerId
                messages.add("🏁 プレイヤー${blockerOwner.playerId} のライフが0になりました")
            }
        } else {
            messages.add("ℹ️ アタッカーがフィールドを離れたためライフは減らない")
        }
    } else if (attacker != null && blocker != null) {
        val attackerBp = attacker.effectiveBp(state)
        val blockerBp = blocker.effectiveBp(state)
        messages.add("⚔️ バトル解決 (BP勝負): 「${attacker.name}」(BP$attackerBp) vs 「${blocker.name}」(BP$blockerBp)")
        // AI: 破壊されるスピリットの『破壊時』効果はターンプレイヤー側から順に解決し、その後まとめてトラッシュへ置く
        // AI: 【転神】等の創界神ネクサスは「創界神ネクサス以外では破壊されない」
        val canDestroyAttacker = !attacker.isGrandwalker || blocker.isGrandwalker
        val canDestroyBlocker = !blocker.isGrandwalker || attacker.isGrandwalker
        val toDestroy = buildList {
            if (attackerBp <= blockerBp && canDestroyAttacker) add(attackerOwner to attacker)
            if (blockerBp <= attackerBp && canDestroyBlocker) add(blockerOwner to blocker)
        }
        if (toDestroy.isNotEmpty()) {
            destroySpirits(state, toDestroy, messages)
        } else {
            messages.add("🛡️ 双方とも破壊耐性により破壊されなかった")
        }
    } else if (attacker != null && blocker == null) {
        messages.add("ℹ️ ブロッカーがフィールドを離れたためBP比べをスキップ (ブロック成立のためライフは減らない)")
    } else if (attacker == null && blocker != null) {
        messages.add("ℹ️ アタッカーがフィールドを離れたためBP比べをスキップ")
    }

    endBattle(state, messages)
}

/**
 * AI: バトル終了 (公式ルールマニュアル「バトル終了」)。
 * AI: 場に残っているアタッカー・ブロッカー双方の『バトル終了時』効果を発揮し、バトル情報を消してアタック宣言へ戻る。
 */
fun endBattle(state: GameState, messages: MutableList<String>) {
    val attackerOwner = state.activePlayer
    val blockerOwner = state.opponentPlayer
    val survivingAttacker = attackerOwner.field.find { it.instanceId == state.attackingCardId }
    if (survivingAttacker != null) {
        if (state.battleBpBonus != 0) {
            survivingAttacker.bpModifier -= state.battleBpBonus
        }
        val beCmd = state.battleEndEffect
        if (beCmd != null) {
            applyTlaEffects(
                state, attackerOwner,
                GameAction(0, "BATTLE_END", "", "", targetInstanceId = survivingAttacker.instanceId, tlaEffect = beCmd),
                survivingAttacker.instanceId, survivingAttacker.cardNo, survivingAttacker.name, messages
            )
        }
    }

    state.attackingCardId = null
    state.blockingCardId = null
    state.mustBlockInstanceId = null
    state.flashPriorityPlayerId = null
    state.flashPassCount = 0
    state.battleBpBonus = 0
    state.battleEndEffect = null
    state.step = Step.ATTACK_DECLARATION
}

/**
 * AI: フラッシュタイミングで両者が連続してパスしたときの処理。
 * AI: - ブロック後 (第2フラッシュ): バトル解決へ。
 * AI: - アタック後 (第1フラッシュ): アタッカーが場を離れていればバトル終了 (ライフは減らない)、いればブロック宣言へ。
 */
private fun finishFlashTiming(state: GameState, messages: MutableList<String>) {
    if (state.blockingCardId != null) {
        messages.add("⏩ 両者がブロック後フラッシュをパス ➔ バトル解決へ")
        resolveBattle(state, messages)
        return
    }
    val attackerOnField = state.activePlayer.field.any { it.instanceId == state.attackingCardId }
    if (!attackerOnField) {
        messages.add("⏩ 両者がフラッシュをパス ➔ アタッカーがフィールドを離れたためバトル終了 (ライフは減らない)")
        endBattle(state, messages)
        return
    }
    state.step = Step.BLOCK_DECLARATION
    state.flashPriorityPlayerId = null
    state.flashPassCount = 0
    messages.add("⏩ 両者がフラッシュをパス ➔ ブロック宣言へ")
}

/** ステップ進行 (総合ルール 7-1-1: スタンダードは8ステップ制) */
fun advanceStep(state: GameState, messages: MutableList<String>) {
    state.coreWindow.clear()
    clearOpenedState(state) // AI: 公開の記録はステップ進行で消す
    when (state.step) {
        // 先攻1ターン目はアタックステップが存在しないため直接エンドへ
        // (スタンダードでは第2メインステップも同様に存在しない)
        Step.MAIN -> state.step = if (isFirstTurn(state)) Step.END else Step.ATTACK_DECLARATION
        // エターナルにはアタックステップの後の第2メインステップがない
        Step.ATTACK_DECLARATION -> state.step = if (state.format.hasSecondMain) Step.MAIN_2 else Step.END
        Step.FLASH_TIMING -> {
            state.flashPassCount++
            if (state.flashPassCount >= 2) {
                finishFlashTiming(state, messages)
            } else {
                val currentChooser = state.choosingPlayerId
                val nextPlayerId = if (currentChooser == 1) 2 else 1
                state.flashPriorityPlayerId = nextPlayerId
                messages.add("⏩ プレイヤー${currentChooser}がフラッシュをパス ➔ プレイヤー${nextPlayerId}のフラッシュへ")
            }
        }
        Step.MAIN_2 -> state.step = Step.END
        Step.END -> {
            // AI: 「このターンの間」持続する効果 (【転神】等) をターン終了時に解除する
            for (pl in listOf(state.player1, state.player2)) {
                for (fc in pl.field) {
                    fc.tenshinBp = 0
                    fc.bpModifier = 0
                }
            }
            state.turn++
            state.activePlayerId = if (state.activePlayerId == 1) 2 else 1
            state.oppNoBurstThisTurn = false
            state.oppNoEndAttackStepThisTurn = false
            messages.add("【ターン ${state.turn}】 手番: プレイヤー${state.activePlayerId}")
            beginTurn(state, messages)
        }
        else -> state.step = Step.MAIN
    }
}

/** 移動したコアの内訳を表示用に整形する */
fun describeMovedCores(normal: Int, soul: Int): String {
    val parts = mutableListOf<String>()
    if (soul > 0) parts.add("ソウルコア${soul}個")
    if (normal > 0) parts.add("通常コア${normal}個")
    return parts.joinToString("+")
}

/** 指定された供給元 (リザーブ / 自分のフィールドのカード) からコアを取り除く。足りなければ false */
fun takeCores(p: PlayerState, allocs: List<CoreAlloc>): Boolean {
    for (alloc in allocs) {
        if (alloc.sourceId == "Reserve") {
            if (p.reserve.normal < alloc.normal || p.reserve.soul < alloc.soul) return false
            p.reserve.sub(alloc.normal, alloc.soul)
        } else if (alloc.sourceId == "Trash") {
            if (p.trash.normal < alloc.normal || p.trash.soul < alloc.soul) return false
            p.trash.sub(alloc.normal, alloc.soul)
        } else {
            val fc = p.field.find { it.instanceId == alloc.sourceId } ?: return false
            if (fc.cores.normal < alloc.normal || fc.cores.soul < alloc.soul) return false
            fc.cores.sub(alloc.normal, alloc.soul)
        }
    }
    return true
}

/**
 * Lvコストを満たさなくなったカードを消滅させる (総合ルール 3-2-5-4)。
 * カードはトラッシュへ、上に残っていたコアはリザーブへ移る
 * (「スピリットが破壊されたとき、そのスピリット上のコアはリザーブではなくトラッシュに置かれる」という
 *  例外効果が存在することから、既定の行き先はリザーブ)。
 */
fun resolveVanish(p: PlayerState, messages: MutableList<String>) {
    val vanished = p.field.filter { !it.isSoulState && it.level <= 0 }
    for (fc in vanished) {
        if (fc.cores.total > 0) {
            p.reserve.add(fc.cores.normal, fc.cores.soul)
            fc.cores = Cores(0, 0)
        }
        p.field.remove(fc)
        // AI: 消滅時もマスタから完全な CardData を復元し、未登録カードでもコスト・軽減・系統等を保持する
        val cardData = CardLoader.allCards()[fc.cardNo] ?: OFFICIAL_CARDS[fc.cardNo]
            ?: CardData(
                fc.cardNo, fc.name, fc.cost, fc.colors,
                category = fc.category, lvCosts = fc.lvCosts, symbols = fc.baseSymbols,
                systems = fc.systems, lvBps = fc.lvBps, shinkai = fc.shinkai, isContract = fc.isContract
            )
        p.trashCards.add(cardData)
        messages.add("💥 「${fc.name}」はコアがLv1未満になり消滅")
    }
}

/**
 * 選択肢を適用し、到達した局面を記録する。
 * 記録があるおかげで、次の列挙で「同じ局面に戻るだけの手」を検出し `repeatsPosition` を付けられる
 * (選択自体は妨げない。`markRepetitions` 参照)。
 */
fun applyActionAndRecord(state: GameState, action: GameAction, messages: MutableList<String>) {
    if (action.forbidden) {
        messages.add("⚠️ ${action.forbiddenReason ?: "選択できません"}")
        return
    }
    if (state.visitedPositions.isEmpty()) state.visitedPositions.add(positionHash(state))
    applyAction(state, action, messages)
    state.visitedPositions.add(positionHash(state))
}

/**
 * スピリットを破壊してトラッシュへ送る。
 * 上に置かれていたコアは持ち主のリザーブへ移る
 * (「リザーブではなくトラッシュに置かれる」という例外効果があることから、既定の行き先はリザーブ)。
 * AI: 『破壊時』効果 ([CardScript.onDestroy]) はトラッシュへ置く前に解決する (公式ルールマニュアル「スピリットの破壊」)。
 */
fun destroySpirit(state: GameState, owner: PlayerState, fc: FieldCard, messages: MutableList<String>) {
    destroySpirits(state, listOf(owner to fc), messages)
}

/** AI: 未解決効果を優先順キューへ積む (先頭が空なら即 pendingEffect にセット) */
fun enqueuePendingEffect(state: GameState, pe: PendingEffect) {
    if (state.pendingEffect == null) state.pendingEffect = pe else state.pendingQueue.add(pe)
}

/**
 * AI: 複数スピリットの同時破壊。[targets] の並び (ターンプレイヤー側を先に渡す) の順で『破壊時』効果を解決し、
 * AI: その後すべてをまとめてトラッシュへ置く。消滅 ([resolveVanish]) は破壊ではないため、ここを通らない。
 */
fun destroySpirits(
    state: GameState,
    targets: List<Pair<PlayerState, FieldCard>>,
    messages: MutableList<String>,
    byOpponentEffect: Boolean = false
) {
    val protectedSet = if (!byOpponentEffect) emptySet() else targets.mapNotNull { (owner, fc) ->
        if (!fc.isSpirit) return@mapNotNull null
        val protected = owner.field.any {
            !it.isSoulState &&
                it.protectDestroyToHandSystem != null &&
                it.level >= it.protectDestroyToHandMinLv &&
                it.protectDestroyToHandSystem in fc.systems
        }
        if (protected) fc.instanceId else null
    }.toSet()
    for ((owner, fc) in targets) {
        if (fc.isContract && !fc.isSoulState) {
            enqueuePendingEffect(
                state,
                PendingEffect(
                    cardInstanceId = fc.instanceId,
                    effectType = "CONTRACT_LEAVE_FIELD",
                    description = "${fc.name}: 魂状態にするか選択",
                    cardNo = fc.cardNo,
                    playerId = owner.playerId
                )
            )
            messages.add("✨ 契約カード「${fc.name}」が破壊された: 魂状態にするか選択")
            continue
        }
        if (fc.cores.total > 0) {
            owner.reserve.add(fc.cores.normal, fc.cores.soul)
            fc.cores = Cores(0, 0)
        }
        owner.field.remove(fc)
        val cardData = CardLoader.allCards()[fc.cardNo] ?: OFFICIAL_CARDS[fc.cardNo]
            ?: CardData(fc.cardNo, fc.name, fc.cost, fc.colors, category = fc.category)
        if (fc.instanceId in protectedSet) {
            owner.hand.add(cardData)
            messages.add("🛡️ 「${fc.name}」は相手の効果で破壊されたが効果により手札に戻った")
        } else {
            owner.trashCards.add(cardData)
            messages.add("💥 「${fc.name}」が破壊された (コアはリザーブへ)")
        }
    }
}

/**
 * AI: 宣言型カード条件式 (`KIND=SPIRIT&SYS=遊精/眷属/締皇&COST_GE=3|KIND=NEXUS&NAME=サラスヴァティー` 等) の評価。
 * AI: 特定のカード固有処理を Kotlin 側に書かず、TLA+ 仕様からの汎用効果命令で条件判定するために使う。
 */
private fun matchesCardFilterExpr(card: CardData, expr: String): Boolean {
    if (expr.isBlank()) return true
    return expr.split('|').any { clause ->
        clause.split('&').all { atom ->
            val a = atom.trim()
            when {
                a.isEmpty() -> true
                a.startsWith("KIND=") -> a.removePrefix("KIND=").split('/').any { it == card.category.name }
                a.startsWith("SYS=") -> {
                    val allowed = a.removePrefix("SYS=").split('/').toSet()
                    card.systems.any { it in allowed }
                }
                a.startsWith("COST_GE=") -> card.cost >= (a.removePrefix("COST_GE=").toIntOrNull() ?: 0)
                a.startsWith("COST_LE=") -> card.cost <= (a.removePrefix("COST_LE=").toIntOrNull() ?: Int.MAX_VALUE)
                a.startsWith("COLOR=") -> a.removePrefix("COLOR=").split('/').any { col ->
                    card.colors.any { it.name == col } || card.treatAsColors.any { it.name == col }
                }
                a.startsWith("NAME=") -> card.name.contains(a.removePrefix("NAME="))
                else -> false
            }
        }
    }
}

private fun matchesFieldCardFilterExpr(fc: FieldCard, expr: String): Boolean {
    if (expr.isBlank()) return true
    return expr.split('|').any { clause ->
        clause.split('&').all { atom ->
            val a = atom.trim()
            when {
                a.isEmpty() -> true
                a.startsWith("KIND=") -> a.removePrefix("KIND=").split('/').any { it == fc.category.name }
                a.startsWith("SYS=") -> {
                    val allowed = a.removePrefix("SYS=").split('/').toSet()
                    fc.systems.any { it in allowed }
                }
                a.startsWith("COST_GE=") -> fc.cost >= (a.removePrefix("COST_GE=").toIntOrNull() ?: 0)
                a.startsWith("COST_LE=") -> fc.cost <= (a.removePrefix("COST_LE=").toIntOrNull() ?: Int.MAX_VALUE)
                a.startsWith("COLOR=") -> a.removePrefix("COLOR=").split('/').any { col ->
                    fc.effectiveColors.any { it.name == col }
                }
                a.startsWith("NAME=") -> fc.name.contains(a.removePrefix("NAME="))
                else -> false
            }
        }
    }
}

/** AI: TLA+ 仕様が宣言した汎用効果命令 (; 区切り) をカード非依存で実行する */
private fun applyTlaEffects(
    state: GameState,
    p: PlayerState,
    action: GameAction,
    sourceInstanceId: String?,
    sourceCardNo: String?,
    sourceName: String?,
    messages: MutableList<String>
) {
    val raw = action.tlaEffect ?: return
    val opp = if (p.playerId == 1) state.player2 else state.player1
    for (op in raw.split(';').map { it.trim() }.filter { it.isNotEmpty() && it != "NONE" }) {
        when {
            op.startsWith("ONCE:") -> {
                state.usedOncePerTurnEffects.add(op.removePrefix("ONCE:"))
            }
            op.startsWith("ONCE_GAME:") -> {
                state.usedOncePerGameEffects.add(op.removePrefix("ONCE_GAME:"))
            }
            op == "EXHAUST_SELF" -> {
                val srcId = sourceInstanceId ?: action.targetInstanceId
                val src = p.field.find { it.instanceId == srcId && !it.isSoulState }
                if (src != null) {
                    src.isExhausted = true
                    messages.add("✨ 「${src.displayName}」を疲労させた")
                }
            }
            op.startsWith("COUNT_ADD:") -> {
                val n = op.removePrefix("COUNT_ADD:").toIntOrNull() ?: 1
                p.count += n
                messages.add("💎 カウント+${n} (現在: ${p.count})")
            }
            op.startsWith("DRAW:") -> {
                val n = op.removePrefix("DRAW:").toIntOrNull() ?: 1
                repeat(n) {
                    if (p.deck.isNotEmpty()) {
                        val drawn = p.deck.removeAt(0)
                        p.hand.add(drawn)
                        p.deckCount = p.deck.size
                        messages.add("🃏 1枚ドロー: 「${drawn.name}」")
                    } else {
                        messages.add("⚠️ デッキが0枚のためドローできず")
                        state.winner = opp.playerId
                    }
                }
            }
            op.startsWith("DISCARD_HAND:") -> {
                val idx = op.removePrefix("DISCARD_HAND:").toIntOrNull()
                if (idx != null && idx in p.hand.indices) {
                    val c = p.hand.removeAt(idx)
                    p.trashCards.add(c)
                    messages.add("🗑️ 手札の「${c.name}」を破棄した")
                }
            }
            op.startsWith("PENDING:") -> {
                val effType = op.removePrefix("PENDING:")
                val cid = sourceInstanceId ?: action.targetInstanceId ?: "magic_${sourceCardNo ?: "unknown"}"
                enqueuePendingEffect(
                    state,
                    PendingEffect(
                        cardInstanceId = cid,
                        effectType = effType,
                        description = "${sourceName ?: sourceCardNo ?: cid}: 対象を選択",
                        cardNo = sourceCardNo,
                        playerId = p.playerId
                    )
                )
            }
            op.startsWith("PENDING_ON:") -> {
                val rest = op.removePrefix("PENDING_ON:")
                val targetId = rest.substringBefore(':')
                val effType = rest.substringAfter(':', "")
                val fc = p.field.find { !it.isSoulState && it.instanceId == targetId }
                if (fc != null && effType.isNotEmpty()) {
                    enqueuePendingEffect(
                        state,
                        PendingEffect(
                            cardInstanceId = fc.instanceId,
                            effectType = effType,
                            description = "${fc.displayName}: 効果を選択",
                            cardNo = fc.cardNo,
                            playerId = p.playerId
                        )
                    )
                }
            }
            op.startsWith("PENDING_CARDNO:") -> {
                val rest = op.removePrefix("PENDING_CARDNO:")
                val targetNo = rest.substringBefore(':')
                val effType = rest.substringAfter(':', "")
                val ownerPlayer = listOf(p, opp).firstOrNull { pl -> pl.field.any { !it.isSoulState && it.cardNo == targetNo } }
                val fc = ownerPlayer?.field?.firstOrNull { !it.isSoulState && it.cardNo == targetNo && it.cores.normal >= 3 }
                    ?: ownerPlayer?.field?.firstOrNull { !it.isSoulState && it.cardNo == targetNo }
                val alreadyQueued = (state.pendingEffect?.cardNo == targetNo && state.pendingEffect?.effectType == effType) ||
                    state.pendingQueue.any { it.cardNo == targetNo && it.effectType == effType }
                if (ownerPlayer != null && fc != null && effType.isNotEmpty() && !alreadyQueued) {
                    enqueuePendingEffect(
                        state,
                        PendingEffect(
                            cardInstanceId = fc.instanceId,
                            effectType = effType,
                            description = "${fc.displayName}: 効果を選択",
                            cardNo = fc.cardNo,
                            playerId = ownerPlayer.playerId
                        )
                    )
                }
            }
            op == "EXHAUST" -> {
                val target = opp.field.find { it.instanceId == action.effectTargetId }
                    ?: p.field.find { it.instanceId == action.effectTargetId }
                if (target != null) {
                    target.isExhausted = true
                    messages.add("✨ 「${target.displayName}」を疲労させた")
                }
            }
            op == "HEAVY_EXHAUST" -> {
                val target = opp.field.find { it.instanceId == action.effectTargetId }
                    ?: p.field.find { it.instanceId == action.effectTargetId }
                if (target != null) {
                    target.heavyExhaust()
                    messages.add("✨ 「${target.displayName}」を重疲労させた")
                }
            }
            op == "REFRESH" -> {
                val target = p.field.find { it.instanceId == action.effectTargetId }
                    ?: opp.field.find { it.instanceId == action.effectTargetId }
                if (target != null && (target.isExhausted || target.isHeavyExhausted)) {
                    target.refresh()
                    messages.add("✨ 「${target.displayName}」を回復させた")
                }
            }
            op == "REFRESH_SELF" -> {
                val target = p.field.find { !it.isSoulState && it.instanceId == (sourceInstanceId ?: action.targetInstanceId) }
                if (target != null && (target.isExhausted || target.isHeavyExhausted)) {
                    target.refresh()
                    messages.add("✨ 「${target.displayName}」を回復させた")
                }
            }
            op == "FORCE_BLOCK" -> {
                val target = opp.field.find { it.instanceId == action.effectTargetId }
                if (target != null) {
                    state.mustBlockInstanceId = target.instanceId
                    messages.add("🌀 「${target.displayName}」を疲労ブロック強制対象に指定")
                }
            }
            op.startsWith("CORE_TO_VOID:") -> {
                val parts = op.split(':')
                val who = parts.getOrNull(1) ?: "SELF"
                val (tid, n) = if (who == "ID") {
                    parts.getOrNull(2) to (parts.getOrNull(3)?.toIntOrNull() ?: 1)
                } else {
                    val t = if (who == "TARGET") action.effectTargetId else (sourceInstanceId ?: action.targetInstanceId)
                    t to (parts.getOrNull(2)?.toIntOrNull() ?: 1)
                }
                val target = p.field.find { it.instanceId == tid && !it.isSoulState }
                if (target != null && target.cores.normal >= n) {
                    target.cores.sub(n, 0)
                    messages.add("🌀 「${target.displayName}」のコア${n}個をボイドに置いた")
                }
            }
            op.startsWith("TENSHIN:") -> {
                val bp = op.removePrefix("TENSHIN:").toIntOrNull() ?: 3000
                val srcId = sourceInstanceId ?: action.targetInstanceId
                val src = p.field.find { it.instanceId == srcId && !it.isSoulState }
                if (src != null) {
                    src.tenshinBp = bp
                    messages.add("🔥 【転神】「${src.displayName}」はこのターンの間 Lv1 BP${bp} のスピリットとしても扱う")
                }
            }
            op.startsWith("MILL_CHARGE:") -> {
                val body = op.removePrefix("MILL_CHARGE:")
                val count = body.substringBefore(':').toIntOrNull() ?: 3
                val filterExpr = body.substringAfter(':', "")
                val srcId = sourceInstanceId ?: action.targetInstanceId
                val srcCard = p.field.find { it.instanceId == srcId && !it.isSoulState }
                val hasOpenPending = state.allPendingEffects().any { it.effectType.contains("OPEN") }
                if (!hasOpenPending) {
                    clearOpenedState(state)
                }
                val milled = mutableListOf<CardData>()
                repeat(minOf(count, p.deck.size)) {
                    val c = p.deck.removeAt(0)
                    milled.add(c)
                    p.trashCards.add(c)
                    if (!hasOpenPending) state.openedCards.add(c)
                }
                p.deckCount = p.deck.size
                val hits = if (filterExpr.isBlank()) 0 else milled.count { matchesCardFilterExpr(it, filterExpr) }
                if (srcCard != null && hits > 0) {
                    srcCard.cores.add(hits)
                }
                val milledDesc = if (milled.isEmpty()) "0枚" else milled.joinToString(", ") { it.name }
                messages.add("🔮 《真・神託》デッキ上${milled.size}枚をトラッシュ ($milledDesc) ➔ 対象${hits}枚 (コア+${hits})")
            }
            op.startsWith("OPP_LIFE_TO_RESERVE:") -> {
                val n = op.removePrefix("OPP_LIFE_TO_RESERVE:").toIntOrNull() ?: 1
                val lost = minOf(n, opp.life)
                if (lost > 0) {
                    opp.life -= lost
                    opp.reserve.add(lost)
                    messages.add("💥 相手のライフ-${lost} (コア${lost}個をリザーブへ)")
                    if (opp.life <= 0) {
                        state.winner = p.playerId
                        messages.add("🏁 プレイヤー${opp.playerId} のライフが0になりました")
                    }
                }
            }
            op == "SELF_SOUL_TO_LIFE" -> {
                val srcField = p.field.find { !it.isSoulState && it.cores.soul > 0 }
                if (srcField != null) {
                    srcField.cores.sub(0, 1)
                    p.life += 1
                    messages.add("✨ 《音速封印》「${srcField.displayName}」のソウルコアをライフに置いた (ライフ+1)")
                } else if (p.reserve.soul > 0) {
                    p.reserve.sub(0, 1)
                    p.life += 1
                    messages.add("✨ 《音速封印》リザーブのソウルコアをライフに置いた (ライフ+1)")
                }
            }
            op.startsWith("TAKE_TRASH_IDX:") -> {
                val idx = op.removePrefix("TAKE_TRASH_IDX:").toIntOrNull()
                if (idx != null && idx in p.trashCards.indices) {
                    val c = p.trashCards.removeAt(idx)
                    p.hand.add(c)
                    messages.add("🃏 トラッシュの「${c.name}」を手札に加えた")
                }
            }
            op.startsWith("DEPLOY_FREE_TRASH:") -> {
                val idx = op.removePrefix("DEPLOY_FREE_TRASH:").toIntOrNull()
                if (idx != null && idx in p.trashCards.indices) {
                    val c = p.trashCards.removeAt(idx)
                    val fc = FieldCard(
                        instanceId = "fc_${state.nextCardSeq++}",
                        cardNo = c.cardNo,
                        name = c.name,
                        cost = c.cost,
                        colors = c.colors,
                        category = c.category,
                        systems = c.systems,
                        lvCosts = c.lvCosts,
                        lvBps = c.lvBps,
                        baseSymbols = c.symbols,
                        treatAsColors = c.treatAsColors,
                        treatAsColorsMinLv = c.treatAsColorsMinLv,
                        isContract = c.isContract,
                        cores = Cores(0, 0)
                    )
                    p.field.add(fc)
                    messages.add("✨ トラッシュの「${fc.displayName}」をコストを支払わずに配置した")
                }
            }
            op.startsWith("DEPLOY_FREE_SOUL:") -> {
                val id = op.removePrefix("DEPLOY_FREE_SOUL:")
                val fc = p.field.find { it.isSoulState && it.instanceId == id }
                if (fc != null) {
                    fc.isSoulState = false
                    messages.add("✨ 魂状態の「${fc.displayName}」をコストを支払わずに配置した")
                }
            }
            op == "ENTER_SOUL_STATE" -> {
                val tid = action.effectTargetId ?: sourceInstanceId
                val fc = p.field.find { it.instanceId == tid }
                if (fc != null) {
                    if (fc.cores.total > 0) {
                        if (fc.category == CardCategory.NEXUS) {
                            if (fc.cores.soul > 0) p.reserve.add(0, fc.cores.soul)
                        } else {
                            p.reserve.add(fc.cores.normal, fc.cores.soul)
                        }
                        fc.cores = Cores(0, 0)
                    }
                    fc.isSoulState = true
                    fc.isExhausted = false
                    fc.isHeavyExhausted = false
                    fc.tenshinBp = 0
                    fc.bpModifier = 0
                    messages.add("👻 「${fc.name}」を魂状態にしてフィールドに残した")
                }
            }
            op == "SEND_TO_TRASH" -> {
                val tid = action.effectTargetId ?: sourceInstanceId
                val fc = p.field.find { it.instanceId == tid }
                if (fc != null) {
                    if (fc.cores.total > 0) {
                        p.reserve.add(fc.cores.normal, fc.cores.soul)
                        fc.cores = Cores(0, 0)
                    }
                    p.field.remove(fc)
                    // AI: トラッシュ送り時もマスタから完全な CardData を復元し、未登録カードでも属性を保持する
                    val trashCard = CardLoader.allCards()[fc.cardNo] ?: OFFICIAL_CARDS[fc.cardNo]
                        ?: CardData(
                            fc.cardNo, fc.name, fc.cost, fc.colors,
                            category = fc.category, lvCosts = fc.lvCosts, symbols = fc.baseSymbols,
                            systems = fc.systems, lvBps = fc.lvBps, shinkai = fc.shinkai, isContract = fc.isContract
                        )
                    p.trashCards.add(trashCard)
                    messages.add("💥 「${fc.name}」をトラッシュに置いた")
                }
            }
            op.startsWith("VOID_CORE_ID:") -> {
                val parts = op.split(':')
                val id = parts.getOrNull(1) ?: ""
                val n = parts.getOrNull(2)?.toIntOrNull() ?: 1
                val target = p.field.find { !it.isSoulState && it.instanceId == id }
                if (target != null && n > 0) {
                    target.cores.add(n)
                    messages.add("🌀 「${target.displayName}」にボイドからコア${n}個を置いた")
                }
            }
            op.startsWith("VOID_CORE_IDS:") -> {
                val parts = op.split(':')
                val ids = (parts.getOrNull(1) ?: "").split(',').map { it.trim() }.filter { it.isNotEmpty() }
                val n = parts.getOrNull(2)?.toIntOrNull() ?: 1
                for (id in ids) {
                    val target = p.field.find { !it.isSoulState && it.instanceId == id }
                    if (target != null && n > 0) {
                        target.cores.add(n)
                        messages.add("🌀 「${target.displayName}」にボイドからコア${n}個を置いた")
                    }
                }
            }
            op.startsWith("VOID_CORE_FILTER:") -> {
                val body = op.removePrefix("VOID_CORE_FILTER:")
                val filterExpr = body.substringBeforeLast(':')
                val n = body.substringAfterLast(':').toIntOrNull() ?: 1
                if (n > 0) {
                    for (target in p.field.filter { !it.isSoulState && matchesFieldCardFilterExpr(it, filterExpr) }) {
                        target.cores.add(n)
                        messages.add("🌀 「${target.displayName}」にボイドからコア${n}個を置いた")
                    }
                }
            }
            op.startsWith("GW_CORE_TO_SELF:") -> {
                val n = op.removePrefix("GW_CORE_TO_SELF:").toIntOrNull() ?: 1
                val srcGw = p.field.find { !it.isSoulState && it.instanceId == action.effectTargetId }
                val self = p.field.find { !it.isSoulState && it.instanceId == (sourceInstanceId ?: action.targetInstanceId) }
                if (srcGw != null && self != null && srcGw.cores.normal >= n) {
                    srcGw.cores.sub(n, 0)
                    self.cores.add(n, 0)
                    messages.add("🔥 【界放】「${srcGw.displayName}」のコア${n}個を「${self.displayName}」に置いた")
                }
            }
            op.startsWith("GW_CORE_FROM:") -> {
                val parts = op.split(':')
                val gwId = parts.getOrNull(1) ?: ""
                val n = parts.getOrNull(2)?.toIntOrNull() ?: 1
                val srcGw = p.field.find { !it.isSoulState && it.instanceId == gwId }
                val self = p.field.find { !it.isSoulState && it.instanceId == (sourceInstanceId ?: action.targetInstanceId) }
                if (srcGw != null && self != null && srcGw.cores.normal >= n) {
                    srcGw.cores.sub(n, 0)
                    self.cores.add(n, 0)
                    messages.add("🔥 【界放】「${srcGw.displayName}」のコア${n}個を「${self.displayName}」に置いた")
                }
            }
            op == "OPP_NO_BURST_TURN" -> {
                state.oppNoBurstThisTurn = true
                messages.add("🚫 このターンの間、相手はバースト効果を発揮できない")
            }
            op == "OPP_NO_END_ATTACK_STEP_TURN" -> {
                state.oppNoEndAttackStepThisTurn = true
                messages.add("🚫 このターンの間、相手は効果でアタックステップを終了できない")
            }
            op.startsWith("TENSHIN_FILTER:") -> {
                val body = op.removePrefix("TENSHIN_FILTER:")
                val filterExpr = body.substringBeforeLast(':')
                val bp = body.substringAfterLast(':').toIntOrNull() ?: 3000
                for (fc in p.field.filter { !it.isSoulState && it.tenshinBp == 0 && matchesFieldCardFilterExpr(it, filterExpr) }) {
                    fc.tenshinBp = bp
                    messages.add("🔥 【転神】「${fc.displayName}」はこのターンの間 Lv1 BP${bp} のスピリットとしても扱う")
                }
            }
            op.startsWith("VOID_CORE:") -> {
                val parts = op.split(':')
                val dst = parts.getOrNull(1) ?: "Reserve"
                val n = parts.getOrNull(2)?.toIntOrNull() ?: 1
                if (dst == "Reserve") {
                    p.reserve.add(n)
                    messages.add("🌀 ボイドからコア${n}個をリザーブに置いた")
                } else if (dst == "Trash") {
                    p.trash.add(n)
                    messages.add("🌀 ボイドからコア${n}個をトラッシュに置いた")
                } else if (dst == "SELF") {
                    val srcId = sourceInstanceId ?: action.targetInstanceId
                    val target = p.field.find { it.instanceId == srcId && !it.isSoulState }
                    if (target != null) {
                        target.cores.add(n)
                        messages.add("🌀 「${target.displayName}」にボイドからコア${n}個を置いた")
                    }
                } else if (dst == "TARGET") {
                    val target = p.field.find { it.instanceId == action.effectTargetId }
                        ?: opp.field.find { it.instanceId == action.effectTargetId }
                    if (target != null) {
                        target.cores.add(n)
                        messages.add("🌀 「${target.displayName}」にボイドからコア${n}個を置いた")
                    }
                }
            }
            op.startsWith("BP_BATTLE:") -> {
                val bonus = op.removePrefix("BP_BATTLE:").toIntOrNull() ?: 0
                val src = p.field.find { it.instanceId == (sourceInstanceId ?: action.targetInstanceId) }
                if (src != null && bonus != 0) {
                    src.bpModifier += bonus
                    state.battleBpBonus += bonus
                    messages.add("🌀 「${src.displayName}」アタック中 BP+${bonus} (BP${src.effectiveBp(state)})")
                }
            }
            op.startsWith("BATTLE_END:") -> {
                state.battleEndEffect = op.removePrefix("BATTLE_END:")
            }
            op == "OPEN_BOTTOM_DRAW" -> {
                if (action.handIndex in p.hand.indices) {
                    val cardToReturn = p.hand.removeAt(action.handIndex)
                    p.deck.add(cardToReturn)
                    p.deckCount = p.deck.size
                    clearOpenedState(state)
                    state.openedCards.add(cardToReturn)
                    messages.add("👁️ 手札の「${cardToReturn.name}」をオープンしてデッキ下に戻した")
                    if (p.deck.isNotEmpty()) {
                        val drawn = p.deck.removeAt(0)
                        p.deckCount = p.deck.size
                        p.hand.add(drawn)
                        messages.add("🃏 1枚ドロー: 「${drawn.name}」")
                    } else {
                        messages.add("⚠️ デッキが0枚のためドローできず")
                        state.winner = opp.playerId
                    }
                }
            }
            op.startsWith("OPEN_TOP:") -> {
                val n = op.removePrefix("OPEN_TOP:").toIntOrNull() ?: 1
                val srcFc = p.field.find { it.instanceId == (sourceInstanceId ?: action.targetInstanceId) }
                val isGreenSpirit = srcFc != null && srcFc.isSpirit && CardColor.GREEN in srcFc.effectiveColors
                val isGreenEffect = (srcFc != null && CardColor.GREEN in srcFc.effectiveColors) ||
                    (srcFc == null && sourceCardNo != null && (CardLoader.allCards()[sourceCardNo]?.colors?.contains(CardColor.GREEN) == true))
                val srcSystems = srcFc?.systems ?: sourceCardNo?.let { CardLoader.allCards()[it]?.systems } ?: emptyList()
                clearOpenedState(state)
                state.openedByGreenSpirit = isGreenSpirit
                state.openedByGreenEffect = isGreenEffect
                state.openedSourceSystems = srcSystems.toMutableSet()
                state.openedHandCount = p.hand.size
                repeat(minOf(n, p.deck.size)) {
                    state.openedCards.add(p.deck.removeAt(0))
                }
                p.deckCount = p.deck.size
                if (state.openedCards.isNotEmpty()) {
                    messages.add("👁️ デッキの上から${state.openedCards.size}枚をオープン: " +
                        state.openedCards.joinToString(", ") { it.name })
                    if (isGreenSpirit && state.openedHandCount <= 5) {
                        for (oc in state.openedCards) {
                            if (oc.openToHandOnGreenSpirit) {
                                enqueuePendingEffect(
                                    state,
                                    PendingEffect(
                                        cardInstanceId = "opened_${state.nextCardSeq++}",
                                        effectType = "OPENED_TO_HAND",
                                        description = "${oc.name}: オープン時手札に加えるか選択",
                                        cardNo = oc.cardNo,
                                        playerId = p.playerId
                                    )
                                )
                            }
                        }
                    }
                }
            }
            op == "TAKE_OPENED" -> {
                val idx = action.effectTargetId?.toIntOrNull()
                if (idx != null && idx in state.openedCards.indices) {
                    val c = state.openedCards.removeAt(idx)
                    p.hand.add(c)
                    messages.add("🃏 オープンした「${c.name}」を手札に加えた")
                }
            }
            op.startsWith("TAKE_ALL_OPENED:") -> {
                val filterExpr = op.removePrefix("TAKE_ALL_OPENED:")
                val matched = state.openedCards.filter { matchesCardFilterExpr(it, filterExpr) }
                if (matched.isNotEmpty()) {
                    state.openedCards.removeAll { matchesCardFilterExpr(it, filterExpr) }
                    p.hand.addAll(matched)
                    messages.add("🃏 オープンした対象${matched.size}枚を手札に加えた: " + matched.joinToString(", ") { it.name })
                }
            }
            op == "TRASH_OPENED" -> {
                if (state.openedCards.isNotEmpty()) {
                    val cnt = state.openedCards.size
                    p.trashCards.addAll(state.openedCards)
                    messages.add("🗑️ オープンした残り${cnt}枚を破棄した")
                }
                clearOpenedState(state)
            }
            op == "EXILE_OPENED" -> {
                if (state.openedCards.isNotEmpty()) {
                    val cnt = state.openedCards.size
                    p.exiledCards.addAll(state.openedCards)
                    messages.add("🚫 オープンした残り${cnt}枚をゲームから除外した")
                }
                clearOpenedState(state)
            }
            op == "DESTROY" -> {
                val tid = action.effectTargetId
                val pair = opp.field.find { !it.isSoulState && it.instanceId == tid }?.let { opp to it }
                    ?: p.field.find { !it.isSoulState && it.instanceId == tid }?.let { p to it }
                if (pair != null) {
                    val (owner, fc) = pair
                    destroySpirits(state, listOf(owner to fc), messages, byOpponentEffect = (owner.playerId != p.playerId))
                }
            }
            op == "RETURN_TO_DECK_BOTTOM" -> {
                val tid = action.effectTargetId
                val pair = opp.field.find { !it.isSoulState && it.instanceId == tid }?.let { opp to it }
                    ?: p.field.find { !it.isSoulState && it.instanceId == tid }?.let { p to it }
                if (pair != null) {
                    val (owner, fc) = pair
                    if (fc.isContract && !fc.isSoulState) {
                        enqueuePendingEffect(
                            state,
                            PendingEffect(
                                cardInstanceId = fc.instanceId,
                                effectType = "CONTRACT_LEAVE_TO_DECK_BOTTOM",
                                description = "${fc.name}: 魂状態にするかデッキ下に戻すか選択",
                                cardNo = fc.cardNo,
                                playerId = owner.playerId
                            )
                        )
                        messages.add("✨ 契約カード「${fc.name}」がデッキの下に戻る: 魂状態にするか選択")
                    } else {
                        bounceToDeckBottom(owner, fc, messages)
                    }
                }
            }
            op == "SEND_TO_DECK_BOTTOM" -> {
                val tid = action.effectTargetId ?: sourceInstanceId
                val fc = p.field.find { it.instanceId == tid }
                if (fc != null) {
                    bounceToDeckBottom(p, fc, messages)
                }
            }
            op == "DEPLOY_OPENED" -> {
                val idx = action.effectTargetId?.toIntOrNull()
                if (idx != null && idx in state.openedCards.indices) {
                    val c = state.openedCards.removeAt(idx)
                    val seq = state.nextCardSeq++
                    val placedCores = if (c.category == CardCategory.NEXUS) {
                        Cores(0, 0)
                    } else if (p.reserve.normal > 0) {
                        p.reserve.sub(1, 0); Cores(1, 0)
                    } else if (p.reserve.soul > 0) {
                        p.reserve.sub(0, 1); Cores(0, 1)
                    } else {
                        Cores(0, 0)
                    }
                    val fc = FieldCard(
                        instanceId = "fc_${c.cardNo}_$seq", cardNo = c.cardNo, name = c.name,
                        category = c.category, colors = c.colors, cores = placedCores,
                        lvCosts = c.lvCosts, baseSymbols = c.symbols, lvBps = c.lvBps,
                        systems = c.systems, seq = seq, cost = c.cost, shinkai = c.shinkai,
                        isContract = c.isContract, treatAsColors = c.treatAsColors,
                        treatAsColorsMinLv = c.treatAsColorsMinLv,
                        protectDestroyToHandSystem = c.protectDestroyToHandSystem,
                        protectDestroyToHandMinLv = c.protectDestroyToHandMinLv,
                        fieldCostCountThreshold = c.fieldCostCountThreshold,
                        fieldCostOverride = c.fieldCostOverride
                    )
                    p.field.add(fc)
                    messages.add("🎴 オープンした「${c.name}」をフィールドに出した")
                    resolveVanish(p, messages)
                }
                p.deck.addAll(state.openedCards)
                p.deckCount = p.deck.size
                clearOpenedState(state)
            }
            op == "RETURN_OPENED" -> {
                p.deck.addAll(state.openedCards)
                p.deckCount = p.deck.size
                clearOpenedState(state)
                messages.add("👁️ オープンしたカードをデッキの下に戻した")
            }
        }
    }
}

/** AI: フィールドのカードをオーナーのデッキの下に戻す (コアはリザーブへ。創界神ネクサスの通常コアはボイドへ) */
private fun bounceToDeckBottom(owner: PlayerState, fc: FieldCard, messages: MutableList<String>) {
    if (fc.cores.total > 0) {
        if (fc.category == CardCategory.NEXUS && fc.isGrandwalker) {
            if (fc.cores.soul > 0) owner.reserve.add(0, fc.cores.soul)
        } else {
            owner.reserve.add(fc.cores.normal, fc.cores.soul)
        }
        fc.cores = Cores(0, 0)
    }
    owner.field.remove(fc)
    val cardData = CardLoader.allCards()[fc.cardNo] ?: OFFICIAL_CARDS[fc.cardNo] ?: CardData(
        fc.cardNo, fc.name, fc.cost, fc.colors, category = fc.category,
        lvCosts = fc.lvCosts, symbols = fc.baseSymbols, systems = fc.systems,
        lvBps = fc.lvBps, shinkai = fc.shinkai, isContract = fc.isContract,
        treatAsColors = fc.treatAsColors
    )
    owner.deck.add(cardData)
    owner.deckCount = owner.deck.size
    messages.add("🌀 「${fc.displayName}」をデッキの下に戻した (コアはリザーブへ)")
}

/** 選択されたアクションを局面に適用する */
fun applyAction(state: GameState, action: GameAction, messages: MutableList<String>) {
    val p = state.choosingPlayer
    // AI: オープン (公開) されたカードの記録は、それを公開した手の直後だけ有効。
    // AI: ただしオープンしたカードから選んで出す効果 (DEPLOY_OPENED / RETURN_OPENED) の実行時は処理内でクリアする
    val hasOpenPending = state.allPendingEffects().any { it.effectType.contains("OPEN") }
    if (action.tlaEffect?.contains("OPENED") != true && !hasOpenPending) {
        clearOpenedState(state)
    }
    // コアの再配置は対象のキーを記録する (同じ対象の再配置を続けて列挙しないため)。ほかの手を指したら空に戻す
    val key = action.rearrangeKey
    if (key != null) state.coreWindow.add(key) else state.coreWindow.clear()

    when (action.type) {
        "SUMMON", "FLASH_SUMMON" -> {
            if (action.handIndex < 0 || action.handIndex >= p.hand.size) return
            val card = p.hand[action.handIndex]

            if (!takeCores(p, action.payFrom) || !takeCores(p, action.payVoidFrom) || !takeCores(p, action.placeFrom)) {
                messages.add("⚠️ コアが不足しているため「${card.name}」を${if (card.category == CardCategory.NEXUS) "配置" else "召喚"}できません")
                return
            }

            // 召喚コストのコアはトラッシュへ (総合ルール 11-1-1-5)。payVoidFrom (【音速】の創界神支払等) はボイドへ
            p.trash.add(action.payFrom.sumOf { it.normal }, action.payFrom.sumOf { it.soul })
            p.hand.removeAt(action.handIndex)

            // 残りは召喚したカードの上へ (総合ルール 11-1-1-6)
            val seq = state.nextCardSeq++
            val newFieldCard = FieldCard(
                instanceId = "fc_${card.cardNo}_${seq}",
                cardNo = card.cardNo,
                name = card.name,
                category = card.category,
                colors = card.colors,
                cores = Cores(action.placeFrom.sumOf { it.normal }, action.placeFrom.sumOf { it.soul }),
                lvCosts = card.lvCosts,
                baseSymbols = card.symbols,
                lvBps = card.lvBps,
                systems = card.systems,
                seq = seq,
                cost = card.cost,
                shinkai = card.shinkai,
                isContract = card.isContract,
                treatAsColors = card.treatAsColors,
                treatAsColorsMinLv = card.treatAsColorsMinLv,
                protectDestroyToHandSystem = card.protectDestroyToHandSystem,
                protectDestroyToHandMinLv = card.protectDestroyToHandMinLv,
                fieldCostCountThreshold = card.fieldCostCountThreshold,
                fieldCostOverride = card.fieldCostOverride
            )
            p.field.add(newFieldCard)

            val fieldPaid = (action.payFrom + action.placeFrom).filter { it.sourceId != "Reserve" }
            val voidNote = if (action.payVoidFrom.isEmpty()) "" else
                " ※ボイド支払: " + action.payVoidFrom.joinToString(", ") { "${it.label}から${it.normal + it.soul}個" }
            val fieldNote = if (fieldPaid.isEmpty()) "" else
                " ※" + fieldPaid.joinToString(", ") { "${it.label}から${it.normal + it.soul}個" }
            val verb = if (action.type == "FLASH_SUMMON") "⚡ 【フラッシュ】「${card.name}」を召喚"
                       else if (card.category == CardCategory.NEXUS) "🌐 「${card.name}」を配置"
                       else "🎴 「${card.name}」を召喚"
            val payDest = if (action.payVoidFrom.isEmpty()) "トラッシュへ" else "支払"
            messages.add("$verb (コスト${action.costToPay}を$payDest)$voidNote$fieldNote")

            // コアを抜かれてLvコストを満たさなくなったカードを消滅させる
            resolveVanish(p, messages)

            // 召喚時効果の解決 (総合ルール 11-1-1-8: 召喚完了後に召喚時効果が発揮)
            if (newFieldCard.level >= 1 && p.field.any { it.instanceId == newFieldCard.instanceId } && action.tlaEffect != null) {
                applyTlaEffects(state, p, action, newFieldCard.instanceId, newFieldCard.cardNo, newFieldCard.name, messages)
            }

            if (state.step == Step.FLASH_TIMING) {
                state.flashPassCount = 0
                val nextPlayerId = if (p.playerId == 1) 2 else 1
                state.flashPriorityPlayerId = nextPlayerId
                messages.add("⚡ フラッシュ優先権がプレイヤー${nextPlayerId}へ移動")
            }
        }

        "MOVE_CORE" -> {
            if (action.moves.isEmpty()) return
            // 交換のように双方向の移動を含む場合があるため、
            // 先に全部の移動元から取り出してから、まとめて移動先に置く
            val takes = action.moves.map { CoreAlloc(it.fromId, it.fromLabel, it.normal, it.soul) }
            if (!takeCores(p, takes)) return

            for (m in action.moves) {
                if (m.toId == "Reserve") {
                    p.reserve.add(m.normal, m.soul)
                } else {
                    p.field.find { it.instanceId == m.toId }?.cores?.add(m.normal, m.soul)
                }
            }

            messages.add(
                "🔷 " + action.moves.joinToString(" / ") {
                    "「${it.fromLabel}」➔「${it.toLabel}」 " + describeMovedCores(it.normal, it.soul)
                }
            )
            resolveVanish(p, messages)
        }

        "USE_MAGIC" -> {
            if (action.handIndex < 0 || action.handIndex >= p.hand.size) return
            val card = p.hand[action.handIndex]

            if (!takeCores(p, action.payFrom)) {
                messages.add("⚠️ コアが不足しているため「${card.name}」を使用できません")
                return
            }
            // 使用コストのコアはトラッシュへ。マジックはフィールドに置かれず、使用後はトラッシュへ送られる
            val payNormal = action.payFrom.sumOf { it.normal }
            val paySoul = action.payFrom.sumOf { it.soul }
            p.trash.add(payNormal, paySoul)
            p.hand.removeAt(action.handIndex)
            p.trashCards.add(card)

            resolveVanish(p, messages)

            // AI: TLA+ 仕様が宣言した未解決効果トリガを汎用適用 (Kotlin 側にカード固有記述を持たない)
            messages.add("✨ 「${card.name}」を使用 (コスト${coreIcons(payNormal, paySoul)}をトラッシュへ)")
            if (action.tlaEffect != null) {
                applyTlaEffects(state, p, action, "magic_${card.cardNo}", card.cardNo, card.name, messages)
            }

            if (state.step == Step.FLASH_TIMING) {
                state.flashPassCount = 0
                val nextPlayerId = if (p.playerId == 1) 2 else 1
                state.flashPriorityPlayerId = nextPlayerId
                if (state.pendingEffect == null) {
                    messages.add("⚡ フラッシュ優先権がプレイヤー${nextPlayerId}へ移動")
                }
            }
        }

        "ATTACK" -> {
            val attacker = p.field.find { it.instanceId == action.targetInstanceId } ?: return

            // アタック宣言でアタックするスピリットを疲労させ、フラッシュタイミングへ進む (総合ルール 8-1-1-1 / 8-1-2)
            attacker.isExhausted = true
            state.attackingCardId = attacker.instanceId
            state.mustBlockInstanceId = null
            state.step = Step.FLASH_TIMING
            state.flashPriorityPlayerId = state.opponentPlayer.playerId
            state.flashPassCount = 0
            messages.add("🗡️ 「${attacker.name}」がアタック宣言 (BP${attacker.effectiveBp(state)})")
            messages.add("⚡ フラッシュタイミング開始: 防御側（プレイヤー${state.opponentPlayer.playerId}）から優先権")

            // カード固有アタック時効果の解決 (TLA+ 汎用命令)
            if (action.tlaEffect != null) {
                applyTlaEffects(state, p, action, attacker.instanceId, attacker.cardNo, attacker.name, messages)
            }
        }

        "PASS_FLASH" -> {
            state.flashPassCount++
            if (state.flashPassCount >= 2) {
                finishFlashTiming(state, messages)
            } else {
                val nextPlayerId = if (p.playerId == 1) 2 else 1
                state.flashPriorityPlayerId = nextPlayerId
                messages.add("⏩ プレイヤー${p.playerId}がフラッシュをパス ➔ プレイヤー${nextPlayerId}のフラッシュへ")
            }
        }

        "ACTIVATE_FIELD" -> {
            val card = p.field.find { it.instanceId == action.targetInstanceId } ?: return
            if (action.tlaEffect != null) {
                applyTlaEffects(state, p, action, card.instanceId, card.cardNo, card.name, messages)
            }
        }

        "FLASH_EFFECT" -> {
            val card = p.field.find { it.instanceId == action.targetInstanceId }
            if (card != null && action.tlaEffect != null) {
                applyTlaEffects(state, p, action, card.instanceId, card.cardNo, card.name, messages)
            }
            if (state.step == Step.FLASH_TIMING) {
                state.flashPassCount = 0
                val nextPlayerId = if (p.playerId == 1) 2 else 1
                state.flashPriorityPlayerId = nextPlayerId
                messages.add("⚡ フラッシュ優先権がプレイヤー${nextPlayerId}へ移動")
            }
        }

        "STEP_START_EFFECT" -> {
            val card = p.field.find { it.instanceId == action.targetInstanceId } ?: return
            if (action.tlaEffect != null) {
                applyTlaEffects(state, p, action, card.instanceId, card.cardNo, card.name, messages)
            }
        }

        "RESOLVE_PENDING_EFFECT" -> {
            val pending = state.removePendingEffect(action.targetInstanceId, action.pendingEffectType)
            if (pending != null && action.tlaEffect != null) {
                val card = p.field.find { it.instanceId == pending.cardInstanceId }
                applyTlaEffects(state, p, action, pending.cardInstanceId, card?.cardNo ?: pending.cardNo, card?.name, messages)
            }
        }

        "REVIVE_DEPLOY" -> {
            val fc = p.field.find { it.instanceId == action.targetInstanceId && it.isSoulState } ?: return
            if (!takeCores(p, action.payFrom) || !takeCores(p, action.placeFrom)) {
                messages.add("⚠️ コアが不足しているため「${fc.name}」を復活配置できません")
                return
            }
            p.trash.add(action.payFrom.sumOf { it.normal }, action.payFrom.sumOf { it.soul })
            fc.isSoulState = false
            fc.cores = Cores(action.placeFrom.sumOf { it.normal }, action.placeFrom.sumOf { it.soul })
            fc.isExhausted = false
            fc.isHeavyExhausted = false
            fc.tenshinBp = 0
            fc.bpModifier = 0
            messages.add("🌟 【復活】魂状態の「${fc.name}」を配置 (コスト${action.costToPay}をトラッシュへ)")
            resolveVanish(p, messages)
            if (fc.level >= 1 && action.tlaEffect != null) {
                applyTlaEffects(state, p, action, fc.instanceId, fc.cardNo, fc.name, messages)
            }
        }

        "BLOCK" -> {
            // ブロックするスピリットも疲労する (総合ルール 8-1-3-1)
            val blocker = p.field.find { it.instanceId == action.targetInstanceId } ?: return
            blocker.isExhausted = true
            state.blockingCardId = blocker.instanceId
            messages.add("🛡️ 「${blocker.name}」でブロック ➔ ブロック後フラッシュタイミングへ")

            // ブロック時効果の解決 (総合ルール 8-1-3-2)
            if (action.tlaEffect != null) {
                applyTlaEffects(state, p, action, blocker.instanceId, blocker.cardNo, blocker.name, messages)
            }

            // ブロック後フラッシュタイミングへ移行 (総合ルール 8-1-4-1: 防御側から優先権)
            state.step = Step.FLASH_TIMING
            state.flashPriorityPlayerId = p.playerId
            state.flashPassCount = 0
            messages.add("⚡ ブロック後フラッシュタイミング開始: 防御側（プレイヤー${p.playerId}）から優先権")
        }

        "PASS_BLOCK" -> {
            // AI: ブロックしない場合は第2フラッシュを飛ばしてバトル解決へ進み、そこでライフを減らす
            // AI: (公式ルールマニュアル「バトルの手順」。『バトル解決時』の効果はライフ減少より先に扱われる)
            state.blockingCardId = null
            resolveBattle(state, messages)
        }

    }
}
