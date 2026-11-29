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
            isContract = c.isContract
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

    /** AI: 新規 BSCard_*.tla を1ファイル追加するだけでカード情報読込・BSCardRules 自動生成・効果適用まで動作すること */
    @OptIn(ExperimentalForeignApi::class)
    @Test
    fun testSingleTlaFileZeroTouchCardAddition() {
        val specDir = TlaChoiceEngine.resolveSpecDir() ?: fail("tlaengine/spec が見つかりません")
        val baseTemp = (getenv("TEMP")?.toKString() ?: getenv("TMP")?.toKString() ?: ".").replace('/', '\\')
        val tmpSpecDir = "$baseTemp\\bs_single_tla_${getpid()}"
        mkdir(tmpSpecDir)

        fun rw(src: String, dst: String) {
            val f = fopen(src, "rb") ?: error("読めません: $src")
            val bytes = try {
                fseek(f, 0, SEEK_END); val sz = ftell(f); fseek(f, 0, SEEK_SET)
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
                    rw("$specDir\\$name", "$tmpSpecDir\\$name")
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
}
