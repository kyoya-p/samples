// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RBS02-089&card_no2=26RBS02-089 (2026-12-29 取得)
module c_26RBS02_089 {
  import bscard.* from "../card"

  pure val card_26RBS02_089: Card = {
    ...blankCard,
    number: "26RBS02-089", block: BlockLetter("A"), rarity: RarityR,
    face: {
      ...blankFace,
      name: "ラピッドリッパー", cost: 3, reductions: [Reduce(Green)], cardType: Magic,
      illustration: "https://www.battlespirits.com/images/cardlist/26RBS02-089.webp",
      families: ["海緑"],
      effects: [
        { ...blankEffect, kind: Declared, timings: [FlashTiming],
          text: "回復状態の相手のスピリット1体を、相手が指定する。それを疲労させる。" }
      ],
      commons: [SoulMagic([Sym(Green)])],
      symbols: [ExSym(Green)], colors: [Green]
    }
  }
}
