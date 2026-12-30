// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RSD09-004&card_no2=26RSD09-004 (2026-12-29 取得)
module c_26RSD09_004 {
  import bscard.* from "../card"

  pure val card_26RSD09_004: Card = {
    ...blankCard,
    number: "26RSD09-004", block: BlockLetter("A"), rarity: RarityR,
    face: {
      ...blankFace,
      name: "ファルテックス", cost: 3, reductions: [Reduce(Red), Reduce(Red)], cardType: Spirit,
      illustration: "https://www.battlespirits.com/images/cardlist/26RSD09-004.webp",
      families: ["煉翼"],
      effects: [
        { ...blankEffect, levels: [1, 2], kind: Continuous, timings: [WhileAttacking],
          text: "このスピリットをBP+2000する。" },
        { ...blankEffect, levels: [2], kind: Triggered, timings: [OnAttack], shinkaiho: true,
          text: "自分の手札が5枚以下なら、1枚ドローする。" }
      ],
      commons: [Shinkaiho],
      levels: [{ lv: 1, cost: 1, bp: Bp(3000) }, { lv: 2, cost: 3, bp: Bp(4000) }],
      symbols: [ExSym(Red)], colors: [Red]
    }
  }
}
