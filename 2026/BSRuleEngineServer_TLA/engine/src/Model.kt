package bstools.model

import kotlinx.serialization.Serializable

/**
 * カード属性（色）
 */
@Serializable
enum class CardColor(val displayName: String) {
    RED("赤"),
    PURPLE("紫"),
    GREEN("緑"),
    WHITE("白"),
    YELLOW("黄"),
    BLUE("青"),
    GOD("神"),
    ALL("全"),
    NONE("無");

    companion object {
        fun fromString(str: String): List<CardColor> {
            val list = mutableListOf<CardColor>()
            for (c in entries) {
                if (c != NONE && str.contains(c.displayName)) {
                    val idx = str.indexOf(c.displayName)
                    val rest = str.substring(idx + c.displayName.length)
                    val count = rest.firstOrNull()?.digitToIntOrNull() ?: 1
                    repeat(count) { list.add(c) }
                }
            }
            return list
        }
    }
}

/**
 * カード種別
 */
@Serializable
enum class CardCategory(val displayName: String) {
    SPIRIT("スピリット"),
    NEXUS("ネクサス"),
    MAGIC("マジック"),
    BRAVE("ブレイヴ"),
    ULTIMATE("アルティメット")
}

/**
 * 対戦フォーマット (総合ルール 1-1-1)。
 * ターンシークエンスが異なり、スタンダードは8ステップ制、エターナルは第2メインステップがない7ステップ制。
 * 使用できるカードも異なる (スタンダード: ブロックアイコンが英字のみ / エターナル: 禁止カードを除く全カード)。
 */
@Serializable
enum class GameFormat(val displayName: String) {
    STANDARD("スタンダード"),
    ETERNAL("エターナル");

    /** エターナルにはアタックステップの後の第2メインステップが存在しない */
    val hasSecondMain: Boolean get() = this == STANDARD

    companion object {
        fun fromString(s: String): GameFormat =
            if (s.contains("eternal", ignoreCase = true) || s.contains("エターナル")) ETERNAL else STANDARD
    }
}

/**
 * ターンステップ・フェイズ (スタンダードフォーマット対応)
 */
@Serializable
enum class Step(val displayName: String) {
    START("スタートステップ"),
    CORE("コアステップ"),
    DRAW("ドローステップ"),
    REFRESH("リフレッシュステップ"),
    MAIN("メインステップ"),
    ATTACK_START("アタックステップ開始"),
    ATTACK_DECLARATION("アタック宣言"),
    FLASH_TIMING("フラッシュタイミング"),
    BLOCK_DECLARATION("ブロック宣言"),
    BATTLE_RESOLUTION("バトル解決"),
    // 総合ルール 7-1-1: スタンダードは8ステップ制で、アタックステップの後に第2メインステップを持つ
    // (エターナルには第2メインステップが存在しない)
    MAIN_2("第2メインステップ"),
    END("エンドステップ")
}

/**
 * コア情報 (通常コア + ソウルコア)
 */
@Serializable
data class Cores(
    var normal: Int = 0,
    var soul: Int = 0
) {
    val total: Int get() = normal + soul

    fun format(): String = if (soul == 0) "$total" else "${total}s"

    fun formatIcons(): String {
        if (total == 0) return "-"
        return "🔷".repeat(normal) + "🔶".repeat(soul)
    }

    fun add(norm: Int, s: Int = 0) {
        normal += norm
        soul += s
    }

    fun sub(norm: Int, s: Int = 0) {
        normal = maxOf(0, normal - norm)
        soul = maxOf(0, soul - s)
    }
}

/**
 * カードマスターデータ
 */
