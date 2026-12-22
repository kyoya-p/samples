// AI: 機械学習・強化学習向けの正規化・非公開マスク済み盤面/行動 DTO (GET /api/ml-state)
import bstools.model.*
import kotlinx.serialization.Serializable

const val ML_VIEWER_AUTO = -1
const val ML_VIEWER_OMNISCIENT = 0

@Serializable
data class MlCoreAllocDto(val source_id: String, val normal: Int, val soul: Int)

@Serializable
data class MlCoreMoveDto(val from_id: String, val to_id: String, val normal: Int, val soul: Int)

@Serializable
data class MlPendingDto(
    val card_id: String,
    val effect_type: String,
    val card_no: String? = null,
    val owner_rel: Int = 1
)

@Serializable
data class MlCardDto(
    val card_no: String,
    val category: String,
    val cost: Int,
    val colors: List<String>,
    val reduction_counts: Map<String, Int>,
    val symbol_counts: Map<String, Int>,
    val systems: List<String>,
    val lv_costs: List<Int>,
    val lv_bps: List<Int>,
    val timings: List<String>,
    val shinkai: Boolean,
    val is_contract: Boolean,
    val grandwalker: Boolean
)

@Serializable
data class MlFieldCardDto(
    val instance_id: String,
    val card_no: String,
    val category: String,
    val cost: Int,
    val effective_cost: Int,
    val base_colors: List<String>,
    val effective_colors: List<String>,
    val reduction_counts: Map<String, Int>,
    val symbol_counts: Map<String, Int>,
    val extra_symbol_colors: List<String>,
    val systems: List<String>,
    val lv_costs: List<Int>,
    val lv_bps: List<Int>,
    val timings: List<String>,
    val shinkai: Boolean,
    val is_contract: Boolean,
    val grandwalker: Boolean,
    val soul_state: Boolean,
    val cores_normal: Int,
    val cores_soul: Int,
    val lv: Int,
    val base_bp: Int?,
    val bp_modifier: Int,
    val effective_bp: Int?,
    val tenshin_bp: Int,
    val exhausted: Boolean,
    val heavy_exhausted: Boolean,
    val is_attacking: Boolean,
    val is_blocking: Boolean,
    val under_cards: List<MlCardDto>
)

@Serializable
data class MlPlayerDto(
    val player_id: Int,
    val life: Int,
    val count: Int,
    val reserve_normal: Int,
    val reserve_soul: Int,
    val trash_normal: Int,
    val trash_soul: Int,
    val deck_count: Int,
    val hand_count: Int,
    val exiled_count: Int,
    val hand: List<MlCardDto>,
    val field: List<MlFieldCardDto>,
    val trash_cards: List<MlCardDto>,
    val exiled_cards: List<MlCardDto>,
    val deck_counts: Map<String, Int>? = null
)

@Serializable
data class MlActionDto(
    val action_index: Int,
    val action_type: String,
    val card_no: String? = null,
    val hand_index: Int? = null,
    val target_instance_id: String? = null,
    val effect_target_id: String? = null,
    val cost_to_pay: Int = 0,
    val pay_from: List<MlCoreAllocDto> = emptyList(),
    val pay_void_from: List<MlCoreAllocDto> = emptyList(),
    val place_from: List<MlCoreAllocDto> = emptyList(),
    val core_moves: List<MlCoreMoveDto> = emptyList(),
    val vanishing_card_ids: List<String> = emptyList(),
    val pending_effect_type: String? = null,
    val tla_effect: String? = null
)

@Serializable
data class MlStateDto(
    val schema_version: Int = 1,
    val room: String,
    val viewer_mode: String,
    val perspective_player: Int,
    val choosing_player: Int,
    val active_player: Int,
    val is_active_player: Boolean,
    val can_act: Boolean,
    val turn: Int,
    val step: String,
    val format: String,
    val winner_rel: Int? = null,
    val flash_priority_rel: Int? = null,
    val flash_pass_count: Int = 0,
    val attacking_card_id: String? = null,
    val blocking_card_id: String? = null,
    val must_block_card_id: String? = null,
    val battle_bp_bonus: Int = 0,
    val battle_end_effect: String? = null,
    val opp_no_burst_this_turn: Boolean = false,
    val opp_no_end_attack_step_this_turn: Boolean = false,
    val used_once_per_turn_effects: List<String> = emptyList(),
    val used_once_per_game_effects: List<String> = emptyList(),
    val opened_cards: List<MlCardDto> = emptyList(),
    val opened_by_green_spirit: Boolean = false,
    val opened_by_green_effect: Boolean = false,
    val opened_source_systems: List<String> = emptyList(),
    val opened_hand_count: Int = 0,
    val pending_queue: List<MlPendingDto> = emptyList(),
    val player: MlPlayerDto,
    val opponent: MlPlayerDto,
    val legal_actions: List<MlActionDto> = emptyList()
)

