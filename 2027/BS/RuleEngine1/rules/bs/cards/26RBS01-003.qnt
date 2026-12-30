// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RBS01-003&card_no2=26RBS01-003 (2026-12-29 取得)
module c_26RBS01_003 {
  import bscard.* from "../card"

  pure val card_26RBS01_003: Card = {
    ...blankCard,
    number: "26RBS01-003", block: BlockLetter("A"), rarity: RarityC,
    face: {
      ...blankFace,
      name: "スカッドビースト", cost: 3, reductions: [Reduce(Red), Reduce(Red)], cardType: Spirit,
      illustration: "https://www.battlespirits.com/images/cardlist/26RBS01-003.webp",
      families: ["紅雲", "東雲"],
      levels: [{ lv: 1, cost: 1, bp: Bp(4000) }, { lv: 2, cost: 2, bp: Bp(6000) }],
      symbols: [ExSym(Red)], colors: [Red]
    }
  }
}
