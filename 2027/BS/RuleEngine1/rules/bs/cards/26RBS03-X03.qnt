// 🤖 AI 生成: カード 1 種の情報 (デッキ検討用のデータ)。項目の出典と扱いは ../deck.qnt の先頭の注記
// 出典: https://www.battlespirits.com/cardlist/detail_iframe.php?card_no=26RBS03-X03&card_no2=26RBS03-X03 (2026-12-29 取得)
module c_26RBS03_X03 {
  import bscard.* from "../card"

  pure val card_26RBS03_X03: Card = {
    ...blankCard,
    number: "26RBS03-X03", block: BlockLetter("A"), rarity: RarityX,
    face: {
      ...blankFace,
      name: "煉凰ゼクーガ", cost: 7, reductions: [Reduce(Red), Reduce(Red), Reduce(Red), Reduce(Red)], cardType: Spirit,
      illustration: "https://www.battlespirits.com/images/cardlist/26RBS03-X03.webp",
      families: ["煉翼"],
      effects: [
        { ...blankEffect, levels: [1, 2], kind: Triggered, timings: [OnAttack], keywords: [{ name: "ソウル覚醒", param: "" }],
          text: "自分のフィールド/トラッシュの（ソウルコア）を、このスピリットに置ける。そうしたなら、このスピリットを回復させる。自身は【ソウル覚醒】をターンに1回しか使えない。" },
        { ...blankEffect, levels: [2], kind: Triggered, timings: [WhileAttacking], shinkaiho: true,
          text: "バトル終了時、相手のライフのコア1個をリザーブに置く。自身は同じカード名のこの効果をターンに1回しか使えない。" }
      ],
      commons: [Keisho, Shinkaiho],
      levels: [{ lv: 1, cost: 1, bp: Bp(8000) }, { lv: 2, cost: 5, bp: Bp(11000) }],
      symbols: [Sym(Red)], colors: [Red]
    }
  }
}
