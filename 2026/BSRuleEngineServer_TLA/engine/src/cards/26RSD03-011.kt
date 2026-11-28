package bstools.model.cards

import bstools.model.*

/**
 * [26RSD03-011] 水泡群域
 * AI: カード固有ルールは tlaengine/spec/BSCard_26RSD03_011.tla で管理 (Kotlin 側は CardData のみ)
 */
object Card26RSD03_011 : CardDefinition {
    override val data: CardData = CardData(
        cardNo = "26RSD03-011", name = "水泡群域", cost = 4,
        colors = listOf(CardColor.GREEN),
        reductionSymbols = listOf(CardColor.GREEN, CardColor.GREEN),
        category = CardCategory.NEXUS, lvCosts = listOf(0, 2),
        symbols = listOf(CardColor.GREEN), systems = listOf("甲魚"),
        effect = "[Lv1-2]『配置時』相手のスピリット1体を指定できる。それを疲労させる。\n[Lv2]『自分のメインステップ開始時』疲労状態の系統：「甲魚」を持つ自分のスピリットが2体以上いるなら、ボイドからコア1個を自分のリザーブに置く。",
        lvBps = listOf(), shinkai = false
    )
}
