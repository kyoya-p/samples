package bstools.model.cards

import bstools.model.*

/**
 * [26RSD03-007] ガリザロト
 * AI: カード固有ルールは tlaengine/spec/BSCard_26RSD03_007.tla で管理 (Kotlin 側は CardData のみ)
 */
object Card26RSD03_007 : CardDefinition {
    override val data: CardData = CardData(
        cardNo = "26RSD03-007", name = "ガリザロト", cost = 5,
        colors = listOf(CardColor.GREEN),
        reductionSymbols = listOf(CardColor.GREEN, CardColor.GREEN, CardColor.GREEN),
        category = CardCategory.SPIRIT, lvCosts = listOf(1, 2),
        symbols = listOf(CardColor.GREEN), systems = listOf("甲魚"),
        effect = "[Lv1-2]『アタック時』疲労状態の相手のスピリット1体を指定できる。このバトル中、それは可能なら疲労状態でもブロックしなければならない。\n[Lv2]《真界放》『アタック中』このスピリットをBP+2000する。",
        lvBps = listOf(5000, 6000), shinkai = true
    )
}
