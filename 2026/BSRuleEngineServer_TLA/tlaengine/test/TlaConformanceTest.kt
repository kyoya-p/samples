// AI: TLA+ (TLC) による基本ルール照合テストおよび TLA+ 単独定義カード (11枚) のエンドツーエンド検証テスト。AI 生成。
package bstools.tla

import bstools.model.*
import kotlin.test.*

class TlaConformanceTest {

    private fun card(no: String): CardData = OFFICIAL_CARDS[no] ?: error("card $no not found")

    private fun spirit(id: String, no: String, normal: Int, soul: Int = 0, exhausted: Boolean = false, seq: Int = 1): FieldCard {
        val c = card(no)
        return FieldCard(
            instanceId = id, cardNo = c.cardNo, name = c.name, category = c.category, colors = c.colors,
            cores = Cores(normal, soul), isExhausted = exhausted, lvCosts = c.lvCosts, baseSymbols = c.symbols,
            systems = c.systems, lvBps = c.lvBps, seq = seq, cost = c.cost, shinkai = c.shinkai
        )
    }

    private fun newState(step: Step, activePlayerId: Int = 1): GameState {
        val p1 = PlayerState(1, "P1", life = 5, reserve = Cores(3, 1))
        val p2 = PlayerState(2, "P2", life = 5, reserve = Cores(3, 1))
        val deck = listOf("26RSD03-002", "26RSD03-005", "26RSD03-013", "26RSD05-011", "26RSD03-004").map { card(it) }
        repeat(4) { p1.deck.addAll(deck); p2.deck.addAll(deck) }
        p1.deckCount = p1.deck.size; p2.deckCount = p2.deck.size
        return GameState(turn = 2, activePlayerId = activePlayerId, step = step, player1 = p1, player2 = p2)
    }

    @Test
    fun testParserHandlesPrettyPrintedOutput() {
        val out = """
            Starting...
            <<"BSCOUNT", 2>>
            << "BSCHOICE",
               << "PLAY",
                  0,
                  1,
                  1,
                  {<<"fc_a-1", 0>>, <<"Reserve", 1>>},
                  "Reserve",
                  "place" >> >>
            <<"BSCHOICE", <<"BLOCK", "fc_b", TRUE>>>>
        """.trimIndent()
        assertEquals(2, TlaValueParser.extractTagged(out, "BSCOUNT").first().int)
        val choices = TlaValueParser.extractTagged(out, "BSCHOICE")
        assertEquals(2, choices.size)
        assertEquals("PLAY", choices[0].elems[0].str)
        assertEquals(2, choices[0].elems[4].elems.size)
        assertEquals(true, choices[1].elems[2].bool)
    }

    @Test
    fun testStateModuleExport() {
        val state = newState(Step.MAIN)
        state.player1.hand.add(card("26RSD03-013"))
        state.player1.field.add(spirit("fc_x", "26RSD03-005", normal = 1))
        val text = TlaChoiceEngine.stateModule(state)
        assertTrue(text.contains("---- MODULE BSEngineState ----"))
        assertTrue(text.contains("StepName == \"MAIN\""))
        assertTrue(text.contains("flash |-> TRUE"))
        assertTrue(text.contains("id |-> \"fc_x\""))
    }

    @Test
    fun testMainStepTlaActions() {
        val state = newState(Step.MAIN)
        val p = state.player1
        p.hand.addAll(listOf(card("26RSD03-002"), card("26RSD03-005"), card("26RSD03-013"), card("26RSD05-011")))
        p.field.add(spirit("fc_a", "26RSD03-005", normal = 2, seq = 1))
        p.field.add(spirit("fc_b", "26RSD03-002", normal = 0, soul = 1, exhausted = true, seq = 2))
        p.field.add(spirit("fc_n", "26RSD03-010", normal = 0, seq = 3))

        val mainActs = enumerateTlaActions(state)
        assertTrue(mainActs.any { it.type == "SUMMON" }, "MAIN で召喚候補が列挙される")
        assertTrue(mainActs.any { it.type == "USE_MAGIC" }, "MAIN でマジック使用が列挙される")
        assertTrue(mainActs.any { it.type == "MOVE_CORE" }, "MAIN でコア移動が列挙される")

        state.step = Step.MAIN_2
        p.reserve = Cores(1, 0)
        val main2Acts = enumerateTlaActions(state)
        assertTrue(main2Acts.any { it.type == "SUMMON" }, "MAIN_2 でも召喚候補が列挙される")
        assertTrue(main2Acts.any { it.type == "MOVE_CORE" }, "MAIN_2 でもコア移動が列挙される")
    }

