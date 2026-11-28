// AI: 公式ルールマニュアル (スタンダード) との齟齬修正 (2026-11-28) の検証テスト。AI 生成。
package bstools.model

import bstools.model.effects.CardScript
import bstools.model.effects.CardScriptRegistry
import kotlin.test.*

class OfficialRuleComplianceTest {

    private val messages = mutableListOf<String>()

    private fun customSpirit(instanceId: String, cardNo: String, bp: Int, cores: Int = 1): FieldCard =
        FieldCard(
            instanceId = instanceId,
            cardNo = cardNo,
            name = cardNo,
            category = CardCategory.SPIRIT,
            colors = listOf(CardColor.GREEN),
            cores = Cores(cores, 0),
            lvCosts = listOf(1),
            baseSymbols = listOf(CardColor.GREEN),
            lvBps = listOf(bp),
            seq = 9
        )

    private fun act(state: GameState, type: String, target: String? = null) {
        val a = enumerateActions(state).first { it.type == type && (target == null || it.targetInstanceId == target) }
        applyAction(state, a, messages)
    }

    /** 1: ブロック宣言そのものではフラッシュ (マジック・フラッシュ召喚) を使えない */
    @Test
    fun testNoFlashDuringBlockDeclaration() {
        val (state, p1) = TestFixtures.createTestState(step = Step.BLOCK_DECLARATION)
        val attacker = TestFixtures.createSpirit("fc_att", cardNo = "26RSD03-005", normalCores = 1)
        p1.field.add(attacker)
        state.attackingCardId = attacker.instanceId
        val p2 = state.player2
        p2.reserve = Cores(4, 1)
        p2.hand.add(OFFICIAL_CARDS["26RSD03-013"]!!) // ボルテクスシェイブ [フラッシュ]
        p2.hand.add(OFFICIAL_CARDS["26RSD03-001"]!!) // フラッティ [フラッシュ]『相手のアタックステップ』

        val types = enumerateActions(state).map { it.type }.toSet()
        assertEquals(setOf("PASS_BLOCK"), types, "ブロック宣言の選択肢はブロック/ブロックしないのみ: $types")
    }

    /** 1: 同じ手札でも、アタック後のフラッシュタイミングでは防御側がフラッシュを使える */
    @Test
    fun testFlashAvailableInFlashTimingForDefender() {
        val (state, p1) = TestFixtures.createTestState(step = Step.FLASH_TIMING)
        val attacker = TestFixtures.createSpirit("fc_att", cardNo = "26RSD03-005", normalCores = 1)
        p1.field.add(attacker)
        state.attackingCardId = attacker.instanceId
        state.flashPriorityPlayerId = 2
        val p2 = state.player2
        p2.reserve = Cores(4, 1)
        p2.hand.add(OFFICIAL_CARDS["26RSD03-013"]!!)

        val acts = enumerateActions(state)
        assertTrue(acts.any { it.type == "USE_MAGIC" && it.category.contains("ボルテクスシェイブ") })
        assertTrue(acts.any { it.type == "PASS_FLASH" })
    }

    /** 7: フラッシュ判定は構造化タイミング。本文に「フラッシュ」の語があるだけのマジックはフラッシュで使えない */
    @Test
    fun testEffectTimingsAreStructured() {
        assertEquals(setOf(EffectTiming.FLASH), parseEffectTimings("[フラッシュ]相手のスピリット1体を疲労させる。"))
        assertEquals(setOf(EffectTiming.MAIN, EffectTiming.FLASH), parseEffectTimings("[メイン]1枚ドロー。\n[フラッシュ]BP-2000。"))
        assertEquals(setOf(EffectTiming.FLASH), parseEffectTimings("《ソウルマジック：緑》…\n［フラッシュ］手札に戻す。"))
        assertEquals(emptySet(), parseEffectTimings("フラッシュタイミングで使用できない。"))
        assertTrue(EffectTiming.FLASH in OFFICIAL_CARDS["26RSD05-011"]!!.timings)
        assertTrue(EffectTiming.MAIN in OFFICIAL_CARDS["26RSD05-011"]!!.timings)

        val (state, p1) = TestFixtures.createTestState(step = Step.FLASH_TIMING)
        state.activePlayerId = 2
        state.flashPriorityPlayerId = 1
        p1.hand.add(CardData("TEST-MAIN-ONLY", "メイン専用", cost = 0, category = CardCategory.MAGIC, lvCosts = listOf(0),
            effect = "[メイン]フラッシュタイミングでは使えない。"))
        assertTrue(enumerateActions(state).none { it.type == "USE_MAGIC" }, "メイン専用マジックはフラッシュタイミングで列挙しない")
    }

