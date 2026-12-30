// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RSD09-001&card_no2=26RSD09-001 (2026-12-29 取得)
module c_26RSD09_001 {
  import bscard.* from "../card"

  pure val card_26RSD09_001: Card = {
    ...blankCard,
    number: "26RSD09-001", block: BlockLetter("A"), rarity: RarityC,
    face: {
      ...blankFace,
      name: "ラライア", cost: 0, reductions: [], cardType: Spirit,
      illustration: "https://www.battlespirits.com/images/cardlist/26RSD09-001.webp",
      families: ["煉翼"],
      effects: [
        { ...blankEffect, levels: [1, 2], kind: Continuous,
          text: "（ソウルコア）が置かれていないこのスピリットはアタックできない。" }
      ],
      commons: [Shinkaiho],
      levels: [{ lv: 1, cost: 1, bp: Bp(1000) }, { lv: 2, cost: 3, bp: Bp(2000) }],
      symbols: [Sym(Red)], colors: [Red]
    }
  }
}
