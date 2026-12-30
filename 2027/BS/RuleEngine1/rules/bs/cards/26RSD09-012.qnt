// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RSD09-012&card_no2=26RSD09-012 (2026-12-29 取得)
module c_26RSD09_012 {
  import bscard.* from "../card"

  pure val card_26RSD09_012: Card = {
    ...blankCard,
    number: "26RSD09-012", block: BlockLetter("A"), rarity: RarityR,
    face: {
      ...blankFace,
      name: "ブレイズドロー", cost: 4, reductions: [Reduce(Red), Reduce(Red)], cardType: Magic,
      illustration: "https://www.battlespirits.com/images/cardlist/26RSD09-012.webp",
      families: ["煉翼"],
      effects: [
        { ...blankEffect, kind: Declared, timings: [MainTiming],
          text: "2枚ドローする。" },
        { ...blankEffect, kind: Declared, timings: [FlashTiming],
          text: "自分のスピリット1体を指定する。このターン中、それをBP+2000する。" }
      ],
      commons: [Keisho],
      symbols: [], colors: [Red]
    }
  }
}
