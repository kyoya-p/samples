// AI: TLA+ (TLC) による基本ルール照合テストおよび TLA+ 単独定義カード (11枚) のエンドツーエンド検証テスト。AI 生成。
package bstools.tla

import bstools.model.*
import kotlinx.cinterop.*
import platform.posix.*
import kotlin.test.*

class TlaConformanceTest {

    private fun card(no: String): CardData = OFFICIAL_CARDS[no] ?: error("card $no not found")

    private fun spirit(id: String, no: String, normal: Int, soul: Int = 0, exhausted: Boolean = false, seq: Int = 1): FieldCard {
        val c = card(no)
        return FieldCard(
            instanceId = id, cardNo = c.cardNo, name = c.name, category = c.category, colors = c.colors,
            cores = Cores(normal, soul), isExhausted = exhausted, lvCosts = c.lvCosts, baseSymbols = c.symbols,
            systems = c.systems, lvBps = c.lvBps, seq = seq, cost = c.cost, shinkai = c.shinkai,
            isContract = c.isContract, treatAsColors = c.treatAsColors,
            treatAsColorsMinLv = c.treatAsColorsMinLv,
            protectDestroyToHandSystem = c.protectDestroyToHandSystem,
            protectDestroyToHandMinLv = c.protectDestroyToHandMinLv,
            fieldCostCountThreshold = c.fieldCostCountThreshold,
            fieldCostOverride = c.fieldCostOverride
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

    /** AI: 券面情報スキーマ正例 (Warning 0件・OFFICIAL_CARDSとの日本語名等一致) および負例 (欠落/attackIcon混入/ASCII名でTLC失敗) を検証 */
    @OptIn(ExperimentalForeignApi::class)
    @Test
    fun testCardInfoSchemaAndNegativeValidation() {
        val jar = TlaChoiceEngine.resolveJar() ?: fail("tla2tools.jar が見つかりません")
        val specDir = TlaChoiceEngine.resolveSpecDir() ?: fail("tlaengine/spec が見つかりません")

        fun readFile(path: String): String {
            val f = fopen(path, "rb") ?: error("読めません: $path")
            try {
                val sb = StringBuilder()
                memScoped {
                    val buf = allocArray<ByteVar>(65536)
                    while (true) {
                        val n = fread(buf, 1u, 65536u, f).toInt()
                        if (n <= 0) break
                        sb.append(buf.readBytes(n).decodeToString())
                    }
                }
                return sb.toString()
            } finally {
                fclose(f)
            }
        }

        fun writeFile(path: String, text: String) {
            val f = fopen(path, "wb") ?: error("書けません: $path")
            try {
                val bytes = text.encodeToByteArray()
                if (bytes.isNotEmpty()) bytes.usePinned { fwrite(it.addressOf(0), 1u, bytes.size.convert(), f) }
            } finally {
                fclose(f)
            }
        }

        fun copySpecTo(dir: String) {
            mkdir(dir)
            val d = opendir(specDir) ?: error("ディレクトリを開けません: $specDir")
            try {
                while (true) {
                    val ent = readdir(d) ?: break
                    val name = ent.pointed.d_name.toKString()
                    if ((name.endsWith(".tla") || name.endsWith(".cfg")) && name != "BSEngineState.tla" && name != "BSCardRules.tla") {
                        writeFile("$dir\\$name", readFile("$specDir\\$name"))
                    }
                }
            } finally {
                closedir(d)
            }
            writeFile("$dir\\BSCardRules.tla", TlaChoiceEngine.generateCardRulesModule(dir))
            writeFile("$dir\\BSEngineState.tla", TlaChoiceEngine.stateModule(newState(Step.MAIN)))
        }

        fun runSpecTlc(dir: String, specFile: String = "BSEngineChoices.tla"): String {
            val cmd = "cd /d \"$dir\" && \"${TlaChoiceEngine.javaCommand}\" -Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8 -Dstderr.encoding=UTF-8 " +
                "-XX:+UseSerialGC -XX:TieredStopAtLevel=1 -Xss16m -cp \"$jar\" tlc2.TLC " +
                "-nowarning -workers 1 -cleanup -metadir m_test $specFile 2>&1"
            return TlaChoiceEngine.runCommand(cmd)
        }

        // 1. 正例: BSEngineChoices の TLC 実行で Warning が 0 件かつエラーなしであること
        val posOut = TlaChoiceEngine.runTlc(newState(Step.MAIN))
        assertFalse(posOut.contains("Warning:"), "SANY 警告が出ています:\n$posOut")
        assertTrue(posOut.contains("Model checking completed. No error has been found."), "正例チェックに失敗:\n$posOut")

        val baseTemp = (getenv("TEMP")?.toKString() ?: getenv("TMP")?.toKString() ?: ".").replace('/', '\\')
        val pid = getpid()

        // 2. 正例: AllCardInfos の値を TLC で評価し、OFFICIAL_CARDS (日本語カード名含む) と完全一致すること
        run {
            val dir = "$baseTemp\\bs_schema_match_$pid"
            copySpecTo(dir)
            writeFile("$dir\\CardInfoDump.tla", """
                ---- MODULE CardInfoDump ----
                EXTENDS BSCardRules
                ASSUME \A c \in AllCardInfos : PrintT(<<"BSCARDINFO", <<c.cardNo, c.name, c.category, c.cost, c.reductionSymbols, c.symbols, c.systems, c.lvCosts, c.lvBps>>>>)
                VARIABLE dummy
                Init == dummy = 0
                Next == UNCHANGED dummy
                ====
            """.trimIndent())
            writeFile("$dir\\CardInfoDump.cfg", "INIT Init\nNEXT Next\nINVARIANT CardSchemaValid\n")
            val dumpOut = runSpecTlc(dir, "CardInfoDump.tla")
            assertTrue(dumpOut.contains("Model checking completed. No error has been found."), "CardInfoDump 失敗:\n$dumpOut")
            val entries = TlaValueParser.extractTagged(dumpOut, "BSCARDINFO")
            val expectedCount = CardLoader.tlaCardMap(refresh = true).size
            assertTrue(expectedCount >= 16, "TLA+ 単独定義カードが16枚以上読み込まれること ($expectedCount)")
            assertEquals(expectedCount, entries.size, "${expectedCount}枚の CardInfo がすべて出力されること")
            for (row in entries) {
                val e = row.elems
                val no = e[0].str
                val kt = OFFICIAL_CARDS[no] ?: fail("OFFICIAL_CARDS に $no がありません")
                assertEquals(kt.name, e[1].str, "$no のカード名が不一致")
                assertEquals(kt.category.name, e[2].str, "$no のカテゴリが不一致")
                assertEquals(kt.cost, e[3].int, "$no のコストが不一致")
                assertEquals(kt.reductionSymbols.map { it.name }, e[4].elems.map { it.str }, "$no の軽減シンボルが不一致")
                assertEquals(kt.symbols.map { it.name }, e[5].elems.map { it.str }, "$no のシンボルが不一致")
                assertEquals(kt.systems.toSet(), e[6].elems.map { it.str }.toSet(), "$no の系統が不一致")
                val expectedLvCosts = if (kt.category == CardCategory.MAGIC) emptyList() else kt.lvCosts
                assertEquals(expectedLvCosts, e[7].elems.map { it.int }, "$no の Lv維持コアが不一致")
                assertEquals(kt.lvBps, e[8].elems.map { it.int }, "$no の Lv別BPが不一致")
            }
        }

        // 3. 負例 (a): BSCard_26RSD03_003.tla から CardInfo を削除すると TLC が必ずエラーになること
        run {
            val dir = "$baseTemp\\bs_schema_neg_missing_$pid"
            copySpecTo(dir)
            val orig = readFile("$dir\\BSCard_26RSD03_003.tla")
            val withoutCardInfo = orig
                .replace(Regex("(?s)\\* 券面情報.*?ASSUME Invariant\\s*"), "")
                .replace("RasheadNo == CardInfo.cardNo", "RasheadNo == \"26RSD03-003\"")
            writeFile("$dir\\BSCard_26RSD03_003.tla", withoutCardInfo)
            val negOut = runSpecTlc(dir)
            assertFalse(negOut.contains("Model checking completed. No error has been found."), "CardInfo 欠落を検出できませんでした:\n$negOut")
        }

        // 4. 負例 (b): attackIcon を CardInfo に混入させると TLC が必ずエラーになること
        run {
            val dir = "$baseTemp\\bs_schema_neg_extra_$pid"
            copySpecTo(dir)
            val orig = readFile("$dir\\BSCard_26RSD03_003.tla")
            val withExtra = orig.replace("keywords         |-> {\"真界放\"}", "keywords         |-> {\"真界放\"},\n  attackIcon       |-> FALSE")
            assertNotEquals(orig, withExtra)
            writeFile("$dir\\BSCard_26RSD03_003.tla", withExtra)
            val negOut = runSpecTlc(dir)
            assertFalse(negOut.contains("Model checking completed. No error has been found."), "attackIcon 混入を検出できませんでした:\n$negOut")
        }

        // 5. 負例 (c): カード名を非日本語 ASCII ("Rashead") にすると TLC が必ずエラーになること
        run {
            val dir = "$baseTemp\\bs_schema_neg_ascii_$pid"
            copySpecTo(dir)
            val orig = readFile("$dir\\BSCard_26RSD03_003.tla")
            val withAscii = orig.replace("name             |-> \"ラスヘッド\"", "name             |-> \"Rashead\"")
            assertNotEquals(orig, withAscii)
            writeFile("$dir\\BSCard_26RSD03_003.tla", withAscii)
            val negOut = runSpecTlc(dir)
            assertFalse(negOut.contains("Model checking completed. No error has been found."), "ASCII カード名を検出できませんでした:\n$negOut")
        }
    }

    /** AI: [BS77-CP05] 旋律の契約神サラスヴァティーの全効果 (初期手札・コア制限・真・神託・転神・契約域・魂状態・復活) */
    @Test
    fun testBS77_CP05_SarasvatiFullRules() {
        val msgs = mutableListOf<String>()
        val yuseiC3 = CardData(
            cardNo = "TEST-YUSEI-3", name = "テスト遊精スピリット", cost = 3,
            colors = listOf(CardColor.GREEN), reductionSymbols = listOf(CardColor.GREEN),
            category = CardCategory.SPIRIT, lvCosts = listOf(1), symbols = listOf(CardColor.GREEN),
            systems = listOf("遊精", "甲魚"), lvBps = listOf(3000)
        )
        val sarasvati = card("BS77-CP05")

        // 1. 契約カード初期手札ルール: 40枚デッキに1枚でも初手4枚に必ず含まれる
        run {
            val deckText = "cards:\n  BS77-CP05: 1 # 旋律の契約神サラスヴァティー\n  26RSD03-002: 39 # パッファー"
            val init = createInitialGameState(deckText, deckText, seed = 123L)
            assertTrue(init.player1.hand.any { it.cardNo == "BS77-CP05" }, "P1 の初期手札に契約カードが含まれること")
            assertTrue(init.player2.hand.any { it.cardNo == "BS77-CP05" }, "P2 の初期手札に契約カードが含まれること")
            assertEquals(INITIAL_HAND_SIZE, init.player2.hand.size)
        }

        // 2. 創界神のコア制限・配置時《真・神託》・他カード召喚時《真・神託》・同名ターン1回制限
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(6, 0)
            p.hand.addAll(listOf(sarasvati, sarasvati, yuseiC3, card("26RSD03-002")))
            p.deck.clear()
            // 先頭3枚: BS77-CP05 (対象), 遊精C3 (対象), パッファー(甲魚C3: 非対象)
            p.deck.addAll(listOf(sarasvati, yuseiC3, card("26RSD03-002"), card("26RSD03-004")))
            p.deckCount = p.deck.size

            // サラスヴァティー1枚目を配置 (配置コアは必ず 0)
            val deployActs = enumerateTlaActions(s).filter { it.type == "SUMMON" && it.category.contains("旋律の契約神サラスヴァティー") }
            assertTrue(deployActs.isNotEmpty())
            assertTrue(deployActs.all { it.placeFrom.isEmpty() }, "創界神ネクサス配置時はコアを置けない")
            applyAction(s, deployActs.first(), msgs)

            assertEquals("SHINTAKU_DEPLOY", s.pendingEffect?.effectType)
            val millOpt = enumerateTlaActions(s).first { it.tlaEffect?.contains("MILL_CHARGE:") == true }
            applyAction(s, millOpt, msgs)
            val sar1 = p.field.first { it.cardNo == "BS77-CP05" }
            assertEquals(2, sar1.cores.normal, "3枚トラッシュ中の対象2枚分でコア+2")
            assertEquals(0, p.field.count { it.instanceId != sar1.instanceId })

            // 創界神上のコアは移動不可・支払いにも使えない
            val allMain = enumerateTlaActions(s)
            assertTrue(allMain.none { it.type == "MOVE_CORE" && it.moves.any { m -> m.fromId == sar1.instanceId || m.toId == sar1.instanceId } },
                "創界神への通常コア移動・からのコア移動は列挙されない")
            assertTrue(allMain.none { (it.payFrom + it.placeFrom).any { c -> c.sourceId == sar1.instanceId } },
                "創界神のコアはコスト支払いに使えない")

            // 遊精C3 を召喚 → サラスヴァティーに +1コア
            val sumYusei = allMain.first { it.type == "SUMMON" && it.category.contains("テスト遊精スピリット") }
            applyAction(s, sumYusei, msgs)
            assertEquals("SHINTAKU_CHARGE", s.pendingEffect?.effectType)
            applyAction(s, enumerateTlaActions(s).first { it.tlaEffect?.contains("VOID_CORE:TARGET:1") == true }, msgs)
            assertEquals(3, sar1.cores.normal)

            // 甲魚C3 (26RSD03-002) を召喚 → 《真・神託》は誘発しない (2枚目サラスヴァティー分を含めてコアを補充)
            p.reserve = Cores(5, 0)
            val sumPuffer = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("パッファー") }
            applyAction(s, sumPuffer, msgs)
            assertNull(s.pendingEffect, "対象外スピリットでは真・神託が誘発しない")

            // 同一ターンに2枚目のサラスヴァティーを配置 → 配置時3枚トラッシュはターン1回のため発生せず、1枚目へのコア+1のみ発生
            val sumSar2 = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("旋律の契約神サラスヴァティー") }
            applyAction(s, sumSar2, msgs)
            assertEquals("SHINTAKU_CHARGE", s.pendingEffect?.effectType)
            assertEquals(sar1.instanceId, s.pendingEffect?.cardInstanceId)
            applyAction(s, enumerateTlaActions(s).first { it.tlaEffect?.contains("VOID_CORE:TARGET:1") == true }, msgs)
            assertEquals(4, sar1.cores.normal)
            assertNull(s.pendingEffect)
        }