@Serializable
data class CardData(
    val cardNo: String,
    val name: String,
    val cost: Int,
    val colors: List<CardColor> = listOf(CardColor.GREEN),
    val reductionSymbols: List<CardColor> = emptyList(),
    val category: CardCategory = CardCategory.SPIRIT,
    val lvCosts: List<Int> = listOf(1),
    val symbols: List<CardColor> = listOf(CardColor.GREEN),
    val systems: List<String> = emptyList(),
    val effect: String = "",
    /** Lvごとの基本BP (lvCosts と同じ並び) */
    val lvBps: List<Int> = emptyList(),
    /** 《真界放》: Lv2 に必要な数のコアを置くか、ソウルコアが置かれていれば Lv2 になる (総合ルール 3-2-5-5 / 3-3-3-4) */
    val shinkai: Boolean = false,
    /** 契約カードか (初期手札1枚確定・相手による離脱時に魂状態にできる) */
    val isContract: Boolean = false,
    /** AI: 効果の使用タイミング (構造化データ)。マジックの [メイン] / [フラッシュ] 効果の有無を表す。
     * AI: 既定は効果テキスト行頭のタイミング記号から1度だけ導出する ([parseEffectTimings])。
     * AI: ルール判定は本文の部分一致 (`effect.contains("フラッシュ")`) ではなく、この値を参照する。
     */
    val timings: Set<EffectTiming> = parseEffectTimings(effect),
    /** AI: このカードの色・シンボルを他の色としても扱う指定 (例: BS52-020 の RED) */
    val treatAsColors: List<CardColor> = emptyList(),
    /** AI: treatAsColors が有効になる最低 Lv (既定 1。例: BS27-021 は Lv2) */
    val treatAsColorsMinLv: Int = 1,
    /** AI: 自分の緑のスピリットの効果でデッキからオープンされたとき、手札5枚以下なら手札に加えられるか */
    val openToHandOnGreenSpirit: Boolean = false,
    /** AI: Lv[protectDestroyToHandMinLv]以上の間、相手の効果で破壊されたとき手札に戻る系統 */
    val protectDestroyToHandSystem: String? = null,
    val protectDestroyToHandMinLv: Int = 0,
    /** AI: 自分のカウントがこの値以上の間、フィールド上のコストを [fieldCostOverride] に変更する */
    val fieldCostCountThreshold: Int = 0,
    val fieldCostOverride: Int = 0
)

/** AI: 効果の使用タイミング。マジックはメインステップで [MAIN]・[FLASH] の両方、フラッシュタイミングでは [FLASH] のみ使用できる */
@Serializable
enum class EffectTiming { MAIN, FLASH }

/**
 * AI: 効果テキストの各行の行頭にあるタイミング記号 ([メイン] / [フラッシュ]。全角括弧・【】表記も可) を構造化データへ変換する。
 * AI: 本文中に「フラッシュ」という語が現れるだけの行 (例: 「フラッシュタイミングで…」) はタイミングとみなさない。
 */
fun parseEffectTimings(effect: String): Set<EffectTiming> {
    val result = mutableSetOf<EffectTiming>()
    for (raw in effect.split('\n')) {
        val line = raw.trim()
        for ((open, close) in listOf("[" to "]", "［" to "］", "【" to "】")) {
            if (line.startsWith("${open}フラッシュ$close")) result.add(EffectTiming.FLASH)
            if (line.startsWith("${open}メイン$close")) result.add(EffectTiming.MAIN)
        }
    }
    return result
}

/**
 * Lvコストを満たしている中で最大のLvを返す (総合ルール 2-8-3)。
 * Lvコスト0は、ネクサスのLv1 (3-3-3-3) を表す。
 * [shinkai] (《真界放》) のカードは、ソウルコアが置かれていれば Lv2 になる (3-2-5-5 / 3-3-3-4)。
 * コアを動かした後のLvを先読みするためにも使うので、コア数を引数で受け取る。
 */
fun levelFor(lvCosts: List<Int>, coreTotal: Int, coreSoul: Int, shinkai: Boolean = false): Int {
    var lv = 0
    for ((idx, req) in lvCosts.withIndex()) {
        val satisfied = when {
            req > 0 -> coreTotal >= req
            idx == 0 -> true
            else -> coreSoul > 0
        }
        if (satisfied) lv = idx + 1
    }
    if (shinkai && coreSoul > 0 && lv >= 1 && lvCosts.size >= 2) lv = maxOf(lv, 2)
    return lv
}

/**
 * フィールド上のカード状態
 */