    @Test
    fun testAttackFlashBlockTlaActions() {
        val state = newState(Step.ATTACK_DECLARATION)
        val p = state.player1
        p.field.add(spirit("fc_a", "26RSD03-005", normal = 1, seq = 1))
        p.field.add(spirit("fc_e", "26RSD03-002", normal = 1, exhausted = true, seq = 2))
        p.field.add(spirit("fc_n", "26RSD03-010", normal = 0, seq = 4))
        val atkActs = enumerateTlaActions(state)
        assertEquals(listOf("fc_a"), atkActs.map { it.targetInstanceId }, "回復スピリットのみアタック可能")

        state.step = Step.FLASH_TIMING
        state.attackingCardId = "fc_a"
        state.flashPriorityPlayerId = 2
        val d = state.player2
        d.hand.addAll(listOf(card("26RSD03-013"), card("26RSD05-011"),
            CardData("TEST-MAIN", "メイン専用", cost = 0, category = CardCategory.MAGIC, lvCosts = listOf(0), effect = "[メイン]テスト")))
        d.field.add(spirit("fc_d1", "26RSD03-002", normal = 1, seq = 2))
        d.field.add(spirit("fc_d2", "26RSD03-005", normal = 1, exhausted = true, seq = 3))
        val flashActs = enumerateTlaActions(state)
        assertTrue(flashActs.any { it.type == "USE_MAGIC" }, "フラッシュマジックが使用可能")
        assertTrue(flashActs.none { it.type == "USE_MAGIC" && it.category.contains("メイン専用") }, "メイン専用マジックは列挙しない")
        assertTrue(flashActs.any { it.type == "PASS_FLASH" }, "PASS_FLASH が列挙される")

        state.step = Step.BLOCK_DECLARATION
        state.flashPriorityPlayerId = null
        val blkActs = enumerateTlaActions(state)
        assertTrue(blkActs.none { it.type == "USE_MAGIC" || it.type == "FLASH_SUMMON" }, "ブロック宣言ではフラッシュ不可")
        assertEquals(listOf("fc_d1"), blkActs.filter { it.type == "BLOCK" }.map { it.targetInstanceId })
        assertTrue(blkActs.any { it.type == "PASS_BLOCK" })

        state.mustBlockInstanceId = "fc_d2"
        val forcedActs = enumerateTlaActions(state)
        assertEquals(listOf("fc_d2"), forcedActs.map { it.targetInstanceId }, "強制ブロック時は対象のみ")
        assertTrue(forcedActs.none { it.type == "PASS_BLOCK" })
    }

