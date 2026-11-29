package bstools.model

import kotlin.random.Random

/**
 * ゲーム初期化ロジック。GameServer と Playmats の双方が同じ初期化を使えるよう共有する
 * (以前は Playmats にだけ存在し、GameServer は似て非なる初期化を独自に持っていた)。
 */

/** デッキファイルが読み込めない場合のフォールバック用デッキ (26RSD03 のスピリットの一部、公式カードデータ) */
fun createKogyoDeckCards(): List<CardData> =
    listOf("26RSD03-001", "26RSD03-002", "26RSD03-004", "26RSD03-X01", "26RSD03-X02").map { CardLoader.loadCard(it) }

private fun resolveDeckDisplayLabel(deckSpec: String, deckLabel: String): String {
    val trimmedLabel = deckLabel.trim()
    if (trimmedLabel.isNotEmpty()) return trimmedLabel
    return when {
        deckSpec.contains("rairyu", ignoreCase = true) -> "雷竜"
        deckSpec.contains("fara", ignoreCase = true) -> "ファラ"
        deckSpec.contains("kogyo", ignoreCase = true) -> "甲魚"
        else -> "カスタム"
    }
}

/** 総合ルール 6-2-1: 契約カードがあれば1枚を初期手札に加え、残り枚数をデッキ上から引いて初期手札4枚とする */
private fun drawInitialHand(cards: MutableList<CardData>, rng: Random): Pair<MutableList<CardData>, MutableList<CardData>> {
    cards.shuffle(rng)
    val contractIdx = cards.indexOfFirst { it.isContract }
    if (contractIdx < 0) {
        return cards.take(INITIAL_HAND_SIZE).toMutableList() to cards.drop(INITIAL_HAND_SIZE).toMutableList()
    }
    val hand = mutableListOf(cards.removeAt(contractIdx))
    val drawCount = maxOf(0, INITIAL_HAND_SIZE - hand.size)
    hand.addAll(cards.take(drawCount))
    return hand to cards.drop(drawCount).toMutableList()
}

/** 総合ルール 6-1〜6-2 に基づくゲーム開始処理 (セットアップ + 先攻1ターン目の開始ステップ群) */
fun createInitialGameState(
    deck1Name: String = "deck-kogyo.yaml",
    deck2Name: String = "deck-kogyo.yaml",
    seed: Long = 42L,
    format: GameFormat = GameFormat.STANDARD,
    deck1Label: String = "",
    deck2Label: String = ""
): GameState {
    val d1Cards = CardLoader.resolveDeck(deck1Name).ifEmpty { createKogyoDeckCards() }.toMutableList()
    val d2Cards = CardLoader.resolveDeck(deck2Name).ifEmpty { createKogyoDeckCards() }.toMutableList()

    val rng = Random(seed)
    val (p1Hand, p1Deck) = drawInitialHand(d1Cards, rng)
    val (p2Hand, p2Deck) = drawInitialHand(d2Cards, rng)

    val p1Label = resolveDeckDisplayLabel(deck1Name, deck1Label)
    val p2Label = resolveDeckDisplayLabel(deck2Name, deck2Label)

    val state = GameState(
        turn = 1,
        activePlayerId = 1,
        step = Step.START,
        player1 = PlayerState(
            playerId = 1,
            name = "Player 1 ($p1Label)",
            life = 5,
            reserve = Cores(3, 1),
            trash = Cores(0, 0),
            deckCount = p1Deck.size,
            hand = p1Hand,
            deck = p1Deck
        ),
        player2 = PlayerState(
            playerId = 2,
            name = "Player 2 ($p2Label)",
            life = 5,
            reserve = Cores(3, 1),
            trash = Cores(0, 0),
            deckCount = p2Deck.size,
            hand = p2Hand,
            deck = p2Deck
        ),
        format = format,
        seed = seed
    )
    // 先攻1ターン目の開始処理 (スタート→ドロー→リフレッシュ→メイン。コアステップは無し)
    beginTurn(state, mutableListOf())
    return state
}