@Serializable
data class FieldCard(
    val instanceId: String,
    val cardNo: String,
    var name: String,
    var category: CardCategory,
    var colors: List<CardColor>,
    var cores: Cores,
    var isExhausted: Boolean = false,
    /** 重疲労状態 (逆向き180度。1回の回復で疲労状態になる) */
    var isHeavyExhausted: Boolean = false,
    var lvCosts: List<Int> = listOf(1),
    var baseSymbols: List<CardColor> = listOf(CardColor.GREEN),
    var systems: List<String> = emptyList(),
    /** Lvごとの基本BP (lvCosts と同じ並び) */
    var lvBps: List<Int> = emptyList(),
    /** フィールドに置かれた通し番号 (重複しない一意の番号) */
    var seq: Int = 0,
    var cost: Int = 3,
    /** 《真界放》 (ソウルコアが置かれていれば Lv2) */
    var shinkai: Boolean = false,
    /** 一時的なBP増減修正値 */
    var bpModifier: Int = 0,
    /** 契約カードか */
    var isContract: Boolean = false,
    /** 魂状態か (シンボル・Lvなし、通常効果の対象外、【復活】等で参照) */
    var isSoulState: Boolean = false,
    /** 【転神】中のスピリットとしての基本BP (>0 の間はスピリットとしても扱い、創界神ネクサス以外では破壊されない) */
    var tenshinBp: Int = 0,
    /** AI: このカードの色・シンボルを他の色としても扱う指定 */
    var treatAsColors: List<CardColor> = emptyList(),
    /** AI: treatAsColors が有効になる最低 Lv (既定 1) */
    var treatAsColorsMinLv: Int = 1,
    /** AI: Lv[protectDestroyToHandMinLv]以上の間、相手の効果で破壊されたとき手札に戻る系統 */
    var protectDestroyToHandSystem: String? = null,
    var protectDestroyToHandMinLv: Int = 0,
    /** AI: 自分のカウントがこの値以上の間、フィールド上のコストを [fieldCostOverride] に変更する */
    var fieldCostCountThreshold: Int = 0,
    var fieldCostOverride: Int = 0,
    /** AI: 煌臨元・合体ブレイヴ等、このカードの下に置かれているカード */
    var underCards: MutableList<CardData> = mutableListOf()
) {
    /** 系統：「創界神」を持つ創界神ネクサスか */
    val isGrandwalker: Boolean get() = "創界神" in systems

    /** AI: カウント条件によるフィールド上の実効コスト */
    fun effectiveCost(ownerCount: Int): Int =
        if (!isSoulState && level >= 1 && fieldCostCountThreshold > 0 && ownerCount >= fieldCostCountThreshold) {
            fieldCostOverride
        } else {
            cost
        }

    /** AI: 効果適用後の色集合 (treatAsColorsMinLv 以上かつ非魂状態なら treatAsColors を含む) */
    val effectiveColors: Set<CardColor>
        get() = if (level >= treatAsColorsMinLv && !isSoulState) (colors + treatAsColors).toSet() else colors.toSet()

    /** AI: 基本シンボル以外の追加シンボル色 (treatAsColors および創界神の神シンボル) */
    val extraSymbolColors: Set<CardColor>
        get() = if (level >= 1 && !isSoulState && baseSymbols.isNotEmpty()) {
            (if (level >= treatAsColorsMinLv) treatAsColors.toSet() else emptySet()) +
                if (isGrandwalker) setOf(CardColor.GOD) else emptySet()
        } else {
            emptySet()
        }

    /** 現在スピリットとして扱うか (元スピリットまたは【転神】中で魂状態ではない) */
    val isSpirit: Boolean get() = !isSoulState && (category == CardCategory.SPIRIT || tenshinBp > 0)

    /** 重疲労させる (疲労かつ重疲労) */
    fun heavyExhaust() {
        isExhausted = true
        isHeavyExhausted = true
    }

    /** 回復処理 (重疲労なら疲労へ、疲労なら未疲労へ) */
    fun refresh() {
        if (isHeavyExhausted) {
            isHeavyExhausted = false
            isExhausted = true
        } else {
            isExhausted = false
        }
    }
    /** 現在のLvに対応する基本BP (修正なし) */
    val baseBp: Int
        get() {
            if (isSoulState) return 0
            if (tenshinBp > 0) return tenshinBp
            if (lvBps.isEmpty()) return 0
            val idx = (level - 1).coerceIn(0, lvBps.size - 1)
            return lvBps[idx]
        }

    /** 現在のLvに対応するBP */
    val currentBp: Int
        get() = maxOf(0, baseBp + bpModifier)

    /**
     * 盤面 [state] に応じた動的効果（例: 『アタック中』BP+2000 等、TLA+ 効果は bpModifier に直接反映）を適用した実効BP。
     */
    fun effectiveBp(state: GameState? = null, isAttackingHypothetical: Boolean = false): Int = currentBp

    val level: Int get() = if (isSoulState) 0 else levelFor(lvCosts, cores.total, cores.soul, shinkai)

    val symbols: List<CardColor>
        get() = if (level > 0) baseSymbols else emptyList()

    /** フィールド番号(通し番号)付きの表示名 (例: "#1 パッファー") */
    val displayName: String
        get() = if (seq > 0) "#$seq $name" else name
}

