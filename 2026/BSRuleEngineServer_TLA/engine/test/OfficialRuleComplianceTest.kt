// AI: 公式ルールマニュアル (スタンダード) との齟齬修正 (2026-11-28) の検証テスト。AI 生成。
package bstools.model

import kotlin.test.*

class OfficialRuleComplianceTest {

    private val messages = mutableListOf<String>()

    private fun act(state: GameState, type: String, target: String? = null) {
        val p = state.choosingPlayer
        val a = when (type) {
            "ATTACK" -> buildAttackAction(state, p.field.first { target == null || it.instanceId == target })
            "BLOCK" -> buildBlockAction(state, p.field.first { it.instanceId == target }, forced = false)
            "PASS_BLOCK" -> buildPassBlockAction(state)
            "PASS_FLASH" -> buildPassFlashAction(state)
            "MOVE_CORE" -> GameAction(
                1, "MOVE_CORE", "", "",
                moves = listOf(CoreMove("Reserve", p.field.first().instanceId, "R", p.field.first().displayName, normal = 1, soul = 0))
            )
            else -> error("Unsupported test action: $type")
        }
        applyAction(state, a, messages)
    }

    /** 7: フラッシュ判定は構造化タイミング */
    @Test
    fun testEffectTimingsAreStructured() {
        assertEquals(setOf(EffectTiming.FLASH), parseEffectTimings("[フラッシュ]相手のスピリット1体を疲労させる。"))
        assertEquals(setOf(EffectTiming.MAIN, EffectTiming.FLASH), parseEffectTimings("[メイン]1枚ドロー。\n[フラッシュ]BP-2000。"))
        assertEquals(setOf(EffectTiming.FLASH), parseEffectTimings("《ソウルマジック：緑》…\n［フラッシュ］手札に戻す。"))
        assertEquals(emptySet(), parseEffectTimings("フラッシュタイミングで使用できない。"))
        assertTrue(EffectTiming.FLASH in OFFICIAL_CARDS["26RSD05-011"]!!.timings)
        assertTrue(EffectTiming.MAIN in OFFICIAL_CARDS["26RSD05-011"]!!.timings)
    }

    /** 2: シンボル0のスピリットのアタックはライフを減らさない (最低1にしない) */
    @Test
    fun testZeroSymbolAttackerDealsNoLifeDamage() {
        val (state, p1) = TestFixtures.createTestState(step = Step.ATTACK_DECLARATION)
        val p2 = state.player2
        val attacker = TestFixtures.createSpirit("fc_att", cardNo = "26RSD03-005", normalCores = 1)
        attacker.baseSymbols = emptyList()
        p1.field.add(attacker)

        val attack = buildAttackAction(state, attacker)
        assertTrue(attack.detail.contains("通ればライフ-)"), "シンボル0ならライフ減少は0: ${attack.detail}")
        applyAction(state, attack, messages)
        act(state, "PASS_FLASH"); act(state, "PASS_FLASH")
        act(state, "PASS_BLOCK")
        assertEquals(5, p2.life)
        assertEquals(3, p2.reserve.normal)
        assertEquals(Step.ATTACK_DECLARATION, state.step)
    }

    /** A: 第1フラッシュ中にアタッカーが場を離れたらバトル終了 (ブロック宣言へ進まず、ライフも減らない) */
    @Test
    fun testAttackerLeavingDuringFlashEndsBattle() {
        val (state, p1) = TestFixtures.createTestState(step = Step.ATTACK_DECLARATION)
        val p2 = state.player2
        val attacker = TestFixtures.createSpirit("fc_att", cardNo = "26RSD03-005", normalCores = 1)
        p1.field.add(attacker)

        act(state, "ATTACK")
        p1.field.remove(attacker) // 効果で場を離れた想定
        act(state, "PASS_FLASH"); act(state, "PASS_FLASH")

        assertEquals(Step.ATTACK_DECLARATION, state.step)
        assertNull(state.attackingCardId)
        assertEquals(5, p2.life)
        assertTrue(messages.any { it.contains("バトル終了") })
    }

