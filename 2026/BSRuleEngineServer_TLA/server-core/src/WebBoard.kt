import bstools.model.*
import kotlinx.cinterop.*
import kotlinx.serialization.Serializable
import platform.posix.*

// 盤面 → Playmats (web/index.html) が受け取る JSON。形式は BSTools GameServer の WebBoard.kt と同じ

@Serializable
data class WebCardDto(
    val id: String,
    val card_no: String,
    val name: String,
    val cost: Int,
    val reduction: String = "",
    val symbols: String = "",
    val cores: String = "0",
    val lv: Int = 1,
    val bp: Int? = null,
    val exhausted: Boolean = false,
    val heavy_exhausted: Boolean = false,
    val image_url: String = "",
    val is_attacking: Boolean = false,
    val seq: Int? = null,
    val category: String = "SPIRIT",
    val lv_costs: List<Int> = emptyList(),
    /** AI: 《真界放》(ソウルコアで Lv2)。UI のコア移動後の Lv 予告に使う */
    val shinkai: Boolean = false,
    val soul_state: Boolean = false,
    val grandwalker: Boolean = false,
    // AI: 機械学習・完全状態表現向けの構造化カード属性
    val colors: List<String> = emptyList(),
    val base_colors: List<String> = emptyList(),
    val reduction_symbols: List<String> = emptyList(),
    val symbol_colors: List<String> = emptyList(),
    val extra_symbol_colors: List<String> = emptyList(),
    val systems: List<String> = emptyList(),
    val lv_bps: List<Int> = emptyList(),
    val timings: List<String> = emptyList(),
    val is_contract: Boolean = false,
    val cores_normal: Int = 0,
    val cores_soul: Int = 0,
    val base_bp: Int? = null,
    val bp_modifier: Int = 0,
    val tenshin_bp: Int = 0,
    val under_cards: List<WebCardDto> = emptyList()
)

@Serializable
data class CardCatalogEntryDto(
    val card_no: String,
    val name: String,
    val cost: Int,
    val category: String,
    val systems: List<String> = emptyList(),
    val supported: Boolean
)

@Serializable
data class WebPlayerDto(
    val player_id: Int,
    val life: Int,
    val reserve: String,
    val trash_cores: String,
    val count: Int = 0,
    val deck_count: Int,
    val hand_count: Int,
    val hand: List<WebCardDto> = emptyList(),
    val field: List<WebCardDto> = emptyList(),
    val trash_cards: List<WebCardDto> = emptyList(),
    // AI: 機械学習向けの数値コア数・除外ゾーン情報
    val reserve_normal: Int = 0,
    val reserve_soul: Int = 0,
    val trash_normal: Int = 0,
    val trash_soul: Int = 0,
    val exiled_count: Int = 0,
    val exiled_cards: List<WebCardDto> = emptyList()
)

@Serializable
data class CoreEffectDto(val source_id: String, val label: String, val normal: Int, val soul: Int, val direction: String)

@Serializable
data class CoreMoveDto(val from_id: String, val to_id: String, val normal: Int, val soul: Int)

@Serializable
data class WebActionOptionDto(
    val index: Int,
    val detail: String,
    val eval: Double? = 0.0,
    val forbidden: Boolean = false,
    val forbidden_reason: String? = null,
    val repeats_position: Boolean = false,
    val core_effects: List<CoreEffectDto> = emptyList(),
    /** コアの一括再配置の最終配置 (場所ごと)。再配置以外の手は空 */
    val core_target: List<CoreTargetDto> = emptyList(),
    val vanishing_card_ids: List<String> = emptyList(),
    /** AI: 選択肢の種類 (GameAction.type。例: RESOLVE_PENDING_EFFECT / STEP_START_EFFECT) */
    val action_type: String = "",
    /** AI: 効果の対象カード (GameAction.effectTargetId)。盤面のカードをクリックして選ぶために使う */
    val effect_target_id: String? = null,
    // AI: 機械学習向けの構造化アクション表現
    val hand_index: Int = -1,
    val target_instance_id: String? = null,
    val cost_to_pay: Int = 0,
    val tla_effect: String? = null,
    val pay_from: List<CoreTargetDto> = emptyList(),
    val pay_void_from: List<CoreTargetDto> = emptyList(),
    val place_from: List<CoreTargetDto> = emptyList(),
    val core_moves: List<CoreMoveDto> = emptyList(),
    val pending_effect_type: String? = null
)

