package bstools.model

import bstools.model.cards.Card26RSD03_002
import bstools.model.cards.Card26RSD03_010
import bstools.model.cards.Card26RSD03_X01
import bstools.model.effects.*
import kotlin.test.*

class CardPluginAndEffectsTest {

    @BeforeTest
    fun setup() {
        // Ensure standard scripts are registered before each test
    }

    @AfterTest
    fun tearDown() {
        // Restore standard scripts after each test
    }



    @Test
    fun testDynamicPluginAdapterRegistration() {
        val (state, p1) = TestFixtures.createTestState(p1ReserveNormal = 4, p1ReserveSoul = 0, step = Step.MAIN_2)
        val pufferCard = OFFICIAL_CARDS["26RSD03-002"]!!
        p1.hand.add(pufferCard)

        // Create a custom external plugin that places 2 cores to Reserve instead of 1 to Trash
        val customPlugin = object : CardEffectPlugin {
            override val pluginName: String = "TestCustomPlugin"
            override val supportedCardNos: Set<String> = setOf("26RSD03-002")

            override fun handleEvent(event: EffectEvent): EffectResult? {
                if (event.eventType == "ON_SUMMON" && event.cardNo == "26RSD03-002") {
                    return EffectResult(
                        message = "Custom plugin invoked: +2 cores to Reserve from Void",
                        commands = listOf(
                            EffectCommand(
                                type = "ADD_CORE",
                                source = "Void",
                                target = "Reserve",
                                count = 2
                            )
                        )
                    )
                }
                return null
            }
        }

        // Register custom plugin via PluginCardScript adapter
        val adapter = PluginCardScript(customPlugin, "26RSD03-002")
        CardScriptRegistry.register(adapter)

        val summonAction = GameAction(
            index = 1,
            type = "SUMMON",
            category = "SUMMON",
            detail = "Summon Puffer with custom plugin",
            handIndex = 0,
            costToPay = 2,
            payFrom = listOf(CoreAlloc("Reserve", "R", normal = 2, soul = 0)),
            placeFrom = listOf(CoreAlloc("Reserve", "R", normal = 1, soul = 0))
        )
        val messages = mutableListOf<String>()
        applyAction(state, summonAction, messages)

        // Cost: 2 moved to Trash (trash = 2)
        assertEquals(2, p1.trash.normal)
        // Reserve: initial 4 - 2 (paid) - 1 (placed) + 2 (custom plugin from Void) = 3
        assertEquals(3, p1.reserve.normal)
        assertTrue(messages.any { it.contains("Custom plugin invoked") })
    }





    @Test
    fun testFlashTimingPriorityDefendingPlayerFirstThenAttacker() {
        val (state, p1) = TestFixtures.createTestState(p1ReserveNormal = 4, p1ReserveSoul = 1, step = Step.ATTACK_DECLARATION)
        val p2 = state.player2
        p2.reserve.normal = 2

        // P1 has Rashead on field and Vortex Shave (26RSD03-013) [フラッシュ] in hand
        val rashead = TestFixtures.createSpirit("fc_rashead", cardNo = "26RSD03-003", normalCores = 2)
        p1.field.add(rashead)

        val vortexShave = OFFICIAL_CARDS["26RSD03-013"]!!
        p1.hand.add(vortexShave)

        // Opponent has a spirit
        val oppSpirit = TestFixtures.createSpirit("fc_opp", cardNo = "26RSD03-001", normalCores = 1)
        p2.field.add(oppSpirit)

        // P1 declares attack
        val attackAction = enumerateActions(state).first { it.type == "ATTACK" }
        val messages = mutableListOf<String>()
        applyAction(state, attackAction, messages)

        // Game enters FLASH_TIMING: defending player (P2) chooses first!
        assertEquals(Step.FLASH_TIMING, state.step)
        assertEquals(2, state.choosingPlayerId, "Defending player (P2) must choose first in Flash Timing (総合ルール 8-1-2-1)")

        // P2 (defender) passes flash
        val p2FlashActions = enumerateActions(state)
        val p2PassAction = p2FlashActions.first { it.type == "PASS_FLASH" }
        applyAction(state, p2PassAction, messages)

        // Priority now alternates to attacking player (P1)
        assertEquals(Step.FLASH_TIMING, state.step, "State remains in FLASH_TIMING after 1 pass")
        assertEquals(1, state.choosingPlayerId, "Attacking player (P1) now chooses after P2 passes")

        // Enumerate flash actions for attacker (P1)
        val p1FlashActions = enumerateActions(state)
        val magicActions = p1FlashActions.filter { it.type == "USE_MAGIC" }
        assertTrue(magicActions.isNotEmpty(), "Must enumerate Flash Magic (Vortex Shave) for attacker in Flash Timing")
        assertTrue(magicActions.any { it.category.contains("ボルテクスシェイブ") }, "Magic actions must include Vortex Shave: ${magicActions.map { it.category }}")

        // Attacker (P1) uses Vortex Shave
        val magicAct = magicActions.first()
        applyAction(state, magicAct, messages)

        assertTrue(p1.hand.isEmpty(), "Magic card in hand must be consumed")
        assertTrue(messages.any { it.contains("「ボルテクスシェイブ」を使用") })
        assertEquals(Step.FLASH_TIMING, state.step, "State remains in FLASH_TIMING after using flash magic")

        // Using magic transfers priority back to P2 (defender)
        assertEquals(2, state.choosingPlayerId, "Using flash magic transfers priority back to opponent (P2)")

        // P2 passes flash
        val p2Pass2 = enumerateActions(state).first { it.type == "PASS_FLASH" }
        applyAction(state, p2Pass2, messages)

        // Priority back to P1
        assertEquals(1, state.choosingPlayerId, "P1 gets priority after P2 passes")

        // P1 now also passes flash -> consecutive passes = 2
        val p1Pass = enumerateActions(state).first { it.type == "PASS_FLASH" }
        applyAction(state, p1Pass, messages)

        // Both passed consecutively -> advances to BLOCK_DECLARATION
        assertEquals(Step.BLOCK_DECLARATION, state.step, "Passing flash consecutively must advance to BLOCK_DECLARATION")
        assertEquals(2, state.choosingPlayerId, "Defending player (P2) chooses in BLOCK_DECLARATION")
    }






