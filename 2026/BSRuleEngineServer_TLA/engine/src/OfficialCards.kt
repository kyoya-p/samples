package bstools.model

import bstools.model.cards.*

/**
 * TLA+ 未移行のレガシーカード定義リスト (26RSD05 系)。
 * 対応済みカードはすべて tlaengine/spec/BSCard_<cardNo>.tla の CardInfo を単一情報源として自動読込される。
 */
val LEGACY_CARD_DEFINITIONS: List<CardDefinition> = listOf(
    Card26RSD05_001,
    Card26RSD05_002,
    Card26RSD05_003,
    Card26RSD05_004,
    Card26RSD05_005,
    Card26RSD05_006,
    Card26RSD05_007,
    Card26RSD05_008,
    Card26RSD05_009,
    Card26RSD05_010,
    Card26RSD05_011,
    Card26RSD05_012,
    Card26RSD05_013,
    Card26RSD05_014,
    Card26RSD05_X01,
    Card26RSD05_X02,
)

/** 全カード情報 (tlaengine/spec/BSCard_*.tla の CardInfo + 未移行レガシー定義) */
val OFFICIAL_CARDS: Map<String, CardData>
    get() = CardLoader.allCards()
