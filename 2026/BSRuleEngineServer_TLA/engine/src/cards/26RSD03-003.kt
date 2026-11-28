package bstools.model.cards

import bstools.model.*

/**
 * [26RSD03-003] ラスヘッド
 * AI: カード固有ルールは tlaengine/spec/BSCard_26RSD03_003.tla で管理 (Kotlin 側は CardData のみ)
 */
object Card26RSD03_003 : CardDefinition {
    override val data: CardData = CardData(
        cardNo = "26RSD03-003", name = "ラスヘッド", cost = 3,
        colors = listOf(CardColor.GREEN),
        reductionSymbols = listOf(CardColor.GREEN),
        category = CardCategory.SPIRIT, lvCosts = listOf(1, 3),
        symbols = listOf(CardColor.GREEN), systems = listOf("海緑", "甲魚"),
        effect = "[Lv1-2]『召喚時』コスト4以下の相手のスピリット1体を指定できる。それを疲労させる。\n[Lv2]《真界放》『アタック中』このスピリットをBP+2000する。",
        lvBps = listOf(3000, 5000), shinkai = true
    )
}