    /**
     * 総合ルール 8-1-4: ブロック宣言後、第2フラッシュタイミングが発生し、
     * 防御側から優先権を得て、2連続パス後にバトル解決 (BP勝負) が行われる。
     */
    @Test
    fun testBlockFollowedBySecondFlashTimingAndBattleResolution() {
        val (state, p1) = TestFixtures.createTestState(step = Step.ATTACK_DECLARATION)
        val p2 = state.player2

        // P1: アタッカー (BP5000)
        val attacker = TestFixtures.createSpirit("fc_att", cardNo = "26RSD03-005", normalCores = 1) // モラモーラ Lv1 BP5000
        p1.field.add(attacker)

        // P2: ブロッカー (BP2000)
        val blocker = TestFixtures.createSpirit("fc_blk", cardNo = "26RSD03-002", normalCores = 1) // パッファー Lv1 BP2000
        p2.field.add(blocker)

        val messages = mutableListOf<String>()

        // 1. P1 アタック宣言
        val attackAction = enumerateActions(state).first { it.type == "ATTACK" }
        applyAction(state, attackAction, messages)
        assertEquals(Step.FLASH_TIMING, state.step, "第1フラッシュへ")

        // 2. 第1フラッシュ: P2パス ➔ P1パス
        val p2Pass1 = enumerateActions(state).first { it.type == "PASS_FLASH" }
        applyAction(state, p2Pass1, messages)
        val p1Pass1 = enumerateActions(state).first { it.type == "PASS_FLASH" }
        applyAction(state, p1Pass1, messages)

        assertEquals(Step.BLOCK_DECLARATION, state.step, "第1フラッシュ2連続パスでブロック宣言ステップへ")

        // 3. P2 ブロック宣言
        val blockAction = enumerateActions(state).first { it.type == "BLOCK" }
        applyAction(state, blockAction, messages)

        // 4. 総合ルール 8-1-4: 即BP比べにならず、ブロック後フラッシュタイミング (第2フラッシュ) へ移行！
        assertEquals(Step.FLASH_TIMING, state.step, "ブロック後は第2フラッシュタイミングへ進むこと")
        assertEquals(blocker.instanceId, state.blockingCardId, "blockingCardIdが保持されていること")
        assertEquals(2, state.choosingPlayerId, "第2フラッシュも防御側 (P2) から優先権開始")

        // 5. 第2フラッシュ: P2パス ➔ P1へ優先権
        val p2Pass2 = enumerateActions(state).first { it.type == "PASS_FLASH" }
        applyAction(state, p2Pass2, messages)
        assertEquals(Step.FLASH_TIMING, state.step)
        assertEquals(1, state.choosingPlayerId, "P2パス後、攻撃側 (P1) へ優先権移動")

        // 6. P1パス (2連続パス) ➔ バトル解決 (BP勝負) が実行され、BPの低いブロッカーが破壊される！
        val p1Pass2 = enumerateActions(state).first { it.type == "PASS_FLASH" }
        applyAction(state, p1Pass2, messages)

        assertTrue(messages.any { it.contains("バトル解決") }, "バトル解決メッセージが出力されていること")
        assertTrue(messages.any { it.contains("パッファー") && it.contains("破壊") }, "パッファー破壊メッセージが出力されていること")
        assertNull(state.blockingCardId, "バトル解決後は blockingCardId がクリアされること")
        assertNull(state.attackingCardId, "バトル解決後は attackingCardId がクリアされること")
        assertEquals(Step.ATTACK_DECLARATION, state.step, "バトル解決後は次のアタック宣言ステップへ復帰すること")
        assertTrue(p2.field.isEmpty(), "BP2000のパッファーがBP5000のモラモーラに破壊されてフィールドから消えていること")
        assertEquals(1, p2.trashCards.size, "破壊されたパッファーはトラッシュへ")
    }