fun parseMlViewer(path: String): Int {
    val raw = Regex("[?&]viewer=([A-Za-z0-9_-]+)").find(path)?.groupValues?.get(1)?.lowercase()
        ?: return ML_VIEWER_AUTO
    return when (raw) {
        "auto" -> ML_VIEWER_AUTO
        "0", "god", "omniscient" -> ML_VIEWER_OMNISCIENT
        "1" -> 1
        "2" -> 2
        else -> ML_VIEWER_AUTO
    }
}

private fun sortedCounts(keys: List<String>): Map<String, Int> {
    val map = linkedMapOf<String, Int>()
    for (k in keys.sorted()) {
        map[k] = (map[k] ?: 0) + 1
    }
    return map
}

private fun mlCardDto(c: CardData): MlCardDto = MlCardDto(
    card_no = c.cardNo,
    category = c.category.name,
    cost = c.cost,
    colors = c.colors.map { it.name }.sorted(),
    reduction_counts = sortedCounts(c.reductionSymbols.map { it.name }),
    symbol_counts = sortedCounts(c.symbols.map { it.name }),
    systems = c.systems,
    lv_costs = c.lvCosts,
    lv_bps = c.lvBps,
    timings = c.timings.map { it.name }.sorted(),
    shinkai = c.shinkai,
    is_contract = c.isContract,
    grandwalker = "創界神" in c.systems
)

private fun mlFieldCardDto(f: FieldCard, state: GameState, ownerCount: Int): MlFieldCardDto {
    val master = CardLoader.allCards()[f.cardNo] ?: OFFICIAL_CARDS[f.cardNo]
    return MlFieldCardDto(
        instance_id = f.instanceId,
        card_no = f.cardNo,
        category = f.category.name,
        cost = f.cost,
        effective_cost = f.effectiveCost(ownerCount),
        base_colors = f.colors.map { it.name }.sorted(),
        effective_colors = f.effectiveColors.map { it.name }.sorted(),
        reduction_counts = sortedCounts(master?.reductionSymbols?.map { it.name } ?: emptyList()),
        symbol_counts = sortedCounts(f.symbols.map { it.name }),
        extra_symbol_colors = f.extraSymbolColors.map { it.name }.sorted(),
        systems = f.systems,
        lv_costs = f.lvCosts,
        lv_bps = f.lvBps,
        timings = master?.timings?.map { it.name }?.sorted() ?: emptyList(),
        shinkai = f.shinkai,
        is_contract = f.isContract,
        grandwalker = f.isGrandwalker,
        soul_state = f.isSoulState,
        cores_normal = f.cores.normal,
        cores_soul = f.cores.soul,
        lv = f.level,
        base_bp = if (f.isSpirit) f.baseBp else null,
        bp_modifier = f.bpModifier,
        effective_bp = if (f.isSpirit) f.effectiveBp(state) else null,
        tenshin_bp = f.tenshinBp,
        exhausted = f.isExhausted,
        heavy_exhausted = f.isHeavyExhausted,
        is_attacking = f.instanceId == state.attackingCardId,
        is_blocking = f.instanceId == state.blockingCardId,
        under_cards = f.underCards.map(::mlCardDto)
    )
}

private fun mlPlayerDto(p: PlayerState, state: GameState, revealHidden: Boolean): MlPlayerDto = MlPlayerDto(
    player_id = p.playerId,
    life = p.life,
    count = p.count,
    reserve_normal = p.reserve.normal,
    reserve_soul = p.reserve.soul,
    trash_normal = p.trash.normal,
    trash_soul = p.trash.soul,
    deck_count = p.deck.size,
    hand_count = p.hand.size,
    exiled_count = p.exiledCards.size,
    hand = if (revealHidden) p.hand.map(::mlCardDto) else emptyList(),
    field = p.field.map { mlFieldCardDto(it, state, p.count) },
    trash_cards = p.trashCards.map(::mlCardDto),
    exiled_cards = p.exiledCards.map(::mlCardDto),
    deck_counts = if (revealHidden) sortedCounts(p.deck.map { it.cardNo }) else null
)

