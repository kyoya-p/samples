package bstools.model.cards

import bstools.model.*

/**
 * [26RSD03-001] フラッティ
 * AI: カード固有ルールは tlaengine/spec/BSCard_26RSD03_001.tla で管理 (Kotlin 側は CardData のみ)
 */
object Card26RSD03_001 : CardDefinition {
    override val data: CardData = CardData(
        cardNo = "26RSD03-001", name = "フラッティ", cost = 2,
        colors = listOf(CardColor.GREEN),
        reductionSymbols = listOf(CardColor.GREEN),
        category = CardCategory.SPIRIT, lvCosts = listOf(1, 3),
        symbols = listOf(CardColor.GREEN), systems = listOf("甲魚"),
        effect = "[フラッシュ]『相手のアタックステップ』手札のこのカードは、召喚コストの支払いと上に置くコアをリザーブから使用して召喚できる。",
        lvBps = listOf(1000, 3000), shinkai = false
    )
}