    /**
     * 総合ルール 8-1-4-1: ブロックしない (PASS_BLOCK) 場合は第2フラッシュは発生せず、
     * AI: バトル解決でライフダメージ処理を行ってアタック宣言ステップへ戻る。
     */
    @Test
    fun testPassBlockSkipsSecondFlashTiming() {
        val (state, p1) = TestFixtures.createTestState(step = Step.ATTACK_DECLARATION)
        val p2 = state.player2
        val initialLife = p2.life

        val attacker = TestFixtures.createSpirit("fc_att", cardNo = "26RSD03-005", normalCores = 1)
        p1.field.add(attacker)

        val messages = mutableListOf<String>()

        // アタック宣言 ➔ 第1フラッシュ (両者パス) ➔ ブロック宣言
        applyAction(state, enumerateActions(state).first { it.type == "ATTACK" }, messages)
        applyAction(state, enumerateActions(state).first { it.type == "PASS_FLASH" }, messages)
        applyAction(state, enumerateActions(state).first { it.type == "PASS_FLASH" }, messages)

        assertEquals(Step.BLOCK_DECLARATION, state.step)

        // ブロックしない (スルー)
        val passBlock = enumerateActions(state).first { it.type == "PASS_BLOCK" }
        applyAction(state, passBlock, messages)

        // 第2フラッシュなしで直接ライフが減り、アタック宣言ステップへ復帰
        assertEquals(initialLife - 1, p2.life)
        assertEquals(Step.ATTACK_DECLARATION, state.step)
        assertNull(state.attackingCardId)
        assertNull(state.blockingCardId)
    }






    /**
     * 総合ルール 7-4 重疲労
     * 重疲労状態のカードは逆向きにし、1回の回復で疲労状態になる。
     */
    @Test
    fun testHeavyExhaustedSpiritRefreshesToExhaustedFirstInRefreshStep() {
        val (state, p1) = TestFixtures.createTestState(step = Step.START)
        val card = TestFixtures.createSpirit("fc_heavy", cardNo = "26RSD03-002", normalCores = 1)
        card.heavyExhaust()
        p1.field.add(card)

        assertTrue(card.isHeavyExhausted)
        assertTrue(card.isExhausted)

        // 1回目のリフレッシュステップ: 重疲労 ➔ 疲労状態へ
        val messages1 = mutableListOf<String>()
        refreshStep(state, messages1)

        assertFalse(card.isHeavyExhausted, "重疲労が解除される")
        assertTrue(card.isExhausted, "1回の回復では疲労状態にとどまる")

        // 2回目のリフレッシュステップ: 疲労状態 ➔ 回復状態へ
        val messages2 = mutableListOf<String>()
        refreshStep(state, messages2)

        assertFalse(card.isHeavyExhausted, "重疲労ではない")
        assertFalse(card.isExhausted, "完全に回復状態になる")
    }



    /**
     * 甲手スクィード Lv1 (コア1個) ではバトル終了時回復が発動しないこと
     */
    @Test
    fun testSqueedLv1DoesNotRefreshAtBattleEnd() {
        val (state, p1) = TestFixtures.createTestState(step = Step.ATTACK_DECLARATION)
        state.activePlayerId = p1.playerId

        // 甲手スクィード: 1コアでLv1
        val squeed = TestFixtures.createSpirit("fc_squeed", cardNo = "26RSD03-X01", normalCores = 1)
        p1.field.add(squeed)
        assertEquals(1, squeed.level, "1コアでLv1")

        val messages = mutableListOf<String>()

        val attackAction = enumerateActions(state).first { it.type == "ATTACK" && it.targetInstanceId == squeed.instanceId }
        applyAction(state, attackAction, messages)
        assertTrue(squeed.isExhausted)

        applyAction(state, enumerateActions(state).first { it.type == "PASS_FLASH" }, messages)
        applyAction(state, enumerateActions(state).first { it.type == "PASS_FLASH" }, messages)
        applyAction(state, enumerateActions(state).first { it.type == "PASS_BLOCK" }, messages)

        // Lv1なので回復しない
        assertTrue(squeed.isExhausted, "Lv1のため回復しない")
        assertFalse(messages.any { it.contains("【甲手スクィード】Lv2効果") })
    }
}