/** AI: 未解決効果 (召喚時効果の対象選択など) の情報 */
@Serializable
data class PendingEffectDto(
    val card_id: String,
    val effect_type: String,
    val description: String,
    val card_no: String? = null,
    val player_id: Int? = null
)

@Serializable
data class CoreTargetDto(val source_id: String, val label: String, val normal: Int, val soul: Int)

@Serializable
data class WebActionGroupDto(
    val category: String,
    val best_eval: Double? = 0.0,
    val all_forbidden: Boolean = false,
    val forbidden_reason: String? = null,
    val options: List<WebActionOptionDto>,
    val card_no: String? = null,
    val target_instance_id: String? = null
)

@Serializable
data class WebGameStateDto(
    val session: String,
    val room: String = session,
    val turn: Int,
    val active_player: Int,
    val choosing_player: Int = 0,
    val phase: String,
    val player: WebPlayerDto,
    val opponent: WebPlayerDto,
    val groups: List<WebActionGroupDto>,
    val view_mode: String = "god",
    val viewer: Int = 0,
    val can_act: Boolean = true,
    val n_index: Int? = null,
    /** 選択中のプレイヤーの手番で評価する選択肢の数 (同一局面に戻る手以外 + ステップ終了)。視点に関係なく常に出す */
    val eval_option_count: Int = 0,
    val n_label: String? = "ステップ終了",
    val n_eval: Double? = 0.0,
    val n_forbidden: Boolean = false,
    val n_forbidden_reason: String? = null,
    val can_undo: Boolean = false,
    val can_redo: Boolean = false,
    val winner: Int? = null,
    val messages: List<String> = emptyList(),
    val seed: Long? = null,
    val attacking_card_id: String? = null,
    val blocking_card_id: String? = null,
    val opened_cards: List<WebCardDto> = emptyList(),
    val evaluated_count: Long = 0L,
    val visited_count: Int = 0,
    val replay_steps: List<ReplayStepDto> = emptyList(),
    /** AI: 解決しなければならない選択 (未解決効果・ステップ開始時効果) が残っているか。盤面にも選択肢を出す */
    val mandatory_selection: Boolean = false,
    val pending_effect: PendingEffectDto? = null,
    // AI: 機械学習・マルコフ状態表現向けの構造化フィールド群
    val step: String = "",
    val format: String = "",
    val flash_priority_player: Int? = null,
    val flash_pass_count: Int = 0,
    val must_block_card_id: String? = null,
    val battle_bp_bonus: Int = 0,
    val battle_end_effect: String? = null,
    val used_once_per_turn_effects: List<String> = emptyList(),
    val used_once_per_game_effects: List<String> = emptyList(),
    val opp_no_burst_this_turn: Boolean = false,
    val opp_no_end_attack_step_this_turn: Boolean = false,
    val opened_by_green_spirit: Boolean = false,
    val opened_by_green_effect: Boolean = false,
    val opened_source_systems: List<String> = emptyList(),
    val opened_hand_count: Int = 0,
    val pending_queue: List<PendingEffectDto> = emptyList()
)

/** 選択ログ1件 */
@Serializable
data class ReplayStepDto(
    val step_index: Int,
    val turn: Int,
    val active_player: Int,
    val phase: String,
    val chosen_action_category: String,
    val chosen_action_kind: String,
    val chosen_action_detail: String,
    val chosen_action_eval: Double?,
    val available_action_count: Int,
    val state_snapshot: String
)