    /** 2: シンボル0のスピリットのアタックはライフを減らさない (最低1にしない) */
    @Test
    fun testZeroSymbolAttackerDealsNoLifeDamage() {
        val (state, p1) = TestFixtures.createTestState(step = Step.ATTACK_DECLARATION)
        val p2 = state.player2
        val attacker = TestFixtures.createSpirit("fc_att", cardNo = "26RSD03-005", normalCores = 1)
        attacker.baseSymbols = emptyList()
        p1.field.add(attacker)

        val attack = enumerateActions(state).first { it.type == "ATTACK" }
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
        var stepAtBattleEnd: Step? = null
        val probe = object : CardScript {
            override val cardNo = "26RSD03-005"
            override fun onBattleEnd(state: GameState, attacker: FieldCard, owner: PlayerState, messages: MutableList<String>) {
                stepAtBattleEnd = state.step
            }
        }
        val original = CardScriptRegistry.get("26RSD03-005")
        CardScriptRegistry.register(probe)
        try {
            act(state, "ATTACK"); act(state, "PASS_FLASH"); act(state, "PASS_FLASH")
            act(state, "PASS_BLOCK")
        } finally {
            if (original != null) CardScriptRegistry.register(original) else CardScriptRegistry.unregister("26RSD03-005")
        }
        assertEquals(Step.BATTLE_RESOLUTION, stepAtBattleEnd, "バトル終了時効果はバトル解決ステップから発揮される")
        assertEquals(4, p2.life)
        assertEquals(Step.ATTACK_DECLARATION, state.step)
    }

    /** B: バトルでの破壊時に『破壊時』効果がトラッシュへ置く前に呼ばれる。消滅では呼ばれない */
    @Test
    fun testOnDestroyCalledOnBattleDestructionOnly() {
        val calls = mutableListOf<Pair<Boolean, Boolean>>() // (isVanished, まだ場にいるか)
        val script = object : CardScript {
            override val cardNo = "TEST-DESTROY"
            override fun onDestroy(state: GameState, card: FieldCard, player: PlayerState, isVanished: Boolean, messages: MutableList<String>) {
                calls.add(isVanished to player.field.any { it.instanceId == card.instanceId })
            }
        }
        CardScriptRegistry.register(script)
        try {
            val (state, p1) = TestFixtures.createTestState(step = Step.ATTACK_DECLARATION)
            val p2 = state.player2
            p1.field.add(TestFixtures.createSpirit("fc_att", cardNo = "26RSD03-005", normalCores = 1)) // BP5000
            val blocker = customSpirit("fc_blk", "TEST-DESTROY", bp = 1000)
            p2.field.add(blocker)

            act(state, "ATTACK"); act(state, "PASS_FLASH"); act(state, "PASS_FLASH")
            act(state, "BLOCK", blocker.instanceId)
            act(state, "PASS_FLASH"); act(state, "PASS_FLASH")

            assertEquals(listOf(false to true), calls, "破壊時効果は1回、トラッシュへ置く前に呼ばれる")
            assertTrue(p2.field.none { it.instanceId == blocker.instanceId })

            // 消滅 (コア0) は破壊ではない
            calls.clear()
            p2.field.add(customSpirit("fc_vanish", "TEST-DESTROY", bp = 1000, cores = 0))
            resolveVanish(p2, messages)
            assertTrue(calls.isEmpty(), "消滅では破壊時効果を呼ばない")
        } finally {
            CardScriptRegistry.unregister("TEST-DESTROY")
        }
    }

