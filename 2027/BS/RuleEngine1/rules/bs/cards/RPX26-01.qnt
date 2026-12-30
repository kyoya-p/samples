// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=RPX26-01&card_no2=RPX26-01 (2026-12-29 取得)
module c_RPX26_01 {
  import bscard.* from "../card"

  pure val card_RPX26_01: Card = {
    ...blankCard,
    number: "RPX26-01", block: BlockLetter("A"), rarity: OtherRarity("PX"),
    face: {
      ...blankFace,
      name: "獅龍王レオン・ハウル", cost: 8, reductions: [Reduce(Red), Reduce(Red), Reduce(Red)], cardType: Spirit,
      illustration: "https://www.battlespirits.com/images/cardlist/RPX26-01.webp",
      families: ["紅雲", "皇獣"],
      effects: [
        { ...blankEffect, levels: [1, 2], kind: Triggered, timings: [OnSummon],
          text: "BP4000以下の自分と相手のスピリット合計5体を指定する。それらを破壊する。破壊したスピリット1体につき、1枚ドローする。" },
        { ...blankEffect, levels: [2], kind: Continuous, timings: [WhileAttacking], shinkaiho: true,
          text: "このスピリットをBP+4000する。" }
      ],
      commons: [Keisho, Shinkaiho],
      levels: [{ lv: 1, cost: 1, bp: Bp(7000) }, { lv: 2, cost: 5, bp: Bp(10000) }],
      symbols: [Sym(Red)], colors: [Red]
    }
  }
}
