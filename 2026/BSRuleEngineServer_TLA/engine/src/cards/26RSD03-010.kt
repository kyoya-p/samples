package bstools.model.cards

import bstools.model.*

/**
 * [26RSD03-010] 最奥：緑淵深
 * AI: カード固有ルールは tlaengine/spec/BSCard_26RSD03_010.tla で管理 (Kotlin 側は CardData のみ)
 */
object Card26RSD03_010 : CardDefinition {
    override val data: CardData = CardData(
        cardNo = "26RSD03-010", name = "最奥：緑淵深", cost = 3,
        colors = listOf(CardColor.GREEN),
        reductionSymbols = listOf(CardColor.GREEN, CardColor.GREEN),
        category = CardCategory.NEXUS, lvCosts = listOf(0, 3),
        symbols = listOf(CardColor.GREEN), systems = listOf("甲魚"),
        effect = "[Lv1-2]『自分のアタックステップ』アタックしている系統：「甲魚」を持つ自分のスピリットすべてをBP+1000する。\n[Lv2]《真界放》【起動：メイン】〔ターン1回〕自分の手札のコスト4以下で系統：「甲魚」を持つカード1枚を相手に見せる。それをデッキの下に戻す▶1枚ドローする。",
        lvBps = listOf(), shinkai = true
    )
}
