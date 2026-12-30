// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RBS01-X03&card_no2=26RBS01-X03 (2026-12-29 取得)
module c_26RBS01_X03 {
  import bscard.* from "../card"

  pure val card_26RBS01_X03: Card = {
    ...blankCard,
    number: "26RBS01-X03", block: BlockLetter("A"), rarity: RarityX,
    face: {
      ...blankFace,
      name: "轟風ヴァルディガイヤー", cost: 7, reductions: [Reduce(Red), Reduce(Red), Reduce(Red), Reduce(Red)], cardType: Spirit,
      illustration: "https://www.battlespirits.com/images/cardlist/26RBS01-X03.webp",
      families: ["紅雲", "翔龍"],
      effects: [
        { ...blankEffect, levels: [1, 2], kind: Continuous, timings: [WhileAttacking], keywords: [{ name: "激突", param: "" }],
          text: "相手のスピリットすべては、可能ならブロックする。" },
        { ...blankEffect, levels: [2], kind: Triggered, timings: [WhileAttacking], shinkaiho: true,
          text: "BP5000以下の相手のスピリットにブロックされた時、このスピリットを回復させる。" }
      ],
      commons: [Keisho, Shinkaiho],
      levels: [{ lv: 1, cost: 1, bp: Bp(7000) }, { lv: 2, cost: 4, bp: Bp(10000) }],
      symbols: [Sym(Red)], colors: [Red]
    }
  }
}