    /** ブロックなしでもバトル解決を経由してライフが減る */
    @Test
    fun testPassBlockResolvesInBattleResolution() {
        val (state, p1) = TestFixtures.createTestState(step = Step.ATTACK_DECLARATION)
        val p2 = state.player2
        p1.field.add(TestFixtures.createSpirit("fc_att", cardNo = "26RSD03-005", normalCores = 1))

        act(state, "ATTACK"); act(state, "PASS_FLASH"); act(state, "PASS_FLASH")
        act(state, "PASS_BLOCK")

        assertEquals(4, p2.life)
        assertEquals(4, p2.reserve.normal)
        assertEquals(Step.ATTACK_DECLARATION, state.step)
    }

    /** 6: 甲手スクィードの『アタック中』バトル終了時回復は、ブロッカーとしては発揮しない */
    @Test
    fun testSqueedBlockingDoesNotRefresh() {
        val (state, p1) = TestFixtures.createTestState(step = Step.ATTACK_DECLARATION)
        val p2 = state.player2
        p1.field.add(TestFixtures.createSpirit("fc_att", cardNo = "26RSD03-002", normalCores = 1)) // BP2000
        val squeed = TestFixtures.createSpirit("fc_squeed", cardNo = "26RSD03-X01", normalCores = 3)
        p2.field.add(squeed)
        assertEquals(2, squeed.level)

        act(state, "ATTACK"); act(state, "PASS_FLASH"); act(state, "PASS_FLASH")
        act(state, "BLOCK", squeed.instanceId)
        act(state, "PASS_FLASH"); act(state, "PASS_FLASH")

        assertTrue(p2.field.contains(squeed), "スクィードはBP勝ちで生き残る")
        assertTrue(squeed.isExhausted, "ブロッカーとしてはアタック中効果の回復をしない")
    }

    /** AI: オープン (公開) したカードの記録は公開した手の直後だけ。次の手・ステップ進行で消える (公開後はデッキの下にある) */
    @Test
    fun testOpenedCardsClearedAfterNextAction() {
        val (state, p1) = TestFixtures.createTestState(p1ReserveNormal = 2, p1ReserveSoul = 0, step = Step.MAIN)
        p1.field.add(TestFixtures.createSpirit("fc_s", cardNo = "26RSD03-005", normalCores = 1))
        state.openedCards.add(OFFICIAL_CARDS["26RSD03-002"]!!)
        assertEquals(listOf("26RSD03-002"), state.openedCards.map { it.cardNo }, "公開した手の直後は記録される")

        act(state, "MOVE_CORE")
        assertTrue(state.openedCards.isEmpty(), "次の手で公開の記録は消える")

        state.openedCards.add(OFFICIAL_CARDS["26RSD03-002"]!!)
        advanceStep(state, messages)
        assertTrue(state.openedCards.isEmpty(), "ステップ進行でも消える")
    }

    /** D: 解決すべき効果が残っている間・ブロック/フラッシュ中は「ステップ終了」を選べない */
    @Test
    fun testStepEndBlockedWhileMandatoryEffectsRemain() {
        val (state, p1) = TestFixtures.createTestState(step = Step.MAIN)
        val spirit = TestFixtures.createSpirit("fc_s", cardNo = "26RSD03-005", normalCores = 1)
        p1.field.add(spirit)
        assertTrue(canSelectStepEnd(state))

        state.pendingEffect = PendingEffect(spirit.instanceId, "TEST")
        assertFalse(canSelectStepEnd(state), "未解決効果があればステップ終了不可")
        state.pendingEffect = null

        state.step = Step.BLOCK_DECLARATION
        assertFalse(canSelectStepEnd(state))
        state.step = Step.FLASH_TIMING
        assertFalse(canSelectStepEnd(state))
    }
}