        // 3. 【転神：3】と創界神耐性・バトル破壊耐性・ターン終了時解除
        run {
            val s = newState(Step.ATTACK_DECLARATION)
            val sar = spirit("fc_sar", "BS77-CP05", normal = 3, seq = 1)
            val atk = spirit("fc_atk", "26RSD03-005", normal = 1, seq = 2)
            s.player1.field.addAll(listOf(sar, atk))
            s.player2.field.add(spirit("fc_opp_big", "26RSD03-005", normal = 3, seq = 3)) // Lv2 BP5000+ (モラモーラは Lv1=3000, Lv2=5000)
            s.player2.hand.add(card("26RSD03-013")) // 疲労マジック

            // 転神前はアタック不可
            assertEquals(listOf("fc_atk"), enumerateTlaActions(s).map { it.targetInstanceId })

            // アタック宣言 → P2 パス → P1 フラッシュで【転神：3】発動
            applyAction(s, enumerateTlaActions(s).first { it.type == "ATTACK" && it.targetInstanceId == "fc_atk" }, msgs)
            applyAction(s, enumerateTlaActions(s).first { it.type == "PASS_FLASH" }, msgs) // P2 パス → P1 優先権
            val tenshinAct = enumerateTlaActions(s).first { it.type == "FLASH_EFFECT" && it.targetInstanceId == "fc_sar" }
            applyAction(s, tenshinAct, msgs)
            assertEquals(0, sar.cores.normal)
            assertEquals(3000, sar.tenshinBp)
            assertTrue(sar.isSpirit)

            // P2 がフラッシュマジック (26RSD03-013) を使っても、創界神であるサラスヴァティーは対象に取れない
            applyAction(s, enumerateTlaActions(s).first { it.type == "USE_MAGIC" }, msgs)
            val exhaustTargets = enumerateTlaActions(s).mapNotNull { it.effectTargetId }
            assertFalse("fc_sar" in exhaustTargets, "転神中の創界神は通常のスピリット対象マジックの対象にならない")
            applyAction(s, enumerateTlaActions(s).first { it.effectTargetId == "fc_atk" }, msgs)

            // バトルを終了させてアタック宣言ステップへ戻り、転神中のサラスヴァティーでアタック
            applyAction(s, enumerateTlaActions(s).first { it.type == "PASS_FLASH" }, msgs)
            applyAction(s, enumerateTlaActions(s).first { it.type == "PASS_FLASH" }, msgs)
            applyAction(s, enumerateTlaActions(s).first { it.type == "PASS_BLOCK" }, msgs)
            assertEquals(Step.ATTACK_DECLARATION, s.step)

            val sarAtk = enumerateTlaActions(s).first { it.type == "ATTACK" && it.targetInstanceId == "fc_sar" }
            applyAction(s, sarAtk, msgs)
            applyAction(s, enumerateTlaActions(s).first { it.type == "PASS_FLASH" }, msgs)
            applyAction(s, enumerateTlaActions(s).first { it.type == "PASS_FLASH" }, msgs)
            // BP5000 のモラモーラでブロック → BP負けだが「創界神ネクサス以外では破壊されない」ため残る
            val blk = enumerateTlaActions(s).first { it.type == "BLOCK" && it.targetInstanceId == "fc_opp_big" }
            applyAction(s, blk, msgs)
            applyAction(s, enumerateTlaActions(s).first { it.type == "PASS_FLASH" }, msgs)
            applyAction(s, enumerateTlaActions(s).first { it.type == "PASS_FLASH" }, msgs)
            assertTrue(s.player1.field.any { it.instanceId == "fc_sar" }, "創界神ネクサス以外とのBP比べでは破壊されない")

            // エンドステップを進めると転神状態が解除される
            s.step = Step.END
            advanceStep(s, msgs)
            assertEquals(0, sar.tenshinBp)
            assertFalse(sar.isSpirit)
        }

        // 4. 【契約域】回復時バーン & 〔重複不可〕
        run {
            val s = newState(Step.FLASH_TIMING)
            val p1 = s.player1
            val sar1 = spirit("fc_sar1", "BS77-CP05", normal = 3, seq = 1)
            val sar2 = spirit("fc_sar2", "BS77-CP05", normal = 3, seq = 2)
            val dante = spirit("fc_dante", "26RSD03-X02", normal = 0, soul = 1, seq = 3)
            val yuseiField = FieldCard(
                instanceId = "fc_yu", cardNo = yuseiC3.cardNo, name = yuseiC3.name, category = yuseiC3.category,
                colors = yuseiC3.colors, cores = Cores(1, 0), isExhausted = true, lvCosts = yuseiC3.lvCosts,
                baseSymbols = yuseiC3.symbols, systems = yuseiC3.systems, lvBps = yuseiC3.lvBps, seq = 4, cost = yuseiC3.cost
            )
            p1.field.addAll(listOf(sar1, sar2, dante, yuseiField))
            s.attackingCardId = "fc_yu"
            s.flashPriorityPlayerId = 1

            val flashRecover = enumerateTlaActions(s).first { it.type == "FLASH_EFFECT" && it.effectTargetId == "fc_yu" }
            applyAction(s, flashRecover, msgs)
            assertFalse(yuseiField.isExhausted)
            assertEquals("KEIYAKUIKI_BURN", s.pendingEffect?.effectType)
            assertTrue(s.pendingQueue.isEmpty(), "〔重複不可〕のためサラスヴァティー2枚でも誘発は1回のみ")

            val burnOpt = enumerateTlaActions(s).first { it.effectTargetId == "fc_sar1" }
            applyAction(s, burnOpt, msgs)
            assertEquals(0, sar1.cores.normal)
            assertEquals(3, sar2.cores.normal)
            assertEquals(4, s.player2.life)
            assertNull(s.pendingEffect)
        }

