// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RDB01-055&card_no2=26RDB01-055 (2026-12-29 取得)
module c_26RDB01_055 {
  import bscard.* from "../card"

  pure val card_26RDB01_055: Card = {
    ...blankCard,
    number: "26RDB01-055", block: BlockLetter("A"), rarity: RarityC, workIcon: "詩姫",
    face: {
      ...blankFace,
      name: "ハートアロー", cost: 3, reductions: [Reduce(Red), Reduce(Red)], cardType: Magic,
      illustration: "https://www.battlespirits.com/images/cardlist/26RDB01-055.webp",
      families: ["詩姫"],
      effects: [
        { ...blankEffect, kind: Declared, timings: [MainTiming], keywords: [{ name: "チーム", param: "レッドステラ" }],
          text: "疲労状態の【レッドステラ】を持つ自分のスピリットがいるなら、コスト4以下の相手のネクサス1つを指定する。それを破壊する。" },
        { ...blankEffect, kind: Declared, timings: [FlashTiming],
          text: "自分のスピリット1体を指定する。このターン中、それをBP+3000する。" }
      ],
      symbols: [ExSym(Red)], colors: [Red]
    }
  }
}