    /** AI: TLA+ 単独定義カード 11 枚すべての列挙と効果適用をエンドツーエンドで検証 (CardScript 非依存) */
    @Test
    fun testAllTlaOnlyCardEffects() {
        val msgs = mutableListOf<String>()

        // 1. [26RSD03-001] フラッティ: 相手アタックステップのフラッシュでリザーブのみから召喚
        run {
            val s = newState(Step.FLASH_TIMING)
            s.player1.field.add(spirit("fc_att", "26RSD03-005", normal = 1, exhausted = true, seq = 1))
            s.attackingCardId = "fc_att"
            s.flashPriorityPlayerId = 2
            s.player2.hand.addAll(listOf(card("26RSD03-001"), card("26RSD03-001")))
            s.player2.field.add(spirit("fc_d", "26RSD03-002", normal = 2, seq = 2))
            val acts = enumerateTlaActions(s).filter { it.type == "FLASH_SUMMON" }
            assertTrue(acts.isNotEmpty())
            assertTrue(acts.all { a -> (a.payFrom + a.placeFrom).all { it.sourceId == "Reserve" } })
            applyAction(s, acts.first(), msgs)
            assertTrue(s.player2.field.any { it.cardNo == "26RSD03-001" })
        }

        // 2. [26RSD03-006] 海幻コエラ＝カンサス: 召喚時 1段目(コア+1) → 2段目(回復)
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(6, 0)
            p.hand.add(card("26RSD03-006"))
            p.field.add(spirit("fc_puf", "26RSD03-002", normal = 1, exhausted = true, seq = 1))
            val sumAct = enumerateTlaActions(s).first { it.type == "SUMMON" }
            applyAction(s, sumAct, msgs)
            assertEquals("ON_SUMMON_CORE", s.pendingEffect?.effectType)

            val corePick = enumerateTlaActions(s).first { it.effectTargetId == "fc_puf" }
            applyAction(s, corePick, msgs)
            assertEquals(2, p.field.first { it.instanceId == "fc_puf" }.cores.normal)
            assertEquals("ON_SUMMON_REFRESH", s.pendingEffect?.effectType)

            val refPick = enumerateTlaActions(s).first { it.effectTargetId == "fc_puf" }
            applyAction(s, refPick, msgs)
            assertFalse(p.field.first { it.instanceId == "fc_puf" }.isExhausted)
            assertNull(s.pendingEffect)
        }

        // 3. [26RSD03-007] ガリザロト: アタック時に相手の疲労スピリットを強制ブロック指定
        run {
            val s = newState(Step.ATTACK_DECLARATION)
            s.player1.field.add(spirit("fc_g", "26RSD03-007", normal = 1, seq = 1))
            s.player2.field.add(spirit("fc_oe", "26RSD03-002", normal = 1, exhausted = true, seq = 2))
            val acts = enumerateTlaActions(s)
            assertEquals(2, acts.size) // 指定あり + 指定なし
            applyAction(s, acts.first { it.effectTargetId == "fc_oe" }, msgs)
            assertEquals("fc_oe", s.mustBlockInstanceId)
        }

        // 4. [26RSD03-008] 重顎ドロゴリアス: Lv2 アタック時にコスト3以下の相手スピリット1体を疲労
        run {
            val s = newState(Step.ATTACK_DECLARATION)
            s.player1.field.add(spirit("fc_dr", "26RSD03-008", normal = 2, seq = 1)) // Lv2
            s.player2.field.add(spirit("fc_low", "26RSD03-002", normal = 1, seq = 2))  // cost 2 (対象)
            s.player2.field.add(spirit("fc_hi", "26RSD03-005", normal = 1, seq = 3))   // cost 4 (対象外)
            val acts = enumerateTlaActions(s)
            assertEquals(2, acts.size) // fc_low 指定 + 指定なし
            applyAction(s, acts.first { it.effectTargetId == "fc_low" }, msgs)
            assertTrue(s.player2.field.first { it.instanceId == "fc_low" }.isExhausted)
            assertFalse(s.player2.field.first { it.instanceId == "fc_hi" }.isExhausted)
        }

        // 5. [26RSD03-009] 透笠オリンディアス: 召喚時 3枚オープン→コスト3以下甲魚を場へ + Lv2 ブロック時相手疲労
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(7, 0)
            p.deck.clear()
            p.deck.addAll(listOf(card("26RSD03-002"), card("26RSD03-005"), card("26RSD03-013"), card("26RSD03-004")))
            p.deckCount = p.deck.size
            p.hand.add(card("26RSD03-009"))
            val sumAct = enumerateTlaActions(s).first { it.type == "SUMMON" && it.costToPay == 6 && it.placeFrom.sumOf { c -> c.normal + c.soul } == 1 }
            // コアを1個残すためリザーブに余裕を持たせる
            p.reserve = Cores(8, 0)
            applyAction(s, sumAct, msgs)
            assertEquals("ON_SUMMON_OPEN", s.pendingEffect?.effectType)
            assertEquals(3, s.openedCards.size)

            val openActs = enumerateTlaActions(s)
            // 002 (cost 2 甲魚スピリット) のみ配置対象 + 戻す の2択 (005はcost4, 013はマジック)
            assertEquals(2, openActs.size)
            applyAction(s, openActs.first { it.effectTargetId == "0" }, msgs)
            assertTrue(p.field.any { it.cardNo == "26RSD03-002" })
            assertTrue(s.openedCards.isEmpty())
            assertNull(s.pendingEffect)