        // 5. 契約ネクサス破壊時の魂状態移行 & 【復活】
        run {
            val s = newState(Step.BATTLE_RESOLUTION)
            val p1Sar = spirit("fc_sar_p1", "BS77-CP05", normal = 2, seq = 1).apply { tenshinBp = 3000; isExhausted = true }
            val p2Sar = spirit("fc_sar_p2", "BS77-CP05", normal = 4, seq = 2).apply { tenshinBp = 4000; isExhausted = true }
            s.player1.field.add(p1Sar)
            s.player2.field.add(p2Sar)
            s.attackingCardId = p1Sar.instanceId
            s.blockingCardId = p2Sar.instanceId

            resolveBattle(s, msgs)
            assertEquals("CONTRACT_LEAVE_FIELD", s.pendingEffect?.effectType)
            val soulChoice = enumerateTlaActions(s).first { it.tlaEffect == "ENTER_SOUL_STATE" }
            applyAction(s, soulChoice, msgs)

            assertTrue(p1Sar.isSoulState)
            assertEquals(0, p1Sar.cores.total)
            assertEquals(0, p1Sar.tenshinBp)
            assertTrue(p1Sar.symbols.isEmpty(), "魂状態のカードはシンボルを持たない")
            assertNull(s.pendingEffect)

            // メインステップで【復活】して配置＆《真・神託》発揮
            s.step = Step.MAIN
            s.player1.reserve = Cores(3, 0)
            val revive = enumerateTlaActions(s).first { it.type == "REVIVE_DEPLOY" && it.targetInstanceId == p1Sar.instanceId }
            applyAction(s, revive, msgs)
            assertFalse(p1Sar.isSoulState)
            assertEquals("SHINTAKU_DEPLOY", s.pendingEffect?.effectType)
            applyAction(s, enumerateTlaActions(s).first { it.tlaEffect?.contains("MILL_CHARGE:") == true }, msgs)
            assertTrue(enumerateTlaActions(s).none { it.type == "REVIVE_DEPLOY" }, "復活はターン1回のみ")
        }

        // 6. 同時誘発 (複数サラスヴァティー配置時): 全対象が同時に選択肢になり、任意の順で解決できる
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(4, 0)
            val sar1 = spirit("fc_sar1", "BS77-CP05", normal = 1, seq = 1)
            val sar2 = spirit("fc_sar2", "BS77-CP05", normal = 2, seq = 2)
            p.field.addAll(listOf(sar1, sar2))
            p.hand.add(sarasvati)
            p.deck.clear()
            p.deck.addAll(listOf(sarasvati, yuseiC3, card("26RSD03-002"), card("26RSD03-004")))
            p.deckCount = p.deck.size
            s.nextCardSeq = 3

