// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RSD01-012&card_no2=26RSD01-012 (2026-12-29 取得)
module c_26RSD01_012 {
  import bscard.* from "../card"

  pure val card_26RSD01_012: Card = {
    ...blankCard,
    number: "26RSD01-012", block: BlockLetter("A"), rarity: RarityC,
    face: {
      ...blankFace,
      name: "ブレイククロー", cost: 3, reductions: [Reduce(Red), Reduce(Red)], cardType: Magic,
      illustration: "https://www.battlespirits.com/images/cardlist/26RSD01-012.webp",
      families: ["風牙"],
      effects: [
        { ...blankEffect, kind: Declared, timings: [MainTiming],
          text: "真界放していない相手のネクサス1つを指定する。それを破壊する。その後、疲労状態の自分の赤のスピリットがいるなら、自分のトラッシュの（ソウルコア）以外のコア1個をリザーブに置く。" },
        { ...blankEffect, kind: Declared, timings: [FlashTiming],
          text: "自分のスピリット1体を指定する。このターン中、それをBP+3000する。" }
      ],
      symbols: [ExSym(Red)], colors: [Red]
    }
  }
}
