// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RSD01-014&card_no2=26RSD01-014 (2026-12-29 取得)
module c_26RSD01_014 {
  import bscard.* from "../card"

  pure val card_26RSD01_014: Card = {
    ...blankCard,
    number: "26RSD01-014", block: BlockLetter("A"), rarity: RarityC,
    face: {
      ...blankFace,
      name: "フレイムハリケーン", cost: 6, reductions: [Reduce(Red), Reduce(Red), Reduce(Red)], cardType: Magic,
      illustration: "https://www.battlespirits.com/images/cardlist/26RSD01-014.webp",
      families: ["風牙"],
      effects: [
        { ...blankEffect, kind: Declared, timings: [FlashTiming],
          text: "BP7000以下の相手のスピリット1体を指定する。それを破壊する。このターンに自分のライフが減っていたなら、かわりに指定するBPを10000以下にする。" }
      ],
      commons: [SoulMagic([Sym(Red)])],
      symbols: [ExSym(Red)], colors: [Red]
    }
  }
}