            val deploy = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("旋律の契約神サラスヴァティー") }
            applyAction(s, deploy, msgs)
            val sar3 = p.field.first { it.instanceId != "fc_sar1" && it.instanceId != "fc_sar2" }

            // Branch A: #2(+1) -> #1(+1) -> #3(3枚トラッシュ)
            val sA = s.snapshot()
            val actsA0 = enumerateTlaActions(sA)
            assertTrue(actsA0.any { it.targetInstanceId == "fc_sar1" && it.effectTargetId == "fc_sar1" }, "#1 の+1コアが選べること")
            assertTrue(actsA0.any { it.targetInstanceId == "fc_sar2" && it.effectTargetId == "fc_sar2" }, "#2 の+1コアが選べること")
            assertTrue(actsA0.any { it.targetInstanceId == sar3.instanceId && it.tlaEffect?.contains("MILL_CHARGE:") == true }, "#3 の3枚トラッシュも同時に選べること")

            applyAction(sA, actsA0.first { it.targetInstanceId == "fc_sar2" && it.effectTargetId == "fc_sar2" }, msgs)
            assertEquals(3, sA.player1.field.first { it.instanceId == "fc_sar2" }.cores.normal)
            val actsA1 = enumerateTlaActions(sA)
            assertTrue(actsA1.any { it.targetInstanceId == "fc_sar1" && it.effectTargetId == "fc_sar1" })
            assertTrue(actsA1.any { it.targetInstanceId == sar3.instanceId && it.tlaEffect?.contains("MILL_CHARGE:") == true })
            assertTrue(actsA1.none { it.targetInstanceId == "fc_sar2" }, "解決済み #2 は候補から消えること")

            applyAction(sA, actsA1.first { it.targetInstanceId == "fc_sar1" && it.effectTargetId == "fc_sar1" }, msgs)
            assertEquals(2, sA.player1.field.first { it.instanceId == "fc_sar1" }.cores.normal)
            val actsA2 = enumerateTlaActions(sA)
            assertTrue(actsA2.all { it.targetInstanceId == sar3.instanceId })
            applyAction(sA, actsA2.first { it.tlaEffect?.contains("MILL_CHARGE:") == true }, msgs)
            assertEquals(2, sA.player1.field.first { it.instanceId == sar3.instanceId }.cores.normal)
            assertTrue(sA.allPendingEffects().isEmpty())

            // Branch B: #3(3枚トラッシュ) -> #1(+1) -> #2(指定しない)
            val sB = s.snapshot()
            applyAction(sB, enumerateTlaActions(sB).first { it.targetInstanceId == sar3.instanceId && it.tlaEffect?.contains("MILL_CHARGE:") == true }, msgs)
            assertEquals(2, sB.player1.field.first { it.instanceId == sar3.instanceId }.cores.normal)
            val actsB1 = enumerateTlaActions(sB)
            assertTrue(actsB1.any { it.targetInstanceId == "fc_sar1" && it.effectTargetId == "fc_sar1" })
            assertTrue(actsB1.any { it.targetInstanceId == "fc_sar2" && it.effectTargetId == "fc_sar2" })
            applyAction(sB, actsB1.first { it.targetInstanceId == "fc_sar1" && it.effectTargetId == "fc_sar1" }, msgs)
            assertEquals(2, sB.player1.field.first { it.instanceId == "fc_sar1" }.cores.normal)
            applyAction(sB, enumerateTlaActions(sB).first { it.targetInstanceId == "fc_sar2" && it.effectTargetId == null }, msgs)
            assertEquals(2, sB.player1.field.first { it.instanceId == "fc_sar2" }.cores.normal)
            assertTrue(sB.allPendingEffects().isEmpty())
        }
    }

    /** AI: [BS51-031] 音獣エイトーンラビット / [BS51-038] 五線獣バッファロースコア / [BS52-020] ヘ音獣リスクレフ の全効果検証 */
    @Test
    fun testBS51_031_BS51_038_BS52_020_OnsokuAndOpenToHand() {
        val msgs = mutableListOf<String>()
        val c31 = card("BS51-031")
        val c38 = card("BS51-038")
        val c20 = card("BS52-020")

        // 1. CardInfo 読込確認
        assertEquals(listOf(CardColor.GREEN, CardColor.GOD), c38.reductionSymbols)
        assertEquals(listOf(CardColor.RED), c20.treatAsColors)
        assertTrue(c31.openToHandOnGreenSpirit && c38.openToHandOnGreenSpirit && c20.openToHandOnGreenSpirit)

        // 2. [緑][神] 軽減マッチング (BS51-038)
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            assertEquals(4, summonCost(c38, p))
            p.field.add(spirit("fc_s1", "BS77-CP05", normal = 0, seq = 1))
            assertEquals(3, summonCost(c38, p), "契約創界神1体では1軽減のみ")
            p.field.add(spirit("fc_s2", "BS77-CP05", normal = 0, seq = 2))
            assertEquals(2, summonCost(c38, p), "契約創界神2体で緑+神=2軽減")
            p.field.clear()
            p.field.addAll(listOf(spirit("fc_f1", "26RSD03-001", normal = 1, seq = 1), spirit("fc_s1", "BS77-CP05", normal = 0, seq = 2)))
            assertEquals(2, summonCost(c38, p), "緑スピリット+契約創界神で2軽減")
            p.field.clear()
            p.field.addAll(listOf(spirit("fc_f1", "26RSD03-001", normal = 1, seq = 1), spirit("fc_f2", "26RSD03-001", normal = 1, seq = 2)))
            assertEquals(3, summonCost(c38, p), "緑スピリット2体でも神軽減は満たせない")
        }

        // 3. BS52-020 の赤扱い (色・シンボル)
        run {
            val p = newState(Step.MAIN).player1
            val r20 = spirit("fc_r20", "BS52-020", normal = 1, seq = 1)
            p.field.add(r20)
            assertTrue(CardColor.RED in r20.effectiveColors)
            val redOnly = CardData("TEST-RED", "テスト赤", cost = 3, colors = listOf(CardColor.RED), reductionSymbols = listOf(CardColor.RED))
            val greenRed = CardData("TEST-GR", "テスト緑赤", cost = 3, colors = listOf(CardColor.GREEN, CardColor.RED), reductionSymbols = listOf(CardColor.GREEN, CardColor.RED))
            assertEquals(1, reductionFor(redOnly, p), "赤軽減1を満たすこと")
            assertEquals(1, reductionFor(greenRed, p), "1シンボルで緑と赤を二重軽減しないこと")
        }

        // 4. 【音速】創界神支払 (→ボイド) + BS51-031 召喚時疲労 (強制) + BS77-CP05 《真・神託》同時誘発
        run {
            val s = newState(Step.FLASH_TIMING, activePlayerId = 2)
            s.flashPriorityPlayerId = 1
            val p = s.player1
            p.reserve = Cores(1, 0)
            p.trash = Cores(0, 0)
            val gw = spirit("fc_gw1", "BS77-CP05", normal = 2, seq = 1)
            p.field.add(gw)
            p.hand.add(c31)
            val oppSp = spirit("fc_opp1", "26RSD03-001", normal = 1, seq = 2)
            s.player2.field.add(oppSp)
            s.attackingCardId = oppSp.instanceId

            val acts = enumerateTlaActions(s).filter { it.category.contains("音速") && it.payVoidFrom.isNotEmpty() }
            assertTrue(acts.isNotEmpty(), "BS77-CP05 からボイドに支払う【音速】選択肢があること")
            val voidOnly = acts.first { it.payVoidFrom.sumOf { a -> a.normal } == 2 && it.payFrom.isEmpty() }
            applyAction(s, voidOnly, msgs)

            assertEquals(0, gw.cores.normal, "創界神コア2個がボイドに支払われること")
            assertEquals(0, p.trash.total, "ボイド支払なのでトラッシュにコアが増えないこと")
            assertEquals(0, p.reserve.total, "配置コア1個がリザーブから置かれたこと")

            val exhaustActs = enumerateTlaActions(s).filter { it.pendingEffectType == "ON_SUMMON_EXHAUST" }
            assertTrue(exhaustActs.any { it.effectTargetId == "fc_opp1" }, "相手スピリット疲労が選べること")
            assertTrue(exhaustActs.none { it.effectTargetId == null }, "BS51-031 の疲労は強制効果であること")
            val chargeActs = enumerateTlaActions(s).filter { it.pendingEffectType == "SHINTAKU_CHARGE" }
            assertTrue(chargeActs.isNotEmpty(), "BS51-031 (コスト3遊精) で《真・神託》も同時誘発すること")

            applyAction(s, exhaustActs.first { it.effectTargetId == "fc_opp1" }, msgs)
            assertTrue(oppSp.isExhausted, "相手スピリットが疲労すること")
            applyAction(s, enumerateTlaActions(s).first { it.pendingEffectType == "SHINTAKU_CHARGE" && it.effectTargetId == "fc_gw1" }, msgs)
            assertEquals(1, gw.cores.normal)
        }

        // 5. BS51-038 【音速】+ 召喚時: 疲労スピリットをデッキ下へ戻す (契約カードは魂状態かデッキ下選択)
        run {
            val s = newState(Step.FLASH_TIMING, activePlayerId = 2)
            s.flashPriorityPlayerId = 1
            val p = s.player1
            p.reserve = Cores(1, 0)
            p.field.add(spirit("fc_gw1", "BS77-CP05", normal = 3, seq = 1))
            p.hand.add(c38)
            val oppExh = spirit("fc_opp_e", "26RSD03-001", normal = 2, exhausted = true, seq = 2)
            s.player2.field.add(oppExh)
            val oppDeckBefore = s.player2.deck.size
            val oppResBefore = s.player2.reserve.total

            val act = enumerateTlaActions(s).first { it.category.contains("音速") && it.payVoidFrom.sumOf { a -> a.normal } == 3 }
            applyAction(s, act, msgs)
            val bounceAct = enumerateTlaActions(s).first { it.pendingEffectType == "ON_SUMMON_BOUNCE_BOTTOM" && it.effectTargetId == "fc_opp_e" }
            applyAction(s, bounceAct, msgs)
            assertTrue(s.player2.field.none { it.instanceId == "fc_opp_e" })
            assertEquals(oppDeckBefore + 1, s.player2.deck.size)
            assertEquals("26RSD03-001", s.player2.deck.last().cardNo, "デッキの一番下に戻ること")
            assertEquals(oppResBefore + 2, s.player2.reserve.total, "コアが持ち主のリザーブへ戻ること")
        }

        // 6. BS52-020 はコスト1のため BS77-CP05 の《真・神託》は誘発しない
        run {
            val s = newState(Step.FLASH_TIMING, activePlayerId = 1)
            s.flashPriorityPlayerId = 1
            val p = s.player1
            p.reserve = Cores(2, 0)
            p.field.add(spirit("fc_gw1", "BS77-CP05", normal = 1, seq = 1))
            p.hand.add(c20)
            val act = enumerateTlaActions(s).first { it.category.contains("音速") && it.payVoidFrom.sumOf { a -> a.normal } == 1 }
            applyAction(s, act, msgs)
            assertTrue(s.allPendingEffects().isEmpty(), "BS52-020 (コスト1) は真・神託対象外")
        }

        // 7. 緑のスピリット効果でオープンされたとき手札5枚以下なら全枚手札に加えられる (Q8067/Q8075/Q8195)
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(7, 0)
            p.hand.addAll(listOf(card("26RSD03-009"), card("26RSD03-002"), card("26RSD03-002"), card("26RSD03-002"), card("26RSD03-002")))
            p.deck.clear()
            p.deck.addAll(listOf(c31, c38, c20, card("26RSD03-004")))
            p.deckCount = p.deck.size

            val summonOlynd = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("透笠オリンディアス") }
            applyAction(s, summonOlynd, msgs)
            assertEquals(4, p.hand.size, "オープン時点の手札は4枚")
            assertEquals(3, s.allPendingEffects().count { it.effectType == "OPENED_TO_HAND" }, "3枚すべてが手札追加候補になること")

            repeat(3) {
                val take = enumerateTlaActions(s).first { it.pendingEffectType == "OPENED_TO_HAND" && it.effectTargetId != null }
                applyAction(s, take, msgs)
            }
            assertEquals(7, p.hand.size, "手札4枚時点のオープンなら3枚とも加えられ手札7枚になること")
            assertTrue(p.hand.any { it.cardNo == "BS51-031" })
            assertTrue(p.hand.any { it.cardNo == "BS51-038" })
            assertTrue(p.hand.any { it.cardNo == "BS52-020" })
            val ret = enumerateTlaActions(s).first { it.pendingEffectType == "ON_SUMMON_OPEN" }
            applyAction(s, ret, msgs)
            assertTrue(s.allPendingEffects().isEmpty())
        }

        // 8. オープン時点の手札が6枚なら手札に加える効果は誘発しない
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(7, 0)
            p.hand.addAll(listOf(card("26RSD03-009")) + List(6) { card("26RSD03-002") })
            p.deck.clear()
            p.deck.addAll(listOf(c31, c38, c20))
            p.deckCount = p.deck.size

            val summonOlynd = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("透笠オリンディアス") }
            applyAction(s, summonOlynd, msgs)
            assertEquals(6, p.hand.size)
            assertEquals(0, s.allPendingEffects().count { it.effectType == "OPENED_TO_HAND" }, "手札6枚以上ではオープン時手札追加が誘発しないこと")
        }
    }

    /** AI: 新規 BSCard_*.tla を1ファイル追加するだけでカード情報読込・BSCardRules 自動生成・効果適用まで動作すること */
    @OptIn(ExperimentalForeignApi::class)
    @Test
    fun testSingleTlaFileZeroTouchCardAddition() {
        val specDir = TlaChoiceEngine.resolveSpecDir() ?: fail("tlaengine/spec が見つかりません")
        val baseTemp = platformTempBase().trimEnd('/', '\\')
        val tmpSpecDir = "$baseTemp/bs_single_tla_${getpid()}"
        platformMkdir(tmpSpecDir)

        fun rw(src: String, dst: String) {
            val f = fopen(src, "rb") ?: error("読めません: $src")
            val bytes = try {
                fseek(f, 0, SEEK_END); val sz = ftell(f).toInt(); fseek(f, 0, SEEK_SET)
                if (sz <= 0) ByteArray(0) else memScoped { val b = allocArray<ByteVar>(sz); fread(b, 1u, sz.convert(), f); b.readBytes(sz) }
            } finally { fclose(f) }
            val out = fopen(dst, "wb") ?: error("書けません: $dst")
            try { if (bytes.isNotEmpty()) bytes.usePinned { fwrite(it.addressOf(0), 1u, bytes.size.convert(), out) } } finally { fclose(out) }
        }

        val d = opendir(specDir) ?: error("開けません: $specDir")
        try {
            while (true) {
                val ent = readdir(d) ?: break
                val name = ent.pointed.d_name.toKString()
                if ((name.endsWith(".tla") || name.endsWith(".cfg")) && name != "BSEngineState.tla" && name != "BSCardRules.tla") {
                    rw("$specDir/$name", "$tmpSpecDir/$name")
                }
            }
        } finally { closedir(d) }

        val newCardTla = """
            ---- MODULE BSCard_TEST_SINGLE_01 ----
            EXTENDS BSCardCommon, BSCardSchema

            CardInfo == [
              cardNo           |-> "TEST-SINGLE-01",
              name             |-> "単一ファイル追加テスト獣",
              category         |-> "SPIRIT",
              colors           |-> {"GREEN"},
              cost             |-> 2,
              reductionSymbols |-> <<"GREEN">>,
              symbols          |-> <<"GREEN">>,
              systems          |-> {"単一検証系統"},
              lvCosts          |-> <<1, 2>>,
              lvBps            |-> <<3000, 5000>>,
              timings          |-> {},
              keywords         |-> {}
            ]
            Invariant == CardInfoInvariant(CardInfo)
            ASSUME Invariant

            Triggers == { <<"SUMMON", CardInfo.cardNo, "VOID_CORE:Reserve:2">> }
            ====
        """.trimIndent()
        val f = fopen("$tmpSpecDir\\BSCard_TEST_SINGLE_01.tla", "wb") ?: error("書けません")
        try {
            val bytes = newCardTla.encodeToByteArray()
            bytes.usePinned { fwrite(it.addressOf(0), 1u, bytes.size.convert(), f) }
        } finally { fclose(f) }

        val origEngineSpec = TlaChoiceEngine.specDir
        try {
            CardLoader.specDirOverride = tmpSpecDir
            TlaChoiceEngine.specDir = tmpSpecDir

            val loaded = OFFICIAL_CARDS["TEST-SINGLE-01"] ?: fail("BSCard_TEST_SINGLE_01.tla から自動読込されません")
            assertEquals("単一ファイル追加テスト獣", loaded.name)
            assertEquals(listOf("単一検証系統"), loaded.systems)

            val s = newState(Step.MAIN)
            s.player1.reserve = Cores(4, 0)
            s.player1.hand.add(loaded)
            val sumAct = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("単一ファイル追加テスト獣") }
            val msgs = mutableListOf<String>()
            applyAction(s, sumAct, msgs)
            // cost 2 + place 1 = 3消費、残1 + トリガ(+2) = 3個
            val placed = s.player1.field.first { it.cardNo == "TEST-SINGLE-01" }.cores.normal
            assertEquals(4 - 2 - placed + 2, s.player1.reserve.normal, "新規1ファイル追加だけで召喚時効果まで実行されること")
        } finally {
            CardLoader.specDirOverride = null
            TlaChoiceEngine.specDir = origEngineSpec
        }
    }

    /** AI: 緑「遊精」デッキオープン系スピリット 7 枚の包括検証 (TLA+ 単独定義) */
    @Test
    fun testSevenYuseiDeckOpeners() {
        val msgs = mutableListOf<String>()
        val c77_021 = card("BS77-021")
        val c51_033 = card("BS51-033")
        val c51_032 = card("BS51-032")
        val c51_042 = card("BS51-042")
        val c76_025 = card("BS76-025")
        val c76_029 = card("BS76-029")
        val c63_033 = card("BS63-033")
        val sarasvati = card("BS77-CP05")
        val rabbit = card("BS51-031")
        val filler = card("26RSD03-002")

        // 1. BS77-021: 《顕現：「契約神サラスヴァティー」》(自メイン/自フラッシュ可、相手ターン不可) + 3枚オープン + Lv2遊精オープン回収
        run {
            val s = newState(Step.MAIN, activePlayerId = 1)
            val p = s.player1
            p.reserve = Cores(2, 1)
            p.field.add(spirit("fc_sar", "BS77-CP05", normal = 2, seq = 1))
            p.hand.add(c77_021)
            p.deck.clear()
            p.deck.addAll(listOf(c51_032, filler, filler, filler))
            p.deckCount = p.deck.size

            val kengenAct = enumerateTlaActions(s).first { it.category.contains("顕現") && it.payFrom.any { a -> a.sourceId == "fc_sar" } }
            assertEquals(2, kengenAct.costToPay)
            applyAction(s, kengenAct, msgs)
            assertEquals(1, p.field.first { it.instanceId == "fc_sar" }.cores.normal)
            assertEquals(1, p.trash.soul)
            // 召喚時効果 & サラスヴァティー真・神託の同時誘発
            val openOpt = enumerateTlaActions(s).first { it.pendingEffectType == "KAMOSHIKA_OPEN_OPT" && it.tlaEffect?.contains("OPEN_TOP:3") == true }
            applyAction(s, openOpt, msgs)
            val takeYusei = enumerateTlaActions(s).first { it.pendingEffectType == "KAMOSHIKA_OPEN_PICK" && it.tlaEffect?.contains("TAKE_OPENED") == true }
            applyAction(s, takeYusei, msgs)
            assertTrue(p.hand.any { it.cardNo == "BS51-032" })
            assertEquals(3, p.deck.size)

            // 相手ターンフラッシュでは顕現不可
            val oppFlash = newState(Step.FLASH_TIMING, activePlayerId = 2)
            oppFlash.flashPriorityPlayerId = 1
            oppFlash.player1.reserve = Cores(2, 1)
            oppFlash.player1.field.add(spirit("fc_sar", "BS77-CP05", normal = 2, seq = 1))
            oppFlash.player1.hand.add(c77_021)
            assertTrue(enumerateTlaActions(oppFlash).none { it.category.contains("顕現") })

            // Lv2 カモシカがいるとき、遊精効果でオープンされた緑の眷属スピリットを手札に加えられる
            val s2 = newState(Step.MAIN, activePlayerId = 1)
            val p2 = s2.player1
            p2.reserve = Cores(3, 0)
            p2.field.add(spirit("fc_kam2", "BS77-021", normal = 3, seq = 1))
            p2.hand.add(c51_032)
            p2.deck.clear()
            p2.deck.addAll(listOf(c77_021, filler, filler, filler))
            p2.deckCount = p2.deck.size
            // BS51-032 のメイン効果 (3枚オープン) → 遊精効果オープンなので Lv2 カモシカの OPENED_TO_HAND が優先割込
            val pig = spirit("fc_pig", "BS51-032", normal = 1, seq = 2)
            p2.field.add(pig)
            val openAct = enumerateTlaActions(s2).first { it.type == "ACTIVATE_FIELD" && it.targetInstanceId == "fc_pig" }
            applyAction(s2, openAct, msgs)
            val pickLv2 = enumerateTlaActions(s2).first { it.pendingEffectType == "OPENED_TO_HAND" && it.tlaEffect?.contains("TAKE_OPENED") == true }
            applyAction(s2, pickLv2, msgs)
            assertTrue(p2.hand.any { it.cardNo == "BS77-021" })
        }

        // 2. BS51-033: 召喚/アタック時 4枚オープン → 「創界神サラスヴァティー」+ 天渡緑 + ターン1回
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(4, 0)
            p.hand.add(c51_033)
            val oldSara = CardData("BS51-070", "創界神サラスヴァティー", 2, listOf(CardColor.GREEN), category = CardCategory.NEXUS, lvCosts = listOf(0), symbols = listOf(CardColor.GREEN), systems = listOf("創界神", "インディーダ"))
            p.deck.clear()
            p.deck.addAll(listOf(oldSara, c51_032, filler, filler, filler))
            p.deckCount = p.deck.size

            val sumAct = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("チンチラスト") }
            applyAction(s, sumAct, msgs)
            val openOpt = enumerateTlaActions(s).first { it.tlaEffect?.contains("OPEN_TOP:4") == true }
            applyAction(s, openOpt, msgs)
            val pickA = enumerateTlaActions(s).first { it.pendingEffectType == "CHINCHILLA_OPEN_PICK_A" && it.tlaEffect?.contains("TAKE_OPENED") == true }
            applyAction(s, pickA, msgs)
            val pickB = enumerateTlaActions(s).first { it.pendingEffectType == "CHINCHILLA_OPEN_PICK_B" && it.tlaEffect?.contains("TAKE_OPENED") == true }
            applyAction(s, pickB, msgs)
            assertTrue(p.hand.any { it.name == "創界神サラスヴァティー" })
            assertTrue(p.hand.any { it.cardNo == "BS51-032" })
            assertEquals(3, p.deck.size)
        }

        // 3. BS51-032: 召喚時コア+1 & メインステップ自身疲労→3枚オープン→インディーダ緑創界神回収
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(4, 0)
            p.hand.add(c51_032)
            p.deck.clear()
            p.deck.addAll(listOf(sarasvati, filler, filler, filler))
            p.deckCount = p.deck.size

            val sumAct = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("ピッグレスト") }
            applyAction(s, sumAct, msgs)
            val pig = p.field.first { it.cardNo == "BS51-032" }
            assertEquals(2, pig.cores.normal, "召喚時ボイドから+1コア (配置1+1=2)")

            val actMain = enumerateTlaActions(s).first { it.type == "ACTIVATE_FIELD" && it.targetInstanceId == pig.instanceId }
            applyAction(s, actMain, msgs)
            assertTrue(pig.isExhausted)
            val pick = enumerateTlaActions(s).first { it.pendingEffectType == "PIGREST_OPEN_PICK" && it.tlaEffect?.contains("TAKE_OPENED") == true }
            applyAction(s, pick, msgs)
            assertTrue(p.hand.any { it.cardNo == "BS77-CP05" })
            assertEquals(3, p.deck.size)
            assertTrue(enumerateTlaActions(s).none { it.type == "ACTIVATE_FIELD" && it.targetInstanceId == pig.instanceId })
        }

        // 4. BS51-042: ゲーム中1回 疲労→コア+2→8枚オープン→緑創界神すべて+ガーヤトリー回収→残り除外 & Lv2相手効果破壊時手札戻し
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            val gclef = spirit("fc_gclef", "BS51-042", normal = 3, seq = 1)
            p.field.add(gclef)
            val fox = card("BS51-X03")
            p.deck.clear()
            p.deck.addAll(listOf(sarasvati, sarasvati, fox, filler, filler, filler, filler, filler, filler))
            p.deckCount = p.deck.size

            val actMain = enumerateTlaActions(s).first { it.type == "ACTIVATE_FIELD" && it.targetInstanceId == "fc_gclef" }
            applyAction(s, actMain, msgs)
            assertTrue(gclef.isExhausted)
            assertEquals(5, gclef.cores.normal, "コア+2 (3+2=5)")
            val pick = enumerateTlaActions(s).first { it.pendingEffectType == "GCLEF_OPEN_PICK" }
            applyAction(s, pick, msgs)
            assertEquals(2, p.hand.count { it.cardNo == "BS77-CP05" })
            assertEquals(1, p.hand.count { it.name == "神聖天獣ガーヤトリー・フォックス" })
            assertEquals(5, p.exiledCards.size)
            assertEquals(1, p.deck.size)

            // 次ターンになってもゲーム中1回のため再使用不可
            s.step = Step.END
            advanceStep(s, msgs) // P2
            s.step = Step.END
            advanceStep(s, msgs) // P1 次ターン
            assertTrue(enumerateTlaActions(s).none { it.type == "ACTIVATE_FIELD" && it.targetInstanceId == "fc_gclef" })

            // Lv2 ジークレフキャットがいるとき、相手の効果で破壊された遊精スピリットは手札に戻る
            val yu = spirit("fc_yu", "BS51-031", normal = 1, seq = 2)
            p.field.add(yu)
            destroySpirits(s, listOf(p to yu), msgs, byOpponentEffect = true)
            assertTrue(p.hand.any { it.cardNo == "BS51-031" })
            assertTrue(p.trashCards.none { it.cardNo == "BS51-031" })
        }

        // 5. BS76-025: 召喚時3枚オープン→旗種緑回収でカウント+1＆残り破棄、カウント5以上でコスト4
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(4, 0)
            p.hand.add(c76_025)
            p.deck.clear()
            p.deck.addAll(listOf(c76_029, filler, filler, filler))
            p.deckCount = p.deck.size

            val sumAct = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("ワオーザル") }
            applyAction(s, sumAct, msgs)
            val openOpt = enumerateTlaActions(s).first { it.tlaEffect?.contains("OPEN_TOP:3") == true }
            applyAction(s, openOpt, msgs)
            val pick = enumerateTlaActions(s).first { it.pendingEffectType == "WAOZARU_OPEN_PICK" && it.tlaEffect?.contains("COUNT_ADD:1") == true }
            applyAction(s, pick, msgs)
            assertEquals(1, p.count)
            assertTrue(p.hand.any { it.cardNo == "BS76-029" })
            assertEquals(2, p.trashCards.size)
            val wao = p.field.first { it.cardNo == "BS76-025" }
            assertEquals(3, wao.effectiveCost(p.count))
            p.count = 5
            assertEquals(4, wao.effectiveCost(p.count))
        }

        // 6. BS76-029: 相手ブレイヴ不在＋自陣緑フラッグネクサス(通常/魂状態/煌臨元)ありでコスト3召喚可 & 軽減計算 & ターン1回同名 & 5枚オープン回収
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(6, 0)
            val flagData = CardData("TEST-FLAG", "緑フラッグ", 3, listOf(CardColor.GREEN), category = CardCategory.NEXUS, lvCosts = listOf(0), symbols = listOf(CardColor.GREEN), systems = listOf("フラッグ"))
            val flagSoul = FieldCard("fc_flag", flagData.cardNo, flagData.name, flagData.category, flagData.colors, Cores(0, 0), isSoulState = true, lvCosts = flagData.lvCosts, baseSymbols = flagData.symbols, systems = flagData.systems, seq = 1, cost = flagData.cost)
            p.field.add(flagSoul)
            p.hand.addAll(listOf(c76_029, c76_029))
            val imajin = CardData("BS76-062", "狸魔神", 4, listOf(CardColor.GREEN), category = CardCategory.BRAVE, lvCosts = listOf(1), symbols = emptyList(), systems = listOf("異魔神", "旗種", "遊精"))
            p.deck.clear()
            p.deck.addAll(listOf(imajin, filler, filler, filler, filler, filler))
            p.deckCount = p.deck.size

            // 6a. 魂状態(シンボル0): コスト変更召喚=支払3, 通常召喚=支払5
            val actsSoul = enumerateTlaActions(s)
            val c3Act = actsSoul.first { it.category.contains("コスト変更召喚") && it.costToPay == 3 }
            assertTrue(actsSoul.any { it.type == "SUMMON" && !it.category.contains("コスト変更") && it.category.contains("動じないヤクルス") && it.costToPay == 5 })
            applyAction(s, c3Act, msgs)
            val openOpt = enumerateTlaActions(s).first { it.tlaEffect?.contains("OPEN_TOP:5") == true }
            applyAction(s, openOpt, msgs)
            val pick = enumerateTlaActions(s).first { it.pendingEffectType == "YAKURUS_OPEN_PICK" && it.tlaEffect?.contains("TAKE_OPENED") == true }
            applyAction(s, pick, msgs)
            assertTrue(p.hand.any { it.cardNo == "BS76-062" })
            assertEquals(5, p.deck.size)

            // 6b. 同一ターン2体目はターン1回同名によりコスト変更召喚不可
            p.reserve = Cores(6, 0)
            assertTrue(enumerateTlaActions(s).none { it.category.contains("コスト変更召喚") }, "ターン1回同名で2体目のコスト3召喚は不可")

            // 6c. 通常配置の緑フラッグネクサス1つ(緑シンボル1): コスト3→軽減1で支払2, 通常5→軽減1で支払4
            val s2 = newState(Step.MAIN)
            s2.player1.reserve = Cores(6, 0)
            s2.player1.field.add(FieldCard("fc_flag2", flagData.cardNo, flagData.name, flagData.category, flagData.colors, Cores(0, 0), isSoulState = false, lvCosts = flagData.lvCosts, baseSymbols = flagData.symbols, systems = flagData.systems, seq = 1, cost = flagData.cost))
            s2.player1.hand.add(c76_029)
            val actsActive = enumerateTlaActions(s2)
            assertTrue(actsActive.any { it.category.contains("コスト変更召喚") && it.costToPay == 2 }, "緑シンボル1でコスト3→支払2")
            assertTrue(actsActive.any { it.type == "SUMMON" && !it.category.contains("コスト変更") && it.category.contains("動じないヤクルス") && it.costToPay == 4 }, "緑シンボル1で通常5→支払4")

            // 6d. 煌臨元(underCards)に緑フラッグネクサスを持つスピリットがある場合もコスト変更召喚可 (緑シンボル1→支払2)
            val s3 = newState(Step.MAIN)
            s3.player1.reserve = Cores(6, 0)
            s3.player1.field.add(spirit("fc_host", "26RSD03-002", normal = 1, seq = 1).apply { underCards.add(flagData) })
            s3.player1.hand.add(c76_029)
            assertTrue(enumerateTlaActions(s3).any { it.category.contains("コスト変更召喚") && it.costToPay == 2 }, "煌臨元の緑フラッグでもコスト3→支払2")

            // 6e. 相手フィールドのブレイヴ(または合体ブレイヴ)がある場合はコスト変更召喚不可
            val s4 = s3.snapshot()
            s4.player2.field.add(spirit("fc_opp_host", "26RSD03-002", normal = 1, seq = 2).apply { underCards.add(imajin) })
            assertTrue(enumerateTlaActions(s4).none { it.category.contains("コスト変更召喚") }, "相手に合体ブレイヴがあるとコスト3召喚不可")
        }

        // 7. BS63-033: 召喚時 手札3枚以下で4枚オープン→「ランポ」回収 & カウント5以上Lv2アタック時重疲労
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(4, 0)
            p.hand.add(c63_033)
            val rampo = CardData("BS60-CX03", "相棒狼ランポ", 3, listOf(CardColor.GREEN), category = CardCategory.SPIRIT, lvCosts = listOf(1, 3), lvBps = listOf(2000, 4000), symbols = listOf(CardColor.GREEN), systems = listOf("碧雷"))
            p.deck.clear()
            p.deck.addAll(listOf(rampo, filler, filler, filler, filler))
            p.deckCount = p.deck.size

            val sumAct = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("ウィンディア") }
            applyAction(s, sumAct, msgs)
            val openOpt = enumerateTlaActions(s).first { it.pendingEffectType == "WINDIA_SUMMON" && it.tlaEffect?.contains("OPEN_TOP:4") == true }
            applyAction(s, openOpt, msgs)
            val pick = enumerateTlaActions(s).first { it.pendingEffectType == "WINDIA_OPEN_PICK" && it.tlaEffect?.contains("TAKE_OPENED") == true }
            applyAction(s, pick, msgs)
            assertTrue(p.hand.any { it.name.contains("ランポ") })
            assertEquals(4, p.deck.size)

            // カウント5以上・Lv2 アタック時に相手スピリット重疲労
            val s2 = newState(Step.ATTACK_DECLARATION)
            s2.player1.count = 5
            s2.player1.field.add(spirit("fc_win", "BS63-033", normal = 3, seq = 1))
            val oppSp = spirit("fc_opp", "26RSD03-002", normal = 1, seq = 2)
            s2.player2.field.add(oppSp)
            applyAction(s2, enumerateTlaActions(s2).first { it.type == "ATTACK" && it.targetInstanceId == "fc_win" }, msgs)
            applyAction(s2, enumerateTlaActions(s2).first { it.pendingEffectType == "WINDIA_ATK_HEAVY" && it.effectTargetId == "fc_opp" }, msgs)
            assertTrue(oppSp.isHeavyExhausted)
        }
    }

    /** AI: [BS51-X03] 神聖天獣ガーヤトリー・フォックス & [BS77-CP02] 天獣神帝ガーヤトリー・フォックス・オーム の検証 */
    @Test
    fun testBS51_X03_And_BS77_CP02_GayatriFox() {
        val msgs = mutableListOf<String>()
        val fox = card("BS51-X03")
        val om = card("BS77-CP02")
        val sarasvati = card("BS77-CP05")

        // 1. CardInfo 読込確認
        assertEquals(6, fox.cost)
        assertEquals(listOf(CardColor.GREEN, CardColor.GREEN, CardColor.GOD), fox.reductionSymbols)
        assertEquals(listOf("化神", "遊精"), fox.systems)
        assertEquals(8, om.cost)
        assertEquals(listOf(CardColor.GREEN, CardColor.GREEN, CardColor.GREEN, CardColor.GOD), om.reductionSymbols)
        assertEquals(listOf("眷属", "締皇", "遊精"), om.systems)

        // 2. BS51-X03: 召喚時インディーダ創界神へコア+2ずつ → 【界放：1】で相手バースト不可 & ターン終了で解除
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(6, 0)
            val gw1 = spirit("fc_gw1", "BS77-CP05", normal = 0, seq = 1)
            val gw2 = spirit("fc_gw2", "BS77-CP05", normal = 1, seq = 2)
            p.field.addAll(listOf(gw1, gw2))
            p.hand.add(fox)

            val sumFox = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("神聖天獣ガーヤトリー・フォックス") }
            applyAction(s, sumFox, msgs)
            assertEquals(2, gw1.cores.normal, "召喚時インディーダ創界神#1にコア+2")
            assertEquals(3, gw2.cores.normal, "召喚時インディーダ創界神#2にコア+2")
            val kaiho = enumerateTlaActions(s).first { it.pendingEffectType == "GAYATRI_KAIHO1" && it.effectTargetId == "fc_gw1" }
            applyAction(s, kaiho, msgs)
            assertEquals(1, gw1.cores.normal)
            assertTrue(s.oppNoBurstThisTurn)

            // ターン終了でバースト封じ解除
            s.step = Step.END
            advanceStep(s, msgs)
            assertFalse(s.oppNoBurstThisTurn)
        }

        // 3. BS51-X03: インディーダ創界神が4つあるときは3つ選択する GAYATRI_CHARGE3
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(6, 0)
            repeat(4) { i -> p.field.add(spirit("fc_g${i + 1}", "BS77-CP05", normal = 0, seq = i + 1)) }
            p.hand.add(fox)
            applyAction(s, enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("神聖天獣ガーヤトリー・フォックス") }, msgs)
            val charge3 = enumerateTlaActions(s).filter { it.pendingEffectType == "GAYATRI_CHARGE3" }
            assertEquals(4, charge3.size, "4つから3つ選ぶ組合せ C(4,3)=4 通り")
            applyAction(s, charge3.first(), msgs)
            assertEquals(3, p.field.count { it.cardNo == "BS77-CP05" && it.cores.normal == 2 })
            assertEquals(1, p.field.count { it.cardNo == "BS77-CP05" && it.cores.normal == 0 })
        }

        // 4. BS51-X03: Lv2 アタック時 → 遊精スピリット1体とインディーダ創界神1つへボイドから+1ずつ
        run {
            val s = newState(Step.ATTACK_DECLARATION)
            val p = s.player1
            val foxF = spirit("fc_fox", "BS51-X03", normal = 3, seq = 1)
            val gw = spirit("fc_gw", "BS77-CP05", normal = 0, seq = 2)
            p.field.addAll(listOf(foxF, gw))
            applyAction(s, enumerateTlaActions(s).first { it.type == "ATTACK" && it.targetInstanceId == "fc_fox" }, msgs)
            applyAction(s, enumerateTlaActions(s).first { it.pendingEffectType == "GAYATRI_ATK_SPIRIT" && it.effectTargetId == "fc_fox" }, msgs)
            applyAction(s, enumerateTlaActions(s).first { it.pendingEffectType == "GAYATRI_ATK_GW" && it.effectTargetId == "fc_gw" }, msgs)
            assertEquals(4, foxF.cores.normal)
            assertEquals(1, gw.cores.normal)
        }

        // 5. BS77-CP02: 《超顕現》(スピリット2体不可 / 3体以上＆トラッシュソウルコア可 / ターン1回同名) + 【界放：2】→ 全サラスヴァティー無消費【転神】
        run {
            val s2sp = newState(Step.FLASH_TIMING, activePlayerId = 1)
            s2sp.flashPriorityPlayerId = 1
            s2sp.player1.trash = Cores(0, 1)
            s2sp.player1.field.addAll(listOf(
                spirit("fc_sar1", "BS77-CP05", normal = 1, seq = 1),
                spirit("fc_sp1", "26RSD03-002", normal = 1, seq = 2),
                spirit("fc_sp2", "26RSD03-002", normal = 1, seq = 3)
            ))
            s2sp.player1.hand.add(om)
            assertTrue(enumerateTlaActions(s2sp).none { it.category.contains("超顕現") }, "スピリット2体では超顕現不可")

            // スピリット3体・相手ターンフラッシュ不可
            val oppTurn = s2sp.snapshot()
            oppTurn.activePlayerId = 2
            oppTurn.flashPriorityPlayerId = 1
            oppTurn.player1.field.add(spirit("fc_sp3", "26RSD03-002", normal = 1, seq = 4))
            assertTrue(enumerateTlaActions(oppTurn).none { it.category.contains("超顕現") }, "相手ターンフラッシュでは超顕現不可")

            // 自分のアタックステップ・スピリット3体以上・トラッシュのソウルコアで超顕現
            val s = newState(Step.FLASH_TIMING, activePlayerId = 1)
            s.flashPriorityPlayerId = 1
            val p = s.player1
            p.reserve = Cores(0, 0)
            p.trash = Cores(0, 1)
            val sar1 = spirit("fc_sar1", "BS77-CP05", normal = 1, seq = 1)
            val sar2 = spirit("fc_sar2", "BS77-CP05", normal = 1, seq = 2)
            p.field.addAll(listOf(
                sar1, sar2,
                spirit("fc_sp1", "26RSD03-002", normal = 1, seq = 3),
                spirit("fc_sp2", "26RSD03-002", normal = 1, seq = 4),
                spirit("fc_sp3", "26RSD03-002", normal = 1, seq = 5)
            ))
            p.hand.add(om)

            val ck = enumerateTlaActions(s).first { it.category.contains("超顕現") && it.placeFrom.any { a -> a.sourceId == "Trash" && a.soul == 1 } }
            assertEquals(0, ck.costToPay)
            applyAction(s, ck, msgs)
            assertEquals(0, p.trash.soul)
            assertTrue(s.oppNoEndAttackStepThisTurn)

            // 2体の創界神から1個ずつ取る【界放：2】→ サラスヴァティーすべて無消費【転神】
            val kaihoPair = enumerateTlaActions(s).first { it.pendingEffectType == "OM_KAIHO2" && it.tlaEffect?.contains("GW_CORE_FROM:") == true }
            applyAction(s, kaihoPair, msgs)
            val tenshinAll = enumerateTlaActions(s).first { it.pendingEffectType == "OM_TENSHIN_OPT" && it.tlaEffect?.contains("TENSHIN_FILTER:") == true }
            applyAction(s, tenshinAll, msgs)
            assertEquals(3000, sar1.tenshinBp)
            assertEquals(3000, sar2.tenshinBp)
        }

        // 6. BS77-CP02: Lv2-3 フラッシュで疲労中サラスヴァティー(2コア)を回復＆コア+1 → 3コアになって【契約域】連鎖誘発
        run {
            val s = newState(Step.FLASH_TIMING, activePlayerId = 1)
            s.flashPriorityPlayerId = 1
            val p = s.player1
            val omF = spirit("fc_om", "BS77-CP02", normal = 3, seq = 1)
            val sar = spirit("fc_sar", "BS77-CP05", normal = 2, exhausted = true, seq = 2).apply { tenshinBp = 3000 }
            p.field.addAll(listOf(omF, sar))
            val flashRef = enumerateTlaActions(s).first { it.type == "FLASH_EFFECT" && it.targetInstanceId == "fc_om" && it.effectTargetId == "fc_sar" }
            applyAction(s, flashRef, msgs)
            assertFalse(sar.isExhausted)
            assertEquals(3, sar.cores.normal)
            assertEquals("KEIYAKUIKI_BURN", s.pendingEffect?.effectType)
            val burn = enumerateTlaActions(s).first { it.effectTargetId == "fc_sar" }
            applyAction(s, burn, msgs)
            assertEquals(0, sar.cores.normal)
            assertEquals(4, s.player2.life)
        }
    }

    /** AI: [BS51-X10] 創界神サラスヴァティー (旧) & [BS76-CX02] 冒険の旗手リベル (緑フラッグネクサス) の検証 */
    @Test
    fun testBS51_X10_And_BS76_CX02() {
        val msgs = mutableListOf<String>()
        val oldSara = card("BS51-X10")
        val libel = card("BS76-CX02")
        val yakurus = card("BS76-029")
        val yusei = card("BS51-031")
        val filler = card("26RSD03-002")

        // 1. CardInfo 読込確認
        assertEquals("創界神サラスヴァティー", oldSara.name)
        assertEquals(listOf(CardColor.RED), oldSara.treatAsColors)
        assertEquals("冒険の旗手リベル", libel.name)
        assertTrue(libel.isContract)
        assertTrue("フラッグ" in libel.systems)

        // 2. BS51-X10: 配置時神託(3枚トラッシュ) & 【転神：2】
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(3, 0)
            p.hand.add(oldSara)
            p.deck.clear()
            p.deck.addAll(listOf(yusei, yakurus, filler, filler))
            p.deckCount = p.deck.size

            val deploy = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("創界神サラスヴァティー") }
            applyAction(s, deploy, msgs)
            assertEquals("OLD_SARA_SHINTAKU_DEPLOY", s.pendingEffect?.effectType)
            applyAction(s, enumerateTlaActions(s).first { it.tlaEffect?.contains("MILL_CHARGE:") == true }, msgs)
            val gw = p.field.first { it.cardNo == "BS51-X10" }
            assertEquals(2, gw.cores.normal, "遊精C3+ヤクルスC5の2枚分でコア+2")

            // アタック宣言ステップで【転神：2】
            s.step = Step.ATTACK_DECLARATION
            val tenshin = enumerateTlaActions(s).first { it.type == "FLASH_EFFECT" && it.targetInstanceId == gw.instanceId }
            applyAction(s, tenshin, msgs)
            assertEquals(0, gw.cores.normal)
            assertEquals(3000, gw.tenshinBp)
            assertTrue(gw.isSpirit)
        }

        // 3. BS76-CX02: 配置時カウント+1 & 旗種緑カード破棄→1ドロー、および BS76-029 コスト3召喚条件充足
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(8, 0)
            p.hand.addAll(listOf(libel, yakurus))
            p.deck.clear()
            p.deck.addAll(listOf(filler, filler))
            p.deckCount = p.deck.size

            val deploy = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("冒険の旗手リベル") }
            applyAction(s, deploy, msgs)
            assertEquals("LIBEL_DEPLOY_COUNT", s.pendingEffect?.effectType)
            applyAction(s, enumerateTlaActions(s).first { it.tlaEffect?.contains("COUNT_ADD:1") == true }, msgs)
            assertEquals(1, p.count)
            // 手札の緑「旗種」ヤクルスを破棄して1ドローできること
            assertTrue(enumerateTlaActions(s).any { it.tlaEffect?.contains("DISCARD_HAND:") == true && it.tlaEffect?.contains("DRAW:1") == true })
            applyAction(s, enumerateTlaActions(s).first { it.tlaEffect == "NONE" }, msgs)

            // そのままリベル(緑フラッグネクサス、緑シンボル1)によりヤクルスのコスト変更召喚(支払2)と通常召喚(支払4)が選べること
            val acts = enumerateTlaActions(s)
            assertTrue(acts.any { it.category.contains("コスト変更召喚") && it.costToPay == 2 }, "リベル配置でヤクルスのコスト3→軽減1=支払2")
            assertTrue(acts.any { it.type == "SUMMON" && !it.category.contains("コスト変更") && it.category.contains("動じないヤクルス") && it.costToPay == 4 })
        }
    }

    /** AI: [BS27-021] 六分儀剣のルリ・オーサ / [BS27-070] 天空を貫くバリスタ / [BS27-024] 金殻皇ローゼンベルグ の検証 */
    @Test
    fun testBS27_RedGreenTrio() {
        val msgs = mutableListOf<String>()
        val ruri = card("BS27-021")
        val ballista = card("BS27-070")
        val rosen = card("BS27-024")
        val filler = card("26RSD03-002")

        // 1. CardInfo 読込確認
        assertEquals(listOf(CardColor.RED), ruri.treatAsColors)
        assertEquals(2, ruri.treatAsColorsMinLv)
        assertEquals(listOf(CardColor.RED, CardColor.GREEN), ballista.symbols)
        assertEquals(listOf(CardColor.GREEN, CardColor.GREEN), rosen.symbols)

        // 2. BS27-021 Lv2: 赤扱い(effectiveColors) & 召喚時自身にも+1コア(Q4940) & バリスタによる2色軽減
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(5, 0)
            val bal = spirit("fc_bal", "BS27-070", normal = 0, seq = 1)
            p.field.add(bal)
            p.hand.add(ruri)

            // バリスタ(赤1+緑1)によりルリ・オーサ(C4, 軽減[緑][緑][赤])は軽減2→コスト2
            val sumRuriLv2 = enumerateTlaActions(s).first {
                it.type == "SUMMON" && it.category.contains("ルリ・オーサ") && it.placeFrom.sumOf { a -> a.normal } == 2
            }
            assertEquals(2, sumRuriLv2.costToPay)
            applyAction(s, sumRuriLv2, msgs)
            val ruriF = p.field.first { it.cardNo == "BS27-021" }
            assertEquals(2, ruriF.level)
            assertTrue(CardColor.RED in ruriF.effectiveColors, "Lv2は赤としても扱う")
            assertTrue(CardColor.GREEN in ruriF.effectiveColors, "Lv2でも緑のまま(Q4938)")

            val boost = enumerateTlaActions(s).first { it.pendingEffectType == "RURI_CORE_BOOST" && it.effectTargetId == ruriF.instanceId }
            applyAction(s, boost, msgs)
            assertEquals(3, ruriF.cores.normal, "Lv2召喚時は自身にコア+1 (2+1=3, Q4940)")
        }

        // 3. BS27-021 Lv1: 赤として扱わない & 召喚時自身にコアを置けない
        run {
            val lv1 = spirit("fc_ruri1", "BS27-021", normal = 1, seq = 1)
            assertEquals(1, lv1.level)
            assertFalse(CardColor.RED in lv1.effectiveColors, "Lv1は赤として扱わない")
            assertTrue(lv1.extraSymbolColors.isEmpty())
        }

        // 4. BS27-024: 召喚時ボイドから+3コア & バリスタ(+ルリLv2で赤シンボル2)下のアタック時BP+10000(+バリスタ+2000)＆【連鎖：赤赤】2ドロー
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.reserve = Cores(6, 0)
            p.field.addAll(listOf(
                spirit("fc_bal", "BS27-070", normal = 0, seq = 1),
                spirit("fc_ruri", "BS27-021", normal = 2, seq = 2)
            ))
            p.hand.add(rosen)
            p.deck.clear()
            p.deck.addAll(listOf(filler, filler, filler))
            p.deckCount = p.deck.size

            // ローゼンベルグ(C8, 軽減[緑][緑][緑][赤][赤]): バリスタ(赤1+緑1)+ルリLv2(緑/赤1)→軽減3→支払5
            val sumRosen = enumerateTlaActions(s).first { it.type == "SUMMON" && it.category.contains("ローゼンベルグ") }
            assertEquals(5, sumRosen.costToPay)
            applyAction(s, sumRosen, msgs)
            val rosF = p.field.first { it.cardNo == "BS27-024" }
            assertEquals(4, rosF.cores.normal, "配置1+召喚時ボイド+3=4 (Lv2)")
            assertEquals(2, rosF.symbols.size, "ダブルシンボル")

            // アタック宣言: バリスタ+2000 + ローゼン+10000 = +12000 & 赤シンボル2以上(バリスタ赤1+ルリLv2赤1)で2ドロー
            s.step = Step.ATTACK_DECLARATION
            val handBefore = p.hand.size
            val atk = enumerateTlaActions(s).first { it.type == "ATTACK" && it.targetInstanceId == rosF.instanceId }
            applyAction(s, atk, msgs)
            assertEquals(9000 + 12000, rosF.effectiveBp(s))
            assertEquals(handBefore + 2, p.hand.size, "赤シンボル2以上で【連鎖】2枚ドロー(Q4946)")
        }
    }

    /** AI: [BS77-075] ブレイブソング / [BS77-X06] 卯の十二神皇ミストラル・ビットX / [PX26-01] 神世界の導き手ヴィーナ / [BS77-RV008] 神楽器サヴィトリー・ヴィーナ / [BS49-081] 巨蟹神刀カニキリ の検証 */
    @Test
    fun testBS77_LatestRecipeFiveCards() {
        val msgs = mutableListOf<String>()
        val braveSong = card("BS77-075")
        val mistral = card("BS77-X06")
        val vina = card("PX26-01")
        val savitri = card("BS77-RV008")
        val kanikiri = card("BS49-081")
        val oldSara = card("BS51-X10")
        val newSara = card("BS77-CP05")

        // 1. CardInfo 読込確認
        assertEquals(listOf(CardColor.YELLOW, CardColor.GREEN, CardColor.ALL), vina.reductionSymbols)
        assertEquals(6, vina.colors.size)
        assertEquals(listOf(CardColor.GREEN, CardColor.GREEN, CardColor.GREEN, CardColor.GREEN), mistral.reductionSymbols)
        assertTrue(mistral.openToHandOnGreenSpirit)
        assertEquals(CardCategory.BRAVE, savitri.category)
        assertEquals(CardCategory.BRAVE, kanikiri.category)
        assertEquals(CardCategory.MAGIC, braveSong.category)

        // 2. PX26-01 の ◇(ALL) 軽減マッチング: 緑シンボル2つ → 緑1+◇1 = 2軽減 → コスト2
        run {
            val s = newState(Step.MAIN)
            val p = s.player1
            p.field.addAll(listOf(
                spirit("fc_g1", "26RSD03-002", normal = 1, seq = 1),
                spirit("fc_g2", "26RSD03-002", normal = 1, seq = 2)
            ))
            assertEquals(2, summonCost(vina, p), "緑2体で緑+ALL=2軽減→コスト2")
        }

        // 3. BS77-075 ブレイブソング: トラッシュの緑創界神を無償配置 + サラスヴァティーから2コア払って回復
        run {
            val s = newState(Step.FLASH_TIMING, activePlayerId = 1)
            s.flashPriorityPlayerId = 1
            val p = s.player1
            p.reserve = Cores(3, 0)
            p.trashCards.add(oldSara)
            val exhGw = spirit("fc_sara", "BS77-CP05", normal = 2, exhausted = true, seq = 1)
            p.field.add(exhGw)
            p.hand.add(braveSong)

            val cast = enumerateTlaActions(s).let { list ->
                list.firstOrNull { it.type == "USE_MAGIC" && it.category.contains("ブレイブソング") }
                    ?: fail("3a cast missing: ${list.map { "${it.type}|${it.category}|${it.pendingEffectType}" }}")
            }
            applyAction(s, cast, msgs)
            val deployTrash = enumerateTlaActions(s).let { list ->
                list.firstOrNull { it.pendingEffectType == "BRAVESONG_DEPLOY" && it.tlaEffect?.contains("DEPLOY_FREE_TRASH:0") == true }
                    ?: fail("3b deployTrash missing: ${list.map { "${it.type}|${it.pendingEffectType}|${it.tlaEffect}" }}")
            }
            applyAction(s, deployTrash, msgs)
            assertTrue(p.field.any { it.cardNo == "BS51-X10" })
            val refAct = enumerateTlaActions(s).let { list ->
                list.firstOrNull { it.pendingEffectType == "BRAVESONG_REFRESH" && it.effectTargetId == "fc_sara" }
                    ?: fail("3c refAct missing: ${list.map { "${it.type}|${it.pendingEffectType}|${it.effectTargetId}|${it.tlaEffect}" }}")
            }
            applyAction(s, refAct, msgs)
            assertFalse(exhGw.isExhausted)
            assertEquals(0, exhGw.cores.normal)
        }

        // 4. BS77-X06 ミストラル・ビットX: 《音速封印》召喚 + Lv2【真・跳躍】デッキ下戻し・ライフ-1・遊精+1コア
        run {
            val s = newState(Step.MAIN, activePlayerId = 1)
            val p = s.player1
            p.reserve = Cores(2, 0)
            p.field.add(spirit("fc_gw", "BS77-CP05", normal = 4, seq = 1))
            p.hand.add(mistral)
            val oppExh = spirit("fc_opp_e", "26RSD03-002", normal = 1, exhausted = true, seq = 2)
            s.player2.field.add(oppExh)

            val onsoku = enumerateTlaActions(s).let { list ->
                list.firstOrNull { it.category.contains("音速") && it.placeFrom.sumOf { a -> a.normal } == 2 }
                    ?: fail("4a onsoku missing: ${list.map { "${it.type}|${it.category}|${it.placeFrom}" }}")
            }
            applyAction(s, onsoku, msgs)
            val mf = p.field.first { it.cardNo == "BS77-X06" }
            assertEquals(2, mf.level)

            // 召喚で誘発した BS77-CP05 の《真・神託》を解決してからアタック宣言へ
            val shintaku = enumerateTlaActions(s).firstOrNull { it.pendingEffectType == "SHINTAKU_CHARGE" && it.effectTargetId == "fc_gw" }
            if (shintaku != null) applyAction(s, shintaku, msgs)

            s.step = Step.ATTACK_DECLARATION
            val atk = enumerateTlaActions(s).let { list ->
                list.firstOrNull { it.type == "ATTACK" && it.targetInstanceId == mf.instanceId }
                    ?: fail("4b atk missing: ${list.map { "${it.type}|${it.targetInstanceId}" }}")
            }
            applyAction(s, atk, msgs)
            val sj = enumerateTlaActions(s).let { list ->
                list.firstOrNull { it.pendingEffectType == "MISTRAL_SHINCHOYAKU" && it.effectTargetId == "fc_opp_e" }
                    ?: fail("4c sj missing: ${list.map { "${it.type}|${it.pendingEffectType}|${it.effectTargetId}|${it.tlaEffect}" }}")
            }
            applyAction(s, sj, msgs)
            assertTrue(s.player2.field.none { it.instanceId == "fc_opp_e" })
            assertEquals(4, s.player2.life)
            assertEquals(3, mf.cores.normal, "真・跳躍で遊精にコア+1 (2+1=3)")
        }

        // 5. PX26-01 ヴィーナ Lv3 フラッシュ: 眷属/締皇スピリット回復
        run {
            val s = newState(Step.FLASH_TIMING, activePlayerId = 1)
            s.flashPriorityPlayerId = 1
            val p = s.player1
            val vf = spirit("fc_vina", "PX26-01", normal = 4, seq = 1)
            val exhM = spirit("fc_mis", "BS77-X06", normal = 1, exhausted = true, seq = 2)
            p.field.addAll(listOf(vf, exhM))

            val ref = enumerateTlaActions(s).let { list ->
                list.firstOrNull { it.type == "FLASH_EFFECT" && it.targetInstanceId == "fc_vina" && it.effectTargetId == "fc_mis" }
                    ?: fail("5 ref missing: ${list.map { "${it.type}|${it.targetInstanceId}|${it.effectTargetId}|${it.tlaEffect}" }}")
            }
            applyAction(s, ref, msgs)
            assertFalse(exhM.isExhausted)
        }

        // 6. BS77-RV008 サヴィトリー・ヴィーナ: 転神創界神アタック時に BP+10000
        run {
            val s = newState(Step.ATTACK_DECLARATION, activePlayerId = 1)
            val p = s.player1
            val sav = spirit("fc_sav", "BS77-RV008", normal = 1, seq = 1)
            val tenshinSara = spirit("fc_ts", "BS77-CP05", normal = 1, seq = 2).apply { tenshinBp = 3000 }
            p.field.addAll(listOf(sav, tenshinSara))

            val atk = enumerateTlaActions(s).let { list ->
                list.firstOrNull { it.type == "ATTACK" && it.targetInstanceId == "fc_ts" }
                    ?: fail("6 atk missing: ${list.map { "${it.type}|${it.targetInstanceId}" }}")
            }
            applyAction(s, atk, msgs)
            assertEquals(13000, tenshinSara.effectiveBp(s))
        }

        // 7. BS49-081 カニキリ: アタック時に相手重疲労 + 緑1色創界神があれば自身回復 (REFRESH_SELF)
        run {
            val s = newState(Step.ATTACK_DECLARATION, activePlayerId = 1)
            val p = s.player1
            val kani = spirit("fc_kani", "BS49-081", normal = 1, seq = 1)
            val atkSp = spirit("fc_atk", "26RSD03-002", normal = 1, seq = 2)
            val gw = spirit("fc_gw", "BS77-CP05", normal = 0, seq = 3)
            val oppSp = spirit("fc_opp", "26RSD03-002", normal = 1, seq = 4)
            p.field.addAll(listOf(kani, atkSp, gw))
            s.player2.field.add(oppSp)

            applyAction(s, enumerateTlaActions(s).first { it.type == "ATTACK" && it.targetInstanceId == "fc_atk" }, msgs)
            val act = enumerateTlaActions(s).let { list ->
                list.firstOrNull { it.pendingEffectType == "KANIKIRI_ATTACK" && it.effectTargetId == "fc_opp" && it.tlaEffect?.contains("REFRESH_SELF") == true }
                    ?: fail("7 kanikiri missing: ${list.map { "${it.type}|${it.pendingEffectType}|${it.effectTargetId}|${it.tlaEffect}" }}")
            }
            applyAction(s, act, msgs)
            assertTrue(oppSp.isHeavyExhausted, "相手スピリットが重疲労すること")
            assertFalse(atkSp.isExhausted, "緑1色創界神があるため攻撃スピリット自身が回復すること")
        }
    }
}