fun coreEffectsOf(action: GameAction): List<CoreEffectDto> {
    val merged = mutableMapOf<String, CoreEffectDto>()
    fun add(id: String, label: String, normal: Int, soul: Int, direction: String) {
        if (normal == 0 && soul == 0) return
        val key = "$direction:$id"
        val prev = merged[key]
        merged[key] = prev?.copy(normal = prev.normal + normal, soul = prev.soul + soul)
            ?: CoreEffectDto(id, label, normal, soul, direction)
    }
    for (m in action.moves) {
        add(m.fromId, m.fromLabel, m.normal, m.soul, "from")
        add(m.toId, m.toLabel, m.normal, m.soul, "to")
    }
    for (c in action.payFrom) add(c.sourceId, c.label, c.normal, c.soul, "from")
    for (c in action.payVoidFrom) add(c.sourceId, c.label, c.normal, c.soul, "from")
    for (c in action.placeFrom) add(c.sourceId, c.label, c.normal, c.soul, "from")
    return merged.values.toList()
}

fun vanishingCardIdsOf(field: List<FieldCard>, action: GameAction): List<String> {
    val vanishing = mutableListOf<String>()
    for (fc in field) {
        val keep = fc.lvCosts.firstOrNull() ?: 0
        if (keep == 0) continue // 維持コスト0のカード(ネクサス等)は消滅しない
        val afterTotal = when {
            action.type == "MOVE_CORE" -> {
                val out = action.moves.filter { it.fromId == fc.instanceId }.sumOf { it.normal + it.soul }
                val inn = action.moves.filter { it.toId == fc.instanceId }.sumOf { it.normal + it.soul }
                fc.cores.total - out + inn
            }
            action.type == "SUMMON" || action.type == "USE_MAGIC" || action.type == "FLASH_SUMMON" -> {
                val out = action.payFrom.filter { it.sourceId == fc.instanceId }.sumOf { it.normal + it.soul } +
                          action.placeFrom.filter { it.sourceId == fc.instanceId }.sumOf { it.normal + it.soul }
                if (out == 0) fc.cores.total else fc.cores.total - out
            }
            action.targetConfig.isNotEmpty() -> {
                val t = action.targetConfig.find { it.sourceId == fc.instanceId }
                t?.let { it.normal + it.soul } ?: fc.cores.total
            }
            else -> fc.cores.total
        }
        if (afterTotal < keep) {
            vanishing.add(fc.instanceId)
        }
    }
    return vanishing
}

const val VIEWER_GOD = 0

fun parseViewer(path: String, requestText: String): Int {
    val fromQuery = path.substringAfter("viewer=", "").takeWhile { it.isDigit() }
    if (fromQuery.isNotEmpty()) return fromQuery.toIntOrNull()?.coerceIn(0, 2) ?: VIEWER_GOD
    val body = requestText.substringAfter("\r\n\r\n", "")
    if (body.contains("\"viewer\"")) {
        val raw = body.substringAfter("\"viewer\"").substringAfter(":").trim().takeWhile { it.isDigit() }
        return raw.toIntOrNull()?.coerceIn(0, 2) ?: VIEWER_GOD
    }
    return VIEWER_GOD
}

private fun imageUrl(cardNo: String) = "https://www.battlespirits.com/images/cardlist/$cardNo.webp"

private fun cardDto(id: String, c: CardData) = WebCardDto(
    id = id, card_no = c.cardNo, name = c.name, cost = c.cost,
    reduction = c.reductionSymbols.joinToString("") { it.displayName },
    symbols = c.symbols.joinToString("") { it.displayName }, cores = "0", lv = 0, image_url = imageUrl(c.cardNo),
    category = c.category.name, lv_costs = c.lvCosts,
    shinkai = c.shinkai, grandwalker = "創界神" in c.systems,
    // AI: 構造化カード属性
    colors = c.colors.map { it.name },
    base_colors = c.colors.map { it.name },
    reduction_symbols = c.reductionSymbols.map { it.name },
    symbol_colors = c.symbols.map { it.name },
    systems = c.systems,
    lv_bps = c.lvBps,
    timings = c.timings.map { it.name }.sorted(),
    is_contract = c.isContract
)

