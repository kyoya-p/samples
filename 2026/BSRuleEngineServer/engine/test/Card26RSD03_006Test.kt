// AI: [26RSD03-006] 海幻コエラ＝カンサス 召喚時効果のテスト。AI 生成。
package bstools.model

import kotlin.test.*

class Card26RSD03_006Test {
    private val messages = mutableListOf<String>()

    /** 甲魚のパッファー (疲労) とモラモーラが場にいる局面で、コエラ＝カンサスをリザーブのコアだけで召喚する */
    private fun summonCoela(puffExhausted: Boolean = true): Triple<GameState, FieldCard, FieldCard> {
        val (state, p1) = TestFixtures.createTestState(p1ReserveNormal = 6, p1ReserveSoul = 0, step = Step.MAIN)
        val puffer = TestFixtures.createSpirit("fc_puf", cardNo = "26RSD03-002", normalCores = 1, isExhausted = puffExhausted)
        val mora = TestFixtures.createSpirit("fc_mor", cardNo = "26RSD03-005", normalCores = 1)
        p1.field.add(puffer)
        p1.field.add(mora)
        p1.hand.add(OFFICIAL_CARDS["26RSD03-006"]!!)
        val summon = enumerateActions(state).first {
            it.type == "SUMMON" && it.category.contains("コエラ") &&
                it.payFrom.all { a -> a.sourceId == "Reserve" } && it.placeFrom.all { a -> a.sourceId == "Reserve" } &&
                it.placeFrom.sumOf { a -> a.normal + a.soul } == 1
        }
        applyAction(state, summon, messages)
        return Triple(state, puffer, mora)
    }

    @Test
    fun testPlaceVoidCoreOnDesignatedKogyoThenRefresh() {
        val (state, puffer, mora) = summonCoela()
        // 1段目: このスピリット以外の甲魚スピリット (パッファー・モラモーラ) + 指定しない
        assertEquals(Card26RSD03_006Placeholder.CORE, state.pendingEffect?.effectType)
        val coreChoices = enumerateActions(state)
        assertEquals(setOf(puffer.instanceId, mora.instanceId, null), coreChoices.map { it.effectTargetId }.toSet())
        assertTrue(coreChoices.all { it.type == "RESOLVE_PENDING_EFFECT" })
        assertFalse(canSelectStepEnd(state), "指定するまでステップ終了できない")

        applyAction(state, coreChoices.first { it.effectTargetId == puffer.instanceId }, messages)
        assertEquals(2, puffer.cores.total, "ボイドからコア1個を置いた")

        // 2段目: 疲労状態の甲魚 (パッファー) がいるので回復の指定
        assertEquals(Card26RSD03_006Placeholder.REFRESH, state.pendingEffect?.effectType)
        val refreshChoices = enumerateActions(state)
        assertEquals(setOf(puffer.instanceId, null), refreshChoices.map { it.effectTargetId }.toSet())
        applyAction(state, refreshChoices.first { it.effectTargetId == puffer.instanceId }, messages)
        assertFalse(puffer.isExhausted, "回復した")
        assertNull(state.pendingEffect)
        assertTrue(canSelectStepEnd(state))
    }

    @Test
    fun testBothDesignationsCanBeDeclined() {
        val (state, puffer, mora) = summonCoela()
        applyAction(state, enumerateActions(state).first { it.effectTargetId == null }, messages)
        assertEquals(1, puffer.cores.total)
        assertEquals(1, mora.cores.total)
        assertEquals(Card26RSD03_006Placeholder.REFRESH, state.pendingEffect?.effectType, "1段目を指定しなくても2段目は発生する")
        applyAction(state, enumerateActions(state).first { it.effectTargetId == null }, messages)
        assertTrue(puffer.isExhausted, "回復しない")
        assertNull(state.pendingEffect)
    }

    @Test
    fun testNoRefreshStageWithoutExhaustedKogyo() {
        val (state, puffer, _) = summonCoela(puffExhausted = false)
        applyAction(state, enumerateActions(state).first { it.effectTargetId == puffer.instanceId }, messages)
        assertEquals(2, puffer.cores.total)
        assertNull(state.pendingEffect, "疲労状態の甲魚がいなければ回復の指定は無い")
    }
}

/** AI: テストから参照する未解決効果の種類 (カード定義の定数) */
private object Card26RSD03_006Placeholder {
    val CORE = bstools.model.cards.Card26RSD03_006.ON_SUMMON_CORE
    val REFRESH = bstools.model.cards.Card26RSD03_006.ON_SUMMON_REFRESH
}