fun buildMlStateDto(state: GameState, room: String, mlViewer: Int = ML_VIEWER_AUTO): MlStateDto {
    val isOmniscient = mlViewer == ML_VIEWER_OMNISCIENT
    val perspectiveId = when (mlViewer) {
        1 -> 1
        2 -> 2
        else -> state.choosingPlayerId
    }
    val viewerMode = when (mlViewer) {
        ML_VIEWER_OMNISCIENT -> "omniscient"
        1, 2 -> "player"
        else -> "auto"
    }
    val perspective = if (perspectiveId == 1) state.player1 else state.player2
    val opp = if (perspectiveId == 1) state.player2 else state.player1
    val canAct = state.winner == null && (mlViewer <= 0 || mlViewer == state.choosingPlayerId)
    val chooser = state.choosingPlayer

    val legalActions = if (canAct) {
        PlaymatEval.listActions(state).map { a ->
            val cardNo = a.handIndex.takeIf { it in chooser.hand.indices }?.let { chooser.hand[it].cardNo }
                ?: a.targetInstanceId?.let { tid -> chooser.field.find { it.instanceId == tid }?.cardNo }
            MlActionDto(
                action_index = a.index,
                action_type = a.type,
                card_no = cardNo,
                hand_index = a.handIndex.takeIf { it >= 0 },
                target_instance_id = a.targetInstanceId,
                effect_target_id = a.effectTargetId,
                cost_to_pay = a.costToPay,
                pay_from = a.payFrom.map { MlCoreAllocDto(it.sourceId, it.normal, it.soul) },
                pay_void_from = a.payVoidFrom.map { MlCoreAllocDto(it.sourceId, it.normal, it.soul) },
                place_from = a.placeFrom.map { MlCoreAllocDto(it.sourceId, it.normal, it.soul) },
                core_moves = a.moves.map { MlCoreMoveDto(it.fromId, it.toId, it.normal, it.soul) },
                vanishing_card_ids = vanishingCardIdsOf(chooser.field, a),
                pending_effect_type = a.pendingEffectType,
                tla_effect = a.tlaEffect
            )
        }
    } else {
        emptyList()
    }

    val pendingQueue = if (canAct) {
        state.choosingPlayerPendingEffects().map { pe ->
            val owner = state.ownerOfPending(pe)
            MlPendingDto(
                card_id = pe.cardInstanceId,
                effect_type = pe.effectType,
                card_no = pe.cardNo,
                owner_rel = if (owner == perspectiveId) 1 else -1
            )
        }
    } else {
        emptyList()
    }

    return MlStateDto(
        room = room,
        viewer_mode = viewerMode,
        perspective_player = perspectiveId,
        choosing_player = state.choosingPlayerId,
        active_player = state.activePlayerId,
        is_active_player = state.activePlayerId == perspectiveId,
        can_act = canAct,
        turn = state.turn,
        step = state.step.name,
        format = state.format.name,
        winner_rel = state.winner?.let { if (it == perspectiveId) 1 else -1 },
        flash_priority_rel = state.flashPriorityPlayerId?.let { if (it == perspectiveId) 1 else -1 },
        flash_pass_count = state.flashPassCount,
        attacking_card_id = state.attackingCardId,
        blocking_card_id = state.blockingCardId,
        must_block_card_id = state.mustBlockInstanceId,
        battle_bp_bonus = state.battleBpBonus,
        battle_end_effect = state.battleEndEffect,
        opp_no_burst_this_turn = state.oppNoBurstThisTurn,
        opp_no_end_attack_step_this_turn = state.oppNoEndAttackStepThisTurn,
        used_once_per_turn_effects = state.usedOncePerTurnEffects.sorted(),
        used_once_per_game_effects = state.usedOncePerGameEffects.sorted(),
        opened_cards = state.openedCards.map(::mlCardDto),
        opened_by_green_spirit = state.openedByGreenSpirit,
        opened_by_green_effect = state.openedByGreenEffect,
        opened_source_systems = state.openedSourceSystems.sorted(),
        opened_hand_count = state.openedHandCount,
        pending_queue = pendingQueue,
        player = mlPlayerDto(perspective, state, revealHidden = true),
        opponent = mlPlayerDto(opp, state, revealHidden = isOmniscient),
        legal_actions = legalActions
    )
}
