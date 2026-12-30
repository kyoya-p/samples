// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RBS03-X01&card_no2=26RBS03-X01 (2026-12-29 取得)
module c_26RBS03_X01 {
  import bscard.* from "../card"

  pure val card_26RBS03_X01: Card = {
    ...blankCard,
    number: "26RBS03-X01", block: BlockLetter("A"), rarity: RarityX,
    face: {
      ...blankFace,
      name: "真紅の刀華リテニア", cost: 6, reductions: [Reduce(Red), Reduce(Red)], cardType: Spirit,
      illustration: "https://www.battlespirits.com/images/cardlist/26RBS03-X01.webp",
      families: ["紅雲", "刀華", "翔龍"],
      effects: [
        { ...blankEffect, levels: [1, 2], kind: Triggered, timings: [OnSummon],
          text: "BP4000以下の相手のスピリット1体を指定する。それを破壊する。この継召で除外した系統：「紅雲」/「煉翼」を持つカードのEXシンボル1つにつき、指定するBPを+2000する。" },
        { ...blankEffect, levels: [2], kind: Triggered, timings: [OtherTiming("自分のエンドステップ")], shinkaiho: true,
          text: "自分のトラッシュの（ソウルコア）以外のコア1個をこのスピリットに置ける。" }
      ],
      commons: [Keisho, Shinkaiho],
      levels: [{ lv: 1, cost: 1, bp: Bp(6000) }, { lv: 2, cost: 3, bp: Bp(8000) }],
      symbols: [Sym(Red)], colors: [Red]
    }
  }
}
