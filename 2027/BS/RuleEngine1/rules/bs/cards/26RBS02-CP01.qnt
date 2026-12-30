// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RBS02-CP01&card_no2=26RBS02-CP01 (2026-12-29 取得)
module c_26RBS02_CP01 {
  import bscard.* from "../card"

  pure val card_26RBS02_CP01: Card = {
    ...blankCard,
    number: "26RBS02-CP01", block: BlockLetter("A"), rarity: OtherRarity("CP"),
    face: {
      ...blankFace,
      name: "ゲートオープン、界放", cost: 4, reductions: [Reduce(Red), Reduce(Red)], cardType: Magic,
      illustration: "https://www.battlespirits.com/images/cardlist/26RBS02-CP01.webp",
      families: ["紅雲"],
      effects: [
        { ...blankEffect, kind: Declared, timings: [MainTiming],
          text: "自分のデッキの上から4枚をオープンする。その中の継召を持つスピリットカード2枚までを手札に加える。残りは好きな順でデッキの下に戻す。" },
        { ...blankEffect, kind: Declared, timings: [FlashTiming],
          text: "自分のスピリット1体を指定する。このターン中、それをBP+2000する。" }
      ],
      symbols: [], colors: [Red]
    }
  }
}
