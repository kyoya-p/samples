// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RBS02-002&card_no2=26RBS02-002 (2026-12-29 取得)
module c_26RBS02_002 {
  import bscard.* from "../card"

  pure val card_26RBS02_002: Card = {
    ...blankCard,
    number: "26RBS02-002", block: BlockLetter("A"), rarity: RarityC,
    face: {
      ...blankFace,
      name: "ロップ＝ヤーラ", cost: 2, reductions: [Reduce(Red)], cardType: Spirit,
      illustration: "https://www.battlespirits.com/images/cardlist/26RBS02-002.webp",
      families: ["紅雲", "風炎"],
      levels: [{ lv: 1, cost: 1, bp: Bp(2000) }, { lv: 2, cost: 2, bp: Bp(3000) }],
      symbols: [ExSym(Red)], colors: [Red]
    }
  }
}
