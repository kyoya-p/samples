package bstools.model.cards

import bstools.model.*

/**
 * [26RSD03-006] 海幻コエラ＝カンサス
 *
 * 効果テキスト:
 * [Lv1-2]『召喚時』このスピリット以外の系統：「甲魚」を持つ自分のスピリット1体を指定できる。ボイドからコア1個をそれに置く。
 * その後、疲労状態の系統：「甲魚」を持つ自分のスピリットがいるなら、自分のスピリット1体を指定できる。それを回復させる。
 *
 * AI: 召喚時効果を実装 (2026-11-28)。どちらの「指定できる」も任意なので、未解決効果として対象ごと + 指定しない を選ばせる。
 * AI: 1段目 ON_SUMMON_CORE (コアを置く) → 2段目 ON_SUMMON_REFRESH (回復)。2段目は1段目で指定しなくても条件を満たせば発生する。
 */
object Card26RSD03_006 : CardDefinition {
    override val data: CardData = CardData(
cardNo = "26RSD03-006", name = "海幻コエラ＝カンサス", cost = 5,
        colors = listOf(CardColor.GREEN),
        reductionSymbols = listOf(CardColor.GREEN, CardColor.GREEN),
        category = CardCategory.SPIRIT, lvCosts = listOf(1, 3),
        symbols = listOf(CardColor.GREEN), systems = listOf("甲魚"),
        effect = "[Lv1-2]『召喚時』このスピリット以外の系統：「甲魚」を持つ自分のスピリット1体を指定できる。ボイドからコア1個をそれに置く。その後、疲労状態の系統：「甲魚」を持つ自分のスピリットがいるなら、自分のスピリット1体を指定できる。それを回復させる。",
        lvBps = listOf(4000, 6000), shinkai = false
    )

    /** AI: 未解決効果の種類 (1段目: ボイドからコアを置く / 2段目: 回復させる) */
    const val ON_SUMMON_CORE = "ON_SUMMON_CORE"
    const val ON_SUMMON_REFRESH = "ON_SUMMON_REFRESH"
    private const val KOGYO = "甲魚"

    /** AI: 1段目の対象: このスピリット以外の、系統「甲魚」を持つ自分のスピリット */
    private fun coreTargets(card: FieldCard, player: PlayerState): List<FieldCard> =
        player.field.filter { it.instanceId != card.instanceId && it.category == CardCategory.SPIRIT && KOGYO in it.systems }

    /** AI: 2段目の対象: 回復させる意味のある (疲労状態の) 自分のスピリット */
    private fun refreshTargets(player: PlayerState): List<FieldCard> =
        player.field.filter { it.category == CardCategory.SPIRIT && it.isExhausted }

    /** AI: 2段目の条件: 疲労状態の系統「甲魚」を持つ自分のスピリットがいる */
    private fun refreshAvailable(player: PlayerState): Boolean =
        player.field.any { it.category == CardCategory.SPIRIT && it.isExhausted && KOGYO in it.systems }

    private fun startRefreshStage(state: GameState, card: FieldCard, player: PlayerState, messages: MutableList<String>) {
        if (!refreshAvailable(player)) return
        state.pendingEffect = PendingEffect(card.instanceId, ON_SUMMON_REFRESH, "回復させる自分のスピリットを選択")
        messages.add("🌀 【海幻コエラ＝カンサス】召喚時効果: 回復させる自分のスピリットを選択できます")
    }

    override fun onSummon(state: GameState, card: FieldCard, player: PlayerState, messages: MutableList<String>) {
        if (card.level < 1) return
        if (coreTargets(card, player).isNotEmpty()) {
            state.pendingEffect = PendingEffect(card.instanceId, ON_SUMMON_CORE, "ボイドからコア1個を置く自分の甲魚スピリットを選択")
            messages.add("🌀 【海幻コエラ＝カンサス】召喚時効果: ボイドからコア1個を置くスピリットを選択できます")
        } else {
            startRefreshStage(state, card, player, messages)
        }
    }

    override fun enumeratePendingEffectActions(
        state: GameState,
        card: FieldCard,
        player: PlayerState,
        pending: PendingEffect,
        nextIndex: () -> Int
    ): List<GameAction> {
        val isCore = when (pending.effectType) {
            ON_SUMMON_CORE -> true
            ON_SUMMON_REFRESH -> false
            else -> return emptyList()
        }
        val targets = if (isCore) coreTargets(card, player) else refreshTargets(player)
        val category = if (isCore) "🌀【召喚時効果: コア】 ${card.displayName}" else "🌀【召喚時効果: 回復】 ${card.displayName}"
        fun describe(t: FieldCard): String =
            if (isCore) {
                val after = levelFor(t.lvCosts, t.cores.total + 1, t.cores.soul, t.shinkai)
                "「${t.displayName}」にボイドからコア1個を置く (Lv${t.level}→Lv$after)"
            } else {
                "「${t.displayName}」を回復させる${if (t.isHeavyExhausted) " (重疲労 → 疲労)" else ""}"
            }
        val acts = targets.map { t ->
            GameAction(index = nextIndex(), type = "RESOLVE_PENDING_EFFECT", category = category, detail = describe(t),
                targetInstanceId = card.instanceId, effectTargetId = t.instanceId)
        }.toMutableList()
        acts.add(GameAction(index = nextIndex(), type = "RESOLVE_PENDING_EFFECT", category = category, detail = "指定しない",
            targetInstanceId = card.instanceId, effectTargetId = null))
        return acts
    }

    override fun onResolvePendingEffect(
        state: GameState,
        card: FieldCard,
        player: PlayerState,
        action: GameAction,
        messages: MutableList<String>
    ) {
        val target = action.effectTargetId?.let { id -> player.field.find { it.instanceId == id } }
        if (action.category.contains("召喚時効果: コア")) {
            if (target != null) {
                target.cores.add(1)
                messages.add("🌀 【海幻コエラ＝カンサス】召喚時効果: 「${target.displayName}」にボイドからコア1個を置いた")
            } else {
                messages.add("🌀 【海幻コエラ＝カンサス】召喚時効果: コアを置くスピリットを指定しなかった")
            }
            // その後、疲労状態の甲魚スピリットがいるなら回復の指定へ
            startRefreshStage(state, card, player, messages)
        } else if (action.category.contains("召喚時効果: 回復")) {
            if (target != null) {
                target.refresh()
                messages.add("🌀 【海幻コエラ＝カンサス】召喚時効果: 「${target.displayName}」を回復させた")
            } else {
                messages.add("🌀 【海幻コエラ＝カンサス】召喚時効果: 回復させるスピリットを指定しなかった")
            }
        }
    }
}