/**
 * プレイヤー盤面状態
 */
@Serializable
data class PlayerState(
    val playerId: Int,
    var name: String,
    // 総合ルール 6-2-1-3: ライフに5個、リザーブに通常コア3個 + ソウルコア1個
    var life: Int = 5,
    var reserve: Cores = Cores(3, 1),
    var trash: Cores = Cores(0, 0),
    var deckCount: Int = 36,
    var hand: MutableList<CardData> = mutableListOf(),
    var deck: MutableList<CardData> = mutableListOf(),
    var field: MutableList<FieldCard> = mutableListOf(),
    var trashCards: MutableList<CardData> = mutableListOf(),
    /** AI: カウント (契約・封印等) */
    var count: Int = 0,
    /** AI: ゲームから除外されたカード */
    var exiledCards: MutableList<CardData> = mutableListOf()
)

/**
 * ゲーム全体の局面状態
 */
@Serializable
data class GameState(
    var turn: Int = 1,
    var activePlayerId: Int = 1,
    var step: Step = Step.MAIN,
    val player1: PlayerState = PlayerState(1, "Player 1"),
    val player2: PlayerState = PlayerState(2, "Player 2"),
    var attackingCardId: String? = null,
    var blockingCardId: String? = null,
    var mustBlockInstanceId: String? = null,
    var winner: Int? = null,
    var format: GameFormat = GameFormat.STANDARD,
    var seed: Long = 42L,
    /**
     * これまでに到達した局面のハッシュ。同じ局面に戻る手を検出するために保持する。
     * その手自体は合法なので選択は妨げないが、評価値を0にしてAIの自動選択が
     * 往復し続けないようにし、UIには「選ぶと局面が進まない」ことを明記する。
     */
    var visitedPositions: MutableSet<Long> = mutableSetOf(),
    /** フィールドに置かれるカードの通し番号カウンタ */
    var nextCardSeq: Int = 1,
    /** ゲーム開始から評価・推論計算を行った累計局面数 */
    var evaluatedCount: Long = 0L,
    /**
     * 直前のプレイ等 (コアの再配置以外の手) の後に、コアの再配置をすでに行った対象のキー
     * ([GameAction.rearrangeKey]: カードの instanceId / "SOUL" / 一括再配置は "ALL")。
     * 同じ対象の再配置を2回続けても1回で同じ結果にできるため、同じキーの再配置は列挙しない
     * (コアを動かし続ける循環を構造的になくす)。再配置以外の手・ステップ進行で空に戻る。
     * 局面ハッシュには含めない (同じ配置に戻る手は「同一局面」として扱う)
     */
    var coreWindow: MutableSet<String> = mutableSetOf(),
    /** ターンに1回しか使えない効果の使用済みフラグ (例: "fc_26RSD03-010_2:Lv2_SHINKAI_MAIN") */
    var usedOncePerTurnEffects: MutableSet<String> = mutableSetOf(),
    /** AI: ゲーム中に1回しか使えない効果の使用済みフラグ (beginTurn で消さない) */
    var usedOncePerGameEffects: MutableSet<String> = mutableSetOf(),
    /** 公開・オープンされたカードのリスト (相手・観戦者にも確認できるように表示) */
    var openedCards: MutableList<CardData> = mutableListOf(),
    /** フラッシュタイミングで優先権を持つプレイヤーID (総合ルール 8-1-2-1: 防御側から優先権を得る) */
    var flashPriorityPlayerId: Int? = null,
    /** フラッシュタイミングでの連続パス回数 (2回連続パスでフラッシュ終了) */
    var flashPassCount: Int = 0,
    /** 未解決の効果（召喚時効果等の対象選択）がある場合の情報 */
    var pendingEffect: PendingEffect? = null,
    /** 同時・連鎖発生した未解決効果の待機キュー */
    var pendingQueue: MutableList<PendingEffect> = mutableListOf(),
    /** AI: このバトル中だけアタッカーへ付与している BP 修正値 (endBattle で元に戻す) */
    var battleBpBonus: Int = 0,
    /** AI: アタッカーがバトル終了時に生き残っていれば実行する TLA+ 汎用効果命令 */
    var battleEndEffect: String? = null,
    /** AI: 直前の OPEN_TOP が緑のスピリットによるものだったか */
    var openedByGreenSpirit: Boolean = false,
    /** AI: 直前の OPEN_TOP が緑カードの効果によるものだったか */
    var openedByGreenEffect: Boolean = false,
    /** AI: 直前の OPEN_TOP 発揮元カードの系統集合 */
    var openedSourceSystems: MutableSet<String> = mutableSetOf(),
    /** AI: 直前の OPEN_TOP 時点でのプレイヤーの手札枚数 */
    var openedHandCount: Int = 0,
    /** AI: このターンの間、相手はバースト効果を発揮できない */
    var oppNoBurstThisTurn: Boolean = false,
    /** AI: このターンの間、相手は効果でアタックステップを終了できない */
    var oppNoEndAttackStepThisTurn: Boolean = false
) {
    val activePlayer: PlayerState get() = if (activePlayerId == 1) player1 else player2
    val opponentPlayer: PlayerState get() = if (activePlayerId == 1) player2 else player1

    fun allPendingEffects(): List<PendingEffect> = listOfNotNull(pendingEffect) + pendingQueue

    fun ownerOfPending(pe: PendingEffect): Int {
        pe.playerId?.let { return it }
        if (player1.field.any { it.instanceId == pe.cardInstanceId }) return player1.playerId
        if (player2.field.any { it.instanceId == pe.cardInstanceId }) return player2.playerId
        return activePlayerId
    }

    fun choosingPlayerPendingEffects(): List<PendingEffect> {
        val pid = choosingPlayerId
        return allPendingEffects().filter { ownerOfPending(it) == pid }
    }

    fun removePendingEffect(cardInstanceId: String?, effectType: String?): PendingEffect? {
        val list = allPendingEffects().toMutableList()
        if (list.isEmpty()) return null
        val idx = list.indexOfFirst {
            (cardInstanceId == null || it.cardInstanceId == cardInstanceId) &&
                (effectType == null || it.effectType == effectType)
        }.let { if (it >= 0) it else 0 }
        val removed = list.removeAt(idx)
        pendingEffect = list.firstOrNull()
        pendingQueue = if (list.size > 1) list.drop(1).toMutableList() else mutableListOf()
        return removed
    }

    /**
     * いま選択を行うプレイヤー。通常はターンプレイヤーだが、
     * フラッシュタイミングは防御側から優先権を得て交互に行い (総合ルール 8-1-2-1)、
     * ブロック宣言はアタックされている側が行う (総合ルール 8-1-3-1)。
     * 未解決の効果がある場合はターンプレイヤー側から順に解決する (総合ルール 8-1)。
     */
    val choosingPlayerId: Int
        get() {
            val allP = allPendingEffects()
            if (allP.isNotEmpty()) {
                if (allP.any { ownerOfPending(it) == activePlayerId }) return activePlayerId
                return ownerOfPending(allP.first())
            }
            return when (step) {
                Step.FLASH_TIMING -> flashPriorityPlayerId ?: opponentPlayer.playerId
                Step.BLOCK_DECLARATION -> opponentPlayer.playerId
                else -> activePlayerId
            }
        }

    val choosingPlayer: PlayerState get() = if (choosingPlayerId == 1) player1 else player2
    val notChoosingPlayer: PlayerState get() = if (choosingPlayerId == 1) player2 else player1
}

/**
 * 未解決の効果（召喚時効果等の対象選択）
 */
@Serializable
data class PendingEffect(
    val cardInstanceId: String,
    val effectType: String,
    val description: String = "",
    // AI: マジック等、場に置かれないカードによる未解決効果のカード番号と持ち主
    val cardNo: String? = null,
    val playerId: Int? = null
)

/**
 * プレイヤーが選択可能なアクション
 */
@Serializable
data class AvailableAction(
    val actionId: Int,
    val type: String, // SUMMON, ATTACK, BLOCK, USE_MAGIC, MOVE_CORE, END_STEP, SURRENDER
    val description: String,
    val targetCardId: String? = null,
    val costRequired: Int = 0,
    val scoreEstimate: Double = 0.0
)

/**
 * X探索・大会調査結果データモデル
 */
@Serializable
data class DeckTrendEntry(
    val archetype: String,
    val winCount: Int,
    val sharePercent: Double,
    val sampleDeckList: List<String> = emptyList(),
    val sourceTweets: List<String> = emptyList()
)

@Serializable
data class MetaReport(
    val generatedAt: String,
    val totalTournaments: Int,
    val totalWinners: Int,
    val trends: List<DeckTrendEntry>
)