    /** 6: ブロッカー側の『バトル終了時』効果も発揮される */
    @Test
    fun testBlockerBattleEndEffectTriggers() {
        val ended = mutableListOf<String>()
        val script = object : CardScript {
            override val cardNo = "TEST-BATTLEEND"
            override fun onBattleEnd(state: GameState, attacker: FieldCard, owner: PlayerState, messages: MutableList<String>) {
                ended.add(attacker.instanceId)
            }
        }
        CardScriptRegistry.register(script)
        try {
            val (state, p1) = TestFixtures.createTestState(step = Step.ATTACK_DECLARATION)
            val p2 = state.player2
            p1.field.add(TestFixtures.createSpirit("fc_att", cardNo = "26RSD03-002", normalCores = 1)) // パッファー BP2000
            val blocker = customSpirit("fc_blk", "TEST-BATTLEEND", bp = 9000)
            p2.field.add(blocker)

            act(state, "ATTACK"); act(state, "PASS_FLASH"); act(state, "PASS_FLASH")
            act(state, "BLOCK", blocker.instanceId)
            act(state, "PASS_FLASH"); act(state, "PASS_FLASH")

            assertEquals(listOf(blocker.instanceId), ended, "生き残ったブロッカーのバトル終了時効果が発揮される")
        } finally {
            CardScriptRegistry.unregister("TEST-BATTLEEND")
        }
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

    /** AI: 最奥：緑淵深 の【起動：メイン】は [Lv2]《真界放》。Lv1 (コア0個) では選択肢に出ず、ソウルコアで Lv2 なら出る */
    @Test
    fun testGreenDepthsActivationRequiresLv2() {
        val (state, p1) = TestFixtures.createTestState(p1ReserveNormal = 0, p1ReserveSoul = 0, step = Step.MAIN)
        val c = OFFICIAL_CARDS["26RSD03-010"]!!
        fun nexus(normal: Int, soul: Int) = FieldCard(
            instanceId = "fc_depths", cardNo = c.cardNo, name = c.name, category = c.category, colors = c.colors,
            cores = Cores(normal, soul), lvCosts = c.lvCosts, baseSymbols = c.symbols, systems = c.systems,
            seq = 1, cost = c.cost, shinkai = c.shinkai
        )
        p1.hand.add(OFFICIAL_CARDS["26RSD03-002"]!!) // コスト4以下の甲魚
        val lv1 = nexus(0, 0)
        p1.field.add(lv1)
        assertEquals(1, lv1.level)
        assertTrue(enumerateActions(state).none { it.type == "ACTIVATE_FIELD" }, "Lv1 では [Lv2] の起動効果を選べない")

        p1.field.clear()
        val lv2 = nexus(0, 1)
        p1.field.add(lv2)
        assertEquals(2, lv2.level)
        assertTrue(enumerateActions(state).any { it.type == "ACTIVATE_FIELD" }, "ソウルコアで Lv2 なら起動効果を選べる")
    }

    /** AI: オープン (公開) したカードの記録は公開した手の直後だけ。次の手・ステップ進行で消える (公開後はデッキの下にある) */
    @Test
    fun testOpenedCardsClearedAfterNextAction() {
        val (state, p1) = TestFixtures.createTestState(p1ReserveNormal = 2, p1ReserveSoul = 0, step = Step.MAIN)
        val c = OFFICIAL_CARDS["26RSD03-010"]!!
        p1.field.add(FieldCard(
            instanceId = "fc_depths", cardNo = c.cardNo, name = c.name, category = c.category, colors = c.colors,
            cores = Cores(0, 1), lvCosts = c.lvCosts, baseSymbols = c.symbols, systems = c.systems,
            seq = 1, cost = c.cost, shinkai = c.shinkai
        ))
        p1.hand.add(OFFICIAL_CARDS["26RSD03-002"]!!)
        p1.deck.add(OFFICIAL_CARDS["26RSD03-005"]!!)

        act(state, "ACTIVATE_FIELD")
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