private fun fieldDto(f: FieldCard, state: GameState, ownerCount: Int = 0): WebCardDto {
    // AI: フィールドカードの軽減・タイミングはマスタから補完
    val master = CardLoader.allCards()[f.cardNo] ?: OFFICIAL_CARDS[f.cardNo]
    return WebCardDto(
        id = f.instanceId, card_no = f.cardNo, name = f.name, cost = f.effectiveCost(ownerCount),
        reduction = master?.reductionSymbols?.joinToString("") { it.displayName } ?: "",
        symbols = f.symbols.joinToString("") { it.displayName }, cores = f.cores.format(), lv = f.level,
        bp = if (f.isSpirit) f.effectiveBp(state) else null,
        exhausted = f.isExhausted, heavy_exhausted = f.isHeavyExhausted, image_url = imageUrl(f.cardNo), is_attacking = f.instanceId == state.attackingCardId, seq = f.seq,
        category = f.category.name, lv_costs = f.lvCosts, shinkai = f.shinkai,
        soul_state = f.isSoulState, grandwalker = f.isGrandwalker,
        colors = f.effectiveColors.map { it.name }.sorted(),
        base_colors = f.colors.map { it.name },
        reduction_symbols = master?.reductionSymbols?.map { it.name } ?: emptyList(),
        symbol_colors = f.symbols.map { it.name },
        extra_symbol_colors = f.extraSymbolColors.map { it.name }.sorted(),
        systems = f.systems,
        lv_bps = f.lvBps,
        timings = master?.timings?.map { it.name }?.sorted() ?: emptyList(),
        is_contract = f.isContract,
        cores_normal = f.cores.normal,
        cores_soul = f.cores.soul,
        base_bp = if (f.isSpirit) f.baseBp else null,
        bp_modifier = f.bpModifier,
        tenshin_bp = f.tenshinBp,
        under_cards = f.underCards.mapIndexed { idx, uc -> cardDto("under_${f.instanceId}_${uc.cardNo}_$idx", uc) }
    )
}

