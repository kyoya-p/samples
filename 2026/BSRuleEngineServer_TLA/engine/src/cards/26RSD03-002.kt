package bstools.model.cards

import bstools.model.*

/**
 * [26RSD03-002] パッファー
 * AI: カード固有ルールは tlaengine/spec/BSCard_26RSD03_002.tla で管理 (Kotlin 側は CardData のみ)
 */
object Card26RSD03_002 : CardDefinition {
    override val data: CardData = CardData(
        cardNo = "26RSD03-002", name = "パッファー", cost = 3,
        colors = listOf(CardColor.GREEN),
        reductionSymbols = listOf(CardColor.GREEN),
        category = CardCategory.SPIRIT, lvCosts = listOf(1, 2),
        symbols = listOf(CardColor.GREEN), systems = listOf("甲魚"),
        effect = "[Lv1-2]『召喚時』ボイドからコア1個を自分のトラッシュに置く。",
        lvBps = listOf(2000, 3000), shinkai = false
    )
}
