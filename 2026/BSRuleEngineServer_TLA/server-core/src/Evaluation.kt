// AI: playmat2 専用の TLA+ 選択肢列挙 & キャッシュ
import bstools.model.*

/**
 * Playmat 用の選択肢列挙管理。すべての合法手列挙を TLA+ (TLC) に委譲し、
 * 同一局面のリクエスト・SSE 配信・確定適用で TLC を重複実行しないようキャッシュする。
 */
object PlaymatEval {
    fun rawActions(state: GameState): List<GameAction> = try {
        bstools.tla.enumerateTlaActions(state)
    } catch (t: Throwable) {
        println("⚠️ TLA+ 列挙に失敗: ${t.message}")
        emptyList()
    }

    private class Evaluated(val key: String, val actions: List<GameAction>)
    private const val CACHE_LIMIT = 64
    private val cache = LinkedHashMap<String, Evaluated>()

    /** ステップ終了のアクション表現 (999) を生成する */
    fun stepEndAction(state: GameState): GameAction? {
        if (!canSelectStepEnd(state)) return null
        val label = when (state.step) {
            Step.MAIN -> "メインステップ終了"
            Step.ATTACK_DECLARATION -> "アタックステップ終了"
            Step.MAIN_2 -> "第2メインステップ終了"
            Step.END -> "ターン終了"
            else -> "ステップ終了"
        }
        return GameAction(
            index = 999,
            type = "END_STEP",
            category = "⏩【ステップ終了】 $label",
            detail = label,
            eval = 0.0
        )
    }

    private fun keyOf(state: GameState): String =
        "${positionHash(state)}:${state.turn}:${state.step}:${state.choosingPlayerId}:${state.coreWindow.sorted()}:" +
            "${state.visitedPositions.size}:${state.visitedPositions.fold(0L) { a, b -> a xor b }}:${identityOf(state)}"

    /**
     * AI: カード個体と手札の並びの識別子。positionHash は場・手札をカード番号の集合として扱うため、同名カード間でコアが
     * AI: 入れ替わった局面や手札の並び替えを同じ局面とみなす。キャッシュのキーには個体ごとの状態を入れる。
     */
    private fun identityOf(state: GameState): String =
        listOf(state.player1, state.player2).joinToString("/") { p ->
            "${p.count}:${p.exiledCards.size}:${p.trash.soul}:" + p.hand.joinToString(",") { it.cardNo } + "|" + p.field.joinToString(",") {
                "${it.instanceId}=${it.cores.normal}.${it.cores.soul}.${if (it.isHeavyExhausted) 2 else if (it.isExhausted) 1 else 0}.${if (it.isSoulState) 1 else 0}.${it.tenshinBp}.${it.underCards.joinToString("+") { u -> u.cardNo }}"
            }
        } + "|${state.attackingCardId}|${state.blockingCardId}|${state.mustBlockInstanceId}|" +
            state.allPendingEffects().joinToString(",") { "${it.cardInstanceId}:${it.effectType}" } +
            "|${state.usedOncePerGameEffects.sorted().joinToString(",")}" +
            "|${state.openedCards.joinToString(",") { it.cardNo }}|${state.openedByGreenSpirit}|${state.openedByGreenEffect}|${state.openedSourceSystems.sorted().joinToString(",")}|${state.openedHandCount}" +
            "|${state.oppNoBurstThisTurn}|${state.oppNoEndAttackStepThisTurn}"

    private fun canEndStep(state: GameState, acts: List<GameAction>): Boolean =
        canSelectStepEnd(state) && acts.none { it.type == "STEP_START_EFFECT" }

    private fun evaluateAll(state: GameState): Evaluated {
        val key = keyOf(state)
        cache[key]?.let { return it }
        val acts = rawActions(state)
        val allActs = if (canEndStep(state, acts)) acts + listOfNotNull(stepEndAction(state)) else acts
        val res = Evaluated(key, allActs)
        if (cache.size >= CACHE_LIMIT) cache.remove(cache.keys.first())
        cache[key] = res
        return res
    }

    /** 表示・適用に使う選択肢 (TLA+ 列挙 + ステップ終了) */
    fun listActions(state: GameState): List<GameAction> = evaluateAll(state).actions

    /** TLA+ のステップ開始時効果を含めてステップ終了が選べるか */
    fun canSelectStepEndNow(state: GameState): Boolean =
        listActions(state).any { it.index == 999 }

    /** 必須選択 (未解決効果またはステップ開始時効果) が残っているか */
    fun hasMandatorySelection(state: GameState): Boolean =
        hasMandatoryPendingEffects(state) || listActions(state).any { it.type == "STEP_START_EFFECT" }
}
