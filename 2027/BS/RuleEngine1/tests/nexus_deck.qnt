// 🤖 AI 生成: 確認用のデッキ。進行 (rules/rule.qnt) の、ネクサスと【レッドステラ】の処理を確かめるために使う。デッキ検討には使わない
// 「確認用」で始まる名前の 6 種は、確認のために作ったデータ (実在のカードではない)。ほかの 7 種は rules/bs/cards/ のデータ
// 使い方: rules/ の写しの bs/deck.qnt を、このファイルに置き換える (import の場所は、その置き場所から見たもの)。mise run bscheck が build\nexus に写しを作り、
//         nexus_test.qnt (場面ごとのテスト) と不変条件 inv を流す
module deck {
  import bscard.* from "./card"
  import deckstats.* from "./deckstats"
  import c_26RSD09_001.* from "./cards/26RSD09-001"
  import c_26RBS02_002.* from "./cards/26RBS02-002"
  import c_26RBS01_003.* from "./cards/26RBS01-003"
  import c_26RBS02_089.* from "./cards/26RBS02-089"
  import c_26RSD01_012.* from "./cards/26RSD01-012"
  import c_26RDB01_055.* from "./cards/26RDB01-055"
  import c_26RBS03_087.* from "./cards/26RBS03-087"

  // 《真界放》を持たないネクサス。コスト 4 (ハートアローで指定できる上限)
  pure val nexusPlain: Card = {
    ...blankCard, number: "TEST-01", block: BlockLetter("A"),
    face: {
      ...blankFace, name: "確認用ネクサス 甲", cost: 4, reductions: [Reduce(Red)], cardType: Nexus,
      levels: [{ lv: 1, cost: 0, bp: NoBp }, { lv: 2, cost: 2, bp: NoBp }], symbols: [Sym(Red)], colors: [Red]
    }
  }

  // 《真界放》を持つネクサス。Lv2 の時が真界放状態 [S 3-3-3-4]
  pure val nexusShinkai: Card = {
    ...blankCard, number: "TEST-02", block: BlockLetter("A"),
    face: {
      ...blankFace, name: "確認用ネクサス 乙", cost: 3, reductions: [Reduce(Red)], cardType: Nexus, commons: [Shinkaiho],
      levels: [{ lv: 1, cost: 0, bp: NoBp }, { lv: 2, cost: 3, bp: NoBp }], symbols: [Sym(Red)], colors: [Red]
    }
  }

  // コスト 5 のネクサス (ハートアローでは指定できない)。青
  pure val nexusCostly: Card = {
    ...blankCard, number: "TEST-03", block: BlockLetter("A"),
    face: {
      ...blankFace, name: "確認用ネクサス 丙", cost: 5, reductions: [Reduce(Blue), Reduce(Red)], cardType: Nexus,
      levels: [{ lv: 1, cost: 0, bp: NoBp }, { lv: 2, cost: 1, bp: NoBp }], symbols: [Sym(Blue)], colors: [Blue]
    }
  }

  pure def teamSpirit(number: str, name: str, team: str, color: Color): Card = {
    ...blankCard, number: number, block: BlockLetter("A"),
    face: {
      ...blankFace, name: name, cost: 1, cardType: Spirit,
      effects: [{ ...blankEffect, keywords: [{ name: "チーム", param: team }] }],
      levels: [{ lv: 1, cost: 1, bp: Bp(1000) }, { lv: 2, cost: 3, bp: Bp(3000) }], symbols: [Sym(color)], colors: [color]
    }
  }

  // カードと枚数 (40 枚)
  pure val entries: List[Entry] = [
    { card: card_26RSD09_001, copies: 3 },   // ラライア
    { card: card_26RBS02_002, copies: 3 },   // ロップ＝ヤーラ
    { card: card_26RBS01_003, copies: 3 },   // スカッドビースト
    { card: card_26RBS02_089, copies: 3 },   // ラピッドリッパー
    { card: card_26RSD01_012, copies: 4 },   // ブレイククロー
    { card: card_26RDB01_055, copies: 4 },   // ハートアロー
    { card: card_26RBS03_087, copies: 2 },   // フレイムストーム
    { card: nexusPlain, copies: 3 },
    { card: nexusShinkai, copies: 3 },
    { card: nexusCostly, copies: 3 },
    { card: teamSpirit("TEST-04", "確認用スピリット 赤 レッドステラ", "レッドステラ", Red), copies: 3 },
    { card: teamSpirit("TEST-05", "確認用スピリット 青 レッドステラ", "レッドステラ", Blue), copies: 3 },
    { card: teamSpirit("TEST-06", "確認用スピリット 赤 別のチーム", "別のチーム", Red), copies: 3 }
  ]

  pure val deckReport: Report = report("確認用のデッキ (40 枚)", entries)

  pure val vocab: Vocab = vocabOf(entries)
}
