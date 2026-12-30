// 🤖 AI 生成: deck.qnt の確認用 (値の確認と、公式の評価器とサーバー側の評価器の突き合わせ)
// quint compile は init / step のあるモジュールを求めるので、サーバーの deck コマンドが読む JSON もこのモジュールから作る
// 進め方は cardcheck.qnt と同じ
module deckcheck {
  import bscard.* from "./card"
  import deckstats.* from "./deckstats"
  import deck.* from "./deck"

  // ---- 突き合わせ用の進行 ----
  type State = int
  pure val COUNT = entries.length()
  pure def initial(seed: int): State = seed % COUNT
  pure def choices(s: State): List[int] = if (s < 2 * COUNT) [1] else []
  pure def nextState(s: State, c: int): State = s + c
  pure def actor(s: State): int = if (s < 2 * COUNT) 0 else -1
  pure def winner(s: State): int = -1

  // カードをフィールドに置いた例 (コアの数とソウルコアの有無は s で変える)
  pure def onField(s: State): FieldCard = {
    card: entries[s % COUNT].card, cores: s / COUNT + s % 3, soul: s % 2 == 1,
    display: Refreshed, faceUp: true, backSide: false, braves: []
  }

  type Obs = {
    hand: Token, field: Token, level: int, bp: int, standard: bool, report: Report, vocab: Vocab,
    shape: { cats: List[int], sets: List[int], nums: int }
  }

  pure def observe(s: State): Obs = {
    val i = s % COUNT
    val o = onField(s)
    {
      hand: cardToken(2, i + 1, entries[i].card, vocab),
      field: fieldToken(0, i + 1, o, vocab),
      level: fieldLevel(o), bp: fieldBp(o),
      standard: usableInStandard(entries[i].card),
      report: deckReport, vocab: vocab, shape: tokenShape(vocab)
    }
  }

  var st: State
  var obs: Obs

  action init = {
    nondet seed = oneOf(0.to(999))
    val s = initial(seed)
    all { st' = s, obs' = observe(s) }
  }

  action step = any {
    all { choices(st).length() == 0, st' = st, obs' = obs },
    {
      nondet i = oneOf(choices(st).indices())
      val n = nextState(st, choices(st)[i])
      all { st' = n, obs' = observe(n) }
    },
  }

  // 表の、列 col の値の合計
  pure def columnSum(t: Table, col: int): int = t.rows.foldl(0, (a, r) => a + r.values[col])

  pure def face(i: int): Face = entries[i].card.face

  val inv = and {
    // デッキの枚数と種類の数 (samples/cardlist.md)
    COUNT == 15,
    deckSize(entries) == 40,
    deckReport.size == 40,
    deckReport.hand == 4,
    // [S 6-1-1] デッキは 40 枚以上、同じカード名は 3 枚まで
    deckSize(entries) >= 40,
    entries.foldl(true, (ok, e) => ok and e.copies >= 1 and e.copies <= 3),
    // [S 2-13-1-2-1] どのカードもブロックアイコンが英字 (スタンダードで使える)
    entries.foldl(true, (ok, e) => ok and usableInStandard(e.card)),
    // 集計の表: コスト分布の枚数の合計、シンボルの表の枚数の合計 (どのカードもシンボルは 1 種類以下) はデッキ枚数
    columnSum(deckReport.tables[0], 0) == 40,
    columnSum(deckReport.tables[2], 0) == 40,
    // カードの一覧: 15 行、どの行も列の数は見出しと同じ、枚数の列 (先頭) の合計はデッキ枚数
    deckReport.cards.rows.length() == 15,
    deckReport.cards.rows.foldl(true, (ok, x) => ok and x.cells.length() == deckReport.cards.columns.length()),
    deckReport.cards.rows.foldl(0, (a, x) => a + x.cells[0][0].nums[0]) == 40,
    // 色: 赤 37 枚、緑 3 枚
    deckReport.tables[1].rows.length() == 2,
    deckReport.tables[1].rows[0].values == [37],
    deckReport.tables[1].rows[1].values == [3],
    // 《真界放》を持つカード (先頭のラライア) はソウルコア 1 個で Lv2 [S 12-2-1-1-2]。持たないカード (2 番目) は Lv1
    levelOf(face(0), 0, true) == 2, bpAt(face(0), 2) == 2000,
    levelOf(face(1), 0, true) == 1, levelOf(face(1), 1, true) == 2, bpAt(face(1), 2) == 3000,
    // マジックは Lv を持たない
    face(8).levels.length() == 0, levelOf(face(8), 3, false) == 0,
    // Token の大きさ
    entries.foldl(true, (ok, e) => ok and tokenFits(cardToken(2, 1, e.card, vocab), vocab)),
    tokenFits(fieldToken(0, 1, onField(st), vocab), vocab),
  }
}