            // Lv2 ブロック時効果: 相手のスピリット1体を疲労
            s.step = Step.BLOCK_DECLARATION
            s.activePlayerId = 2
            s.player2.field.add(spirit("fc_p2a", "26RSD03-005", normal = 1, exhausted = true, seq = 10))
            s.player2.field.add(spirit("fc_p2b", "26RSD03-002", normal = 1, exhausted = false, seq = 11))
            s.attackingCardId = "fc_p2a"
            val olynd = p.field.first { it.cardNo == "26RSD03-009" }
            olynd.cores = Cores(2, 0) // Lv2
            val blkAct = enumerateTlaActions(s).first { it.type == "BLOCK" && it.targetInstanceId == olynd.instanceId }
            applyAction(s, blkAct, msgs)
            assertEquals("ON_BLOCK_EXHAUST", s.pendingEffect?.effectType)
            val blkExhaust = enumerateTlaActions(s).first { it.effectTargetId == "fc_p2b" }
            applyAction(s, blkExhaust, msgs)
            assertTrue(s.player2.field.first { it.instanceId == "fc_p2b" }.isExhausted)
            assertNull(s.pendingEffect)
        }

        // 6. [26RSD03-010] 最奥：緑淵深: Lv2【起動：メイン】手札のコスト4以下甲魚をデッキ下→1ドロー (ターン1回)
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(1, 0)
            p.field.add(spirit("fc_deep", "26RSD03-010", normal = 0, soul = 1, seq = 1)) // 真界放 Lv2
            p.hand.addAll(listOf(card("26RSD03-002"), card("26RSD03-X01")))
            val act = enumerateTlaActions(s).first { it.type == "ACTIVATE_FIELD" }
            val handBefore = p.hand.size
            applyAction(s, act, msgs)
            assertEquals(handBefore, p.hand.size) // 1枚戻して1枚ドロー
            assertTrue(enumerateTlaActions(s).none { it.type == "ACTIVATE_FIELD" }, "ターン1回制限")
        }

        // 7. [26RSD03-011] 水泡群域: Lv2 メインステップ開始時にコア+1
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(2, 0)
            p.field.add(spirit("fc_bub", "26RSD03-011", normal = 2, seq = 1))
            p.field.add(spirit("fc_e1", "26RSD03-002", normal = 1, exhausted = true, seq = 2))
            p.field.add(spirit("fc_e2", "26RSD03-005", normal = 1, exhausted = true, seq = 3))
            val acts = enumerateTlaActions(s)
            assertTrue(acts.all { it.type == "STEP_START_EFFECT" })
            applyAction(s, acts.first(), msgs)
            assertEquals(3, p.reserve.normal)
        }

        // 8. [26RSD03-013] ボルテクスシェイブ: フラッシュ使用 → 対象選択 → 疲労
        run {
            val s = newState(Step.FLASH_TIMING)
            s.player1.field.add(spirit("fc_att", "26RSD03-005", normal = 1, exhausted = true, seq = 1))
            s.player1.field.add(spirit("fc_o2", "26RSD03-002", normal = 1, seq = 2))
            s.attackingCardId = "fc_att"
            s.flashPriorityPlayerId = 2
            s.player2.hand.add(card("26RSD03-013"))
            applyAction(s, enumerateTlaActions(s).first { it.type == "USE_MAGIC" }, msgs)
            assertEquals("MAGIC_EXHAUST", s.pendingEffect?.effectType)
            applyAction(s, enumerateTlaActions(s).first { it.effectTargetId == "fc_o2" }, msgs)
            assertTrue(s.player1.field.first { it.instanceId == "fc_o2" }.isExhausted)
            assertEquals(1, s.choosingPlayerId)
        }

        // 9. [26RSD03-014] テンタクルアタック: 《ソウルマジック：緑》→ 重疲労
        run {
            val s = newState(Step.FLASH_TIMING)
            s.player1.field.add(spirit("fc_att", "26RSD03-005", normal = 1, exhausted = true, seq = 1))
            s.player1.field.add(spirit("fc_o2", "26RSD03-002", normal = 1, seq = 2))
            s.attackingCardId = "fc_att"
            s.flashPriorityPlayerId = 2
            val d = s.player2
            d.reserve = Cores(0, 1)
            d.hand.add(card("26RSD03-014"))
            d.field.add(spirit("fc_g", "26RSD03-002", normal = 1, seq = 3))
            val soulMagic = enumerateTlaActions(s).first { it.type == "USE_MAGIC" }
            assertEquals(1, soulMagic.costToPay)
            applyAction(s, soulMagic, msgs)
            applyAction(s, enumerateTlaActions(s).first { it.effectTargetId == "fc_o2" }, msgs)
            assertTrue(s.player1.field.first { it.instanceId == "fc_o2" }.isHeavyExhausted)
        }

        // 10. [26RSD03-X01] 甲手スクィード: 召喚時重疲労 + バトル終了時回復
        run {
            val s = newState(Step.MAIN)
            s.player1.reserve = Cores(6, 0)
            s.player1.hand.add(card("26RSD03-X01"))
            s.player2.field.add(spirit("fc_oe", "26RSD03-002", normal = 1, exhausted = true, seq = 2))
            applyAction(s, enumerateTlaActions(s).first { it.type == "SUMMON" }, msgs)
            assertEquals("ON_SUMMON", s.pendingEffect?.effectType)
            applyAction(s, enumerateTlaActions(s).first { it.effectTargetId == "fc_oe" }, msgs)
            assertTrue(s.player2.field.first { it.instanceId == "fc_oe" }.isHeavyExhausted)

            val sq = s.player1.field.first { it.cardNo == "26RSD03-X01" }
            sq.cores = Cores(3, 0); sq.isExhausted = true
            s.pendingEffect = PendingEffect(sq.instanceId, "BATTLE_END_REFRESH", "回復選択")
            applyAction(s, enumerateTlaActions(s).first { it.effectTargetId == sq.instanceId }, msgs)
            assertFalse(sq.isExhausted)
        }

        // 11. [26RSD03-X02] 深巣ダンテクレオ: Lv2 起動フラッシュで他の甲魚スピリットを回復
        run {
            val s = newState(Step.FLASH_TIMING)
            val p = s.player1
            p.field.add(spirit("fc_dante", "26RSD03-X02", normal = 0, soul = 1, seq = 1))
            p.field.add(spirit("fc_puf", "26RSD03-002", normal = 1, exhausted = true, seq = 2))
            s.attackingCardId = "fc_puf"
            s.flashPriorityPlayerId = 1
            val fl = enumerateTlaActions(s).first { it.type == "FLASH_EFFECT" }
            applyAction(s, fl, msgs)
            assertFalse(p.field.first { it.instanceId == "fc_puf" }.isExhausted)
            assertTrue(enumerateTlaActions(s).none { it.type == "FLASH_EFFECT" }, "ターン1回制限")
        }

        // 12. [26RSD03-002] パッファー: 召喚時ボイドからトラッシュへコア+1
        run {
            val s = newState(Step.MAIN)
            s.player1.reserve = Cores(4, 0)
            s.player1.hand.add(card("26RSD03-002"))
            val sumAct = enumerateTlaActions(s).first { it.type == "SUMMON" && it.costToPay == 3 && it.placeFrom.sumOf { c -> c.normal } == 1 }
            applyAction(s, sumAct, msgs)
            // コスト3 + 召喚時効果ボイドから+1 = トラッシュ4
            assertEquals(4, s.player1.trash.normal)
        }

        // 13. [26RSD03-003] ラスヘッド: 召喚時コスト4以下疲労 + Lv2 アタック中 BP+2000 (最奥：緑淵深オーラ+1000と重複加算) + バトル終了後復帰
        run {
            val s = newState(Step.MAIN)
            s.player1.reserve = Cores(4, 0)
            s.player1.hand.add(card("26RSD03-003"))
            s.player2.field.add(spirit("fc_c4", "26RSD03-005", normal = 1, seq = 2)) // cost 4 (対象)
            applyAction(s, enumerateTlaActions(s).first { it.type == "SUMMON" }, msgs)
            assertEquals("ON_SUMMON_EXHAUST_C4", s.pendingEffect?.effectType)
            applyAction(s, enumerateTlaActions(s).first { it.effectTargetId == "fc_c4" }, msgs)
            assertTrue(s.player2.field.first { it.instanceId == "fc_c4" }.isExhausted)

            val ras = s.player1.field.first { it.cardNo == "26RSD03-003" }
            ras.cores = Cores(0, 1) // 真界放 Lv2 (base BP 5000)
            s.player1.field.add(spirit("fc_deep", "26RSD03-010", normal = 0, seq = 5)) // オーラ +1000
            s.step = Step.ATTACK_DECLARATION
            applyAction(s, enumerateTlaActions(s).first { it.type == "ATTACK" && it.targetInstanceId == ras.instanceId }, msgs)
            assertEquals(8000, ras.effectiveBp(s), "5000 + ラスヘッドLv2(2000) + 最奥緑淵深(1000) = 8000")
            endBattle(s, msgs)
            assertEquals(5000, ras.effectiveBp(s), "バトル終了後は BP 修正が元に戻る")
        }

        // 14. [26RSD03-X01] 甲手スクィード: Lv2 アタック → バトル終了時に TLA+ トリガで回復選択が発生
        run {
            val s = newState(Step.ATTACK_DECLARATION)
            val sq = spirit("fc_sq", "26RSD03-X01", normal = 3, seq = 1) // Lv2
            s.player1.field.add(sq)
            applyAction(s, enumerateTlaActions(s).first { it.type == "ATTACK" }, msgs)
            assertEquals("PENDING:BATTLE_END_REFRESH", s.battleEndEffect)
            endBattle(s, msgs)
            assertEquals("BATTLE_END_REFRESH", s.pendingEffect?.effectType)
            applyAction(s, enumerateTlaActions(s).first { it.effectTargetId == sq.instanceId }, msgs)
            assertFalse(sq.isExhausted)
        }
    }

    /** 基本ルールとカード効果を TLA+ 列挙でランダム進行する (擬似乱数は固定シード) */
    @Test
    fun testRandomPlayoutTla() {
        val state = newState(Step.MAIN)
        state.player1.hand.addAll(listOf(card("26RSD03-002"), card("26RSD03-005"), card("26RSD03-013")))
        state.player2.hand.addAll(listOf(card("26RSD03-002"), card("26RSD03-013"), card("26RSD05-011")))
        state.player2.field.add(spirit("fc_p2a", "26RSD03-005", normal = 2, seq = 1))
        state.nextCardSeq = 10
        var seed = 12345L
        fun rnd(n: Int): Int { seed = (seed * 6364136223846793005L + 1442695040888963407L); return ((seed ushr 33) % n).toInt() }

        val msgs = mutableListOf<String>()
        var checked = 0
        var guard = 0
        val visitedSteps = mutableSetOf<Step>()
        while (checked < 20 && state.winner == null && guard++ < 120) {
            val acts = enumerateTlaActions(state)
            if (state.pendingEffect == null &&
                state.step in setOf(Step.MAIN, Step.MAIN_2, Step.ATTACK_DECLARATION, Step.FLASH_TIMING, Step.BLOCK_DECLARATION)) {
                visitedSteps.add(state.step)
                checked++
            }
            val candidates = acts.filterNot { it.repeatsPosition }
            val preferred = candidates.filter { it.type == "SUMMON" || it.type == "ATTACK" }
            when {
                preferred.isNotEmpty() && rnd(3) != 0 -> applyActionAndRecord(state, preferred[rnd(preferred.size)], msgs)
                candidates.isEmpty() || (canSelectStepEnd(state) && rnd(3) == 0) -> advanceStep(state, msgs)
                else -> applyActionAndRecord(state, candidates[rnd(candidates.size)], msgs)
            }
        }
        assertTrue(checked >= 12, "検証した局面数が少ない: $checked")
        assertTrue(visitedSteps.containsAll(setOf(Step.MAIN, Step.ATTACK_DECLARATION, Step.FLASH_TIMING, Step.BLOCK_DECLARATION)),
            "バトルの各局面を通過していない: $visitedSteps")
    }
}
