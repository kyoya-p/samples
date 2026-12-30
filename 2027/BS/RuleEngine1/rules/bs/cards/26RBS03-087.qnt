// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RBS03-087&card_no2=26RBS03-087 (2026-12-29 取得)
module c_26RBS03_087 {
  import bscard.* from "../card"

  pure val card_26RBS03_087: Card = {
    ...blankCard,
    number: "26RBS03-087", block: BlockLetter("A"), rarity: RarityR,
    face: {
      ...blankFace,
      name: "フレイムストーム", cost: 6, reductions: [Reduce(Red), Reduce(Red)], cardType: Magic,
      illustration: "https://www.battlespirits.com/images/cardlist/26RBS03-087.webp",
      families: ["紅雲"],
      effects: [
        { ...blankEffect, kind: Declared, timings: [FlashTiming],
          text: "BP合計7000まで相手のスピリット3体までを指定する。それらを破壊する。このターンに自分のライフが減っていたなら、かわりに指定するBPを合計10000までにする。" }
      ],
      commons: [SoulMagic([Sym(Red)])],
      symbols: [], colors: [Red]
    }
  }
}