fun buildWebGameStateDto(
    state: GameState,
    session: String = "default",
    extraMessages: List<String> = emptyList(),
    viewer: Int = VIEWER_GOD,
    canUndo: Boolean = false,
    canRedo: Boolean = false,
    replaySteps: List<ReplayStepDto> = emptyList()
): WebGameStateDto {
    val isGod = viewer == VIEWER_GOD
    val active = when {
        isGod -> state.activePlayer
        viewer == 1 -> state.player1
        else -> state.player2
    }
    val opp = if (active.playerId == 1) state.player2 else state.player1
    val canAct = state.winner == null && (isGod || viewer == state.choosingPlayerId)

    fun trashDto(p: PlayerState) = p.trashCards.mapIndexed { idx, c -> cardDto("trash_${p.playerId}_${c.cardNo}_$idx", c) }

    val actions = if (canAct) PlaymatEval.listActions(state) else emptyList()
    val canEnd = canAct && actions.any { it.index == 999 }
    val mandatory = canAct && (hasMandatoryPendingEffects(state) || actions.any { it.type == "STEP_START_EFFECT" })

    val groups = actions
        .groupBy { it.category }
        .map { (category, groupActions) ->
            val selectable = groupActions.filter { !it.forbidden }
            val chooser = state.choosingPlayer
            WebActionGroupDto(
                category = category,
                best_eval = 0.0,
                all_forbidden = selectable.isEmpty(),
                forbidden_reason = if (selectable.isEmpty()) groupActions.firstOrNull()?.forbiddenReason else null,
                options = groupActions.map {
                    WebActionOptionDto(
                        index = it.index, detail = it.detail, eval = 0.0, forbidden = it.forbidden,
                        forbidden_reason = it.forbiddenReason, repeats_position = it.repeatsPosition,
                        core_effects = coreEffectsOf(it),
                        core_target = it.targetConfig.map { c -> CoreTargetDto(c.sourceId, c.label, c.normal, c.soul) },
                        vanishing_card_ids = vanishingCardIdsOf(chooser.field, it),
                        action_type = it.type,
                        effect_target_id = it.effectTargetId,
                        hand_index = it.handIndex,
                        target_instance_id = it.targetInstanceId,
                        cost_to_pay = it.costToPay,
                        tla_effect = it.tlaEffect,
                        pay_from = it.payFrom.map { a -> CoreTargetDto(a.sourceId, a.label, a.normal, a.soul) },
                        pay_void_from = it.payVoidFrom.map { a -> CoreTargetDto(a.sourceId, a.label, a.normal, a.soul) },
                        place_from = it.placeFrom.map { a -> CoreTargetDto(a.sourceId, a.label, a.normal, a.soul) },
                        core_moves = it.moves.map { m -> CoreMoveDto(m.fromId, m.toId, m.normal, m.soul) },
                        pending_effect_type = it.pendingEffectType
                    )
                },
                card_no = groupActions.firstNotNullOfOrNull { a ->
                    a.handIndex.takeIf { it >= 0 && it < chooser.hand.size }?.let { chooser.hand[it].cardNo }
                        ?: a.targetInstanceId?.let { tid -> chooser.field.find { it.instanceId == tid }?.cardNo }
                },
                target_instance_id = groupActions.firstNotNullOfOrNull { it.targetInstanceId }
            )
        }

    val activePendings = state.choosingPlayerPendingEffects()
    val pendingSummaryDesc = when {
        activePendings.size >= 2 -> "同時誘発効果の解決順を選択 (残り${activePendings.size}件)"
        activePendings.size == 1 -> activePendings.first().description
        else -> null
    }

    val nLabel = if (!canAct) {
        "P${state.choosingPlayerId} の選択待ち"
    } else if (pendingSummaryDesc != null) {
        "効果の対象を選択してください"
    } else when (state.step) {
        Step.MAIN -> "メインステップ終了"
        Step.ATTACK_DECLARATION -> "アタックステップ終了"
        Step.FLASH_TIMING -> if (state.flashPassCount == 0) "フラッシュをパス (相手へ)" else "フラッシュをパス (ブロックへ)"
        Step.BLOCK_DECLARATION -> "ブロックを選択してください"
        Step.MAIN_2 -> "第2メインステップ終了"
        Step.END -> "ターン終了"
        else -> "ステップ終了"
    }

    return WebGameStateDto(
        session = session,
        room = session,
        turn = state.turn,
        active_player = state.activePlayerId,
        choosing_player = state.choosingPlayerId,
        phase = run {
            val stepName = if (!canAct && activePendings.isNotEmpty()) {
                "効果解決待ち"
            } else if (pendingSummaryDesc != null) {
                "効果解決 [$pendingSummaryDesc]"
            } else if (state.step == Step.FLASH_TIMING && state.blockingCardId != null) {
                "フラッシュタイミング [ブロック後]"
            } else {
                state.step.displayName
            }
            "$stepName [${state.format.displayName}]"
        },
        player = WebPlayerDto(
            player_id = active.playerId, life = active.life, reserve = active.reserve.format(),
            trash_cores = active.trash.format(), count = active.count, deck_count = active.deck.size, hand_count = active.hand.size,
            hand = active.hand.mapIndexed { idx, c -> cardDto("hand_${c.cardNo}_$idx", c) },
            field = active.field.map { fieldDto(it, state, active.count) }, trash_cards = trashDto(active),
            reserve_normal = active.reserve.normal, reserve_soul = active.reserve.soul,
            trash_normal = active.trash.normal, trash_soul = active.trash.soul,
            exiled_count = active.exiledCards.size,
            exiled_cards = active.exiledCards.mapIndexed { idx, c -> cardDto("exiled_${active.playerId}_${c.cardNo}_$idx", c) }
        ),
        opponent = WebPlayerDto(
            player_id = opp.playerId, life = opp.life, reserve = opp.reserve.format(),
            trash_cores = opp.trash.format(), count = opp.count, deck_count = opp.deck.size, hand_count = opp.hand.size,
            hand = if (!isGod) emptyList() else opp.hand.mapIndexed { idx, c -> cardDto("opp_hand_${c.cardNo}_$idx", c) },
            field = opp.field.map { fieldDto(it, state, opp.count) }, trash_cards = trashDto(opp),
            reserve_normal = opp.reserve.normal, reserve_soul = opp.reserve.soul,
            trash_normal = opp.trash.normal, trash_soul = opp.trash.soul,
            exiled_count = opp.exiledCards.size,
            exiled_cards = opp.exiledCards.mapIndexed { idx, c -> cardDto("exiled_${opp.playerId}_${c.cardNo}_$idx", c) }
        ),
        groups = groups,
        view_mode = if (isGod) "god" else "play",
        viewer = viewer,
        can_act = canAct,
        n_index = if (!canEnd) null else 999,
        eval_option_count = 0,
        n_label = nLabel,
        n_eval = if (!canEnd) null else 0.0,
        can_undo = canUndo,
        can_redo = canRedo,
        winner = state.winner,
        messages = extraMessages.ifEmpty {
            listOf("【ターン ${state.turn}】 手番: プレイヤー${state.activePlayerId} (${state.step.displayName})")
        },
        seed = if (isGod) state.seed else null,
        attacking_card_id = state.attackingCardId,
        blocking_card_id = state.blockingCardId,
        opened_cards = state.openedCards.map { cardDto("opened_${it.cardNo}", it) },
        evaluated_count = state.evaluatedCount,
        visited_count = state.visitedPositions.size,
        replay_steps = if (isGod) replaySteps else replaySteps.map { it.copy(available_action_count = 0) },
        mandatory_selection = mandatory,
        pending_effect = if (canAct) activePendings.firstOrNull()?.let { PendingEffectDto(it.cardInstanceId, it.effectType, pendingSummaryDesc ?: it.description, it.cardNo, it.playerId) } else null,
        step = state.step.name,
        format = state.format.name,
        flash_priority_player = state.flashPriorityPlayerId,
        flash_pass_count = state.flashPassCount,
        must_block_card_id = state.mustBlockInstanceId,
        battle_bp_bonus = state.battleBpBonus,
        battle_end_effect = state.battleEndEffect,
        used_once_per_turn_effects = state.usedOncePerTurnEffects.sorted(),
        used_once_per_game_effects = state.usedOncePerGameEffects.sorted(),
        opp_no_burst_this_turn = state.oppNoBurstThisTurn,
        opp_no_end_attack_step_this_turn = state.oppNoEndAttackStepThisTurn,
        opened_by_green_spirit = state.openedByGreenSpirit,
        opened_by_green_effect = state.openedByGreenEffect,
        opened_source_systems = state.openedSourceSystems.sorted(),
        opened_hand_count = state.openedHandCount,
        pending_queue = if (canAct) activePendings.map { PendingEffectDto(it.cardInstanceId, it.effectType, it.description, it.cardNo, it.playerId) } else emptyList()
    )
}

@OptIn(ExperimentalForeignApi::class)
fun loadHtmlFile(filename: String = "playmat2.html"): String {
    for (p in listOf(
        "server/web/$filename",
        "web/$filename",
        "playmat/web/$filename",
        "../server/web/$filename",
        "../web/$filename",
        "../playmat/web/$filename"
    )) {
        val f = fopen(p, "rb") ?: continue
        fseek(f, 0, SEEK_END)
        val size = ftell(f).toInt()
        fseek(f, 0, SEEK_SET)
        if (size > 0) {
            memScoped {
                val buf = allocArray<ByteVar>(size + 1)
                fread(buf, 1u, size.convert(), f)
                buf[size] = 0.toByte()
                fclose(f)
                val html = buf.toKString()
                return html
            }
        }
        fclose(f)
    }
    return "<html><body><h1>BS Rule Engine Server Playmat</h1><p>server/web/$filename が見つかりません</p></body></html>"
}
