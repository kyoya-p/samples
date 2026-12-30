// 🤖 AI 生成: デッキ (カードと枚数の並び) の集計。デッキ検討用
// サーバーの deck コマンドとデッキ検討の画面が表示する形 (Report) にまとめる。確率の計算はサーバー側 (Quint は整数だけのため)
// 根拠 (公式): [S] スタンダード 総合ルール Ver.1.1 https://www.battlespirits.com/pdf/comprehensive-rules-standard.pdf
//   6-2-1-4 ゲーム前に各プレイヤーはデッキからカードを 4 枚ドローする (最初の手札の枚数)
module deckstats {
  import bscard.* from "./card"

  // デッキの 1 行: カードと、その枚数
  type Entry = { card: Card, copies: int }

  // 文中の {0} {1} … は nums の値で置き換えて表示される
  type Text = { text: str, nums: List[int] }
  type Row = { label: Text, values: List[int] }
  // columns の先頭は label の列の見出し。残りは values の各列の見出し
  type Table = { title: str, columns: List[str], rows: List[Row] }
  // 「最初の手札に 1 枚以上ある確率」を出す対象と、その枚数
  type Draw = { label: Text, count: int }
  // カードの一覧 (画面の表示用)。Line は、部品 (Text) を続けて並べた 1 行ぶんの表示
  type Line = List[Text]
  // cells は columns の各列の表示。notes は、その行の下に続けて出す行 (効果など)
  type ListRow = { cells: List[Line], notes: List[Line] }
  type Listing = { title: str, columns: List[str], rows: List[ListRow] }
  type Report = { title: str, size: int, hand: int, cards: Listing, tables: List[Table], draws: List[Draw] }

  // [S 6-2-1-4] 最初の手札の枚数
  pure val OPENING_HAND = 4

  pure def txt(t: str): Text = { text: t, nums: [] }

  pure def deckSize(es: List[Entry]): int = es.foldl(0, (a, e) => a + e.copies)

  // 条件に合うカードの枚数
  pure def countIf(es: List[Entry], p: Entry => bool): int = es.foldl(0, (a, e) => if (p(e)) a + e.copies else a)

  pure def has(l: List[a], x: a): bool = l.select(y => y == x).length() > 0

  pure def addUnique(l: List[a], x: a): List[a] = if (has(l, x)) l else l.append(x)

  // 先頭の値が大きい順に並べる (同じ値は元の順)
  type Sorting = { rest: List[Row], out: List[Row] }
  pure def sortRows(rows: List[Row]): List[Row] =
    range(0, rows.length()).foldl({ rest: rows, out: [] }, (acc, _) => {
      val best = range(0, acc.rest.length()).foldl(0, (b, i) =>
        if (acc.rest[i].values[0] > acc.rest[b].values[0]) i else b)
      { rest: acc.rest.slice(0, best).concat(acc.rest.slice(best + 1, acc.rest.length())),
        out: acc.out.append(acc.rest[best]) }
    }).out

  // ---- カード種類 ----
  // 並びは bscard の typeIndex の番号順
  pure val TYPE_NAMES: List[str] = ["スピリット", "アルティメット", "ブレイヴ", "ネクサス", "マジック", "その他"]

  pure def typeOf(e: Entry): int = typeIndex(e.card.face.cardType)

  // デッキに入っているカード種類の番号
  pure def typesIn(es: List[Entry]): List[int] =
    range(0, TYPE_COUNT).select(t => countIf(es, e => typeOf(e) == t) > 0)

  // ---- コスト分布 [S 2-2] ----
  pure def maxCost(es: List[Entry]): int = es.foldl(0, (m, e) => if (e.card.face.cost > m) e.card.face.cost else m)

  pure def costTable(es: List[Entry]): Table = {
    val types = typesIn(es)
    {
      title: "コスト分布",
      columns: ["コスト", "枚数"].concat(mapList(types, t => TYPE_NAMES[t])),
      rows: range(0, maxCost(es) + 1).foldl([], (rows, c) => rows.append({
        label: { text: "{0}", nums: [c] },
        values: [countIf(es, e => e.card.face.cost == c)]
          .concat(mapList(types, t => countIf(es, e => e.card.face.cost == c and typeOf(e) == t)))
      }))
    }
  }

  // ---- 属性 (色) [S 2-11] ----
  // 並びは bscard の colorIndex の番号順
  pure val COLOR_NAMES: List[str] = ["赤", "紫", "緑", "白", "黄", "青"]

  pure def hasColor(e: Entry, c: int): bool = has(mapList(e.card.face.colors, colorIndex), c)

  // 色ごとの、その色を持つカードの枚数 (複数色のカードはそれぞれの色で数える)
  pure def colorTable(es: List[Entry]): Table = {
    title: "属性 (色)",
    columns: ["色", "枚数"],
    rows: range(0, COLOR_COUNT).foldl([], (rows, c) => {
      val n = countIf(es, e => hasColor(e, c))
      if (n == 0) rows else rows.append({ label: txt(COLOR_NAMES[c]), values: [n] })
    })
  }

  // ---- シンボル [S 2-10] ----
  // 並びは bscard の symbolIndex の番号順
  pure val SYMBOL_NAMES: List[str] = [
    "赤", "紫", "緑", "白", "黄", "青",
    "赤 EX", "紫 EX", "緑 EX", "白 EX", "黄 EX", "青 EX",
    "神 (赤)", "神 (紫)", "神 (緑)", "神 (白)", "神 (黄)", "神 (青)",
    "神", "究極", "その他"
  ]

  // カード 1 枚が持つ、番号 s のシンボルの数
  pure def symbolCount(e: Entry, s: int): int = e.card.face.symbols.select(x => symbolIndex(x) == s).length()

  // シンボルごとの、それを持つカードの枚数と、シンボルの数の合計。最後にシンボルを持たないカードの枚数
  pure def symbolTable(es: List[Entry]): Table = {
    val rows = range(0, SYMBOL_COUNT).foldl([], (acc, s) => {
      val cards = countIf(es, e => symbolCount(e, s) > 0)
      if (cards == 0) acc
      else acc.append({ label: txt(SYMBOL_NAMES[s]), values: [cards, es.foldl(0, (a, e) => a + e.copies * symbolCount(e, s))] })
    })
    val none = countIf(es, e => e.card.face.symbols.length() == 0)
    {
      title: "シンボル",
      columns: ["シンボル", "枚数", "シンボルの数"],
      rows: if (none == 0) rows else rows.append({ label: txt("なし"), values: [none, 0] })
    }
  }

  // ---- 系統 [S 2-6] ----
  // デッキに出てくる系統 (出てきた順)
  pure def familiesIn(es: List[Entry]): List[str] =
    es.foldl([], (acc, e) => e.card.face.families.foldl(acc, (a, f) => addUnique(a, f)))

  // 系統ごとの、その系統を持つカードの枚数 (多い順)。最後に系統を持たないカードの枚数
  pure def familyTable(es: List[Entry]): Table = {
    val rows = sortRows(mapList(familiesIn(es), f =>
      { label: txt(f), values: [countIf(es, e => has(e.card.face.families, f))] }))
    val none = countIf(es, e => e.card.face.families.length() == 0)
    {
      title: "系統",
      columns: ["系統", "枚数"],
      rows: if (none == 0) rows else rows.append({ label: txt("なし"), values: [none] })
    }
  }

  // ---- カードの一覧 (画面の表示用) ----
  // 書き方は [L] 公式カードリストの各カードのページ (../deck.qnt の先頭の注記) に合わせる。
  // この 15 種に例が無いもの (制限効果、起動型のコスト、シンボルが複数のソウルマジック、[バースト]、【合体中】) は
  // bscard の型の注記の表記で出す
  pure def numText(n: int): Text = { text: "{0}", nums: [n] }

  // 部品の間に sep を挟んで 1 行にする
  pure def joinWith(parts: List[Text], sep: str): Line =
    range(0, parts.length()).foldl([], (acc, i) =>
      if (i == 0) acc.append(parts[i]) else acc.append(txt(sep)).append(parts[i]))

  pure def orNone(l: Line): Line = if (l.length() == 0) [txt("なし")] else l

  // 並びは bscard の reductionIndex の番号順
  pure val REDUCTION_NAMES: List[str] = ["赤", "紫", "緑", "白", "黄", "青", "神", "究極", "その他"]

  // 並びは bscard の timingTag の番号 - 5 の順 (OtherTiming は中身の文字を『』で囲んで出す)
  pure val TIMING_NAMES: List[str] = [
    "[メイン]", "[フラッシュ]", "『召喚時』", "『アタック時』", "『アタック中』", "『ブロック時』", "『ブロック中』",
    "『配置時』", "『破壊時』", "『相手による破壊時』", "[バースト]", "【合体中】"
  ]

  // [L] のカテゴリー: 契約スピリット / トークンスピリット など
  pure def typeLine(f: Face): Line =
    (if (f.contract) [txt("契約")] else []).concat(if (f.token) [txt("トークン")] else [])
      .concat([txt(TYPE_NAMES[typeIndex(f.cardType)])])

  // [L] の BP/コア の欄と同じく、《真界放》を持つカードの Lv2 は「コア n/（ソウルコア）」と書く
  pure def levelText(f: Face, l: Level): Text = {
    val soul = l.lv == 2 and hasShinkaiho(f)
    match l.bp {
      | Bp(n) => {
          text: if (soul) "Lv{0} BP {2} (コア {1}/（ソウルコア）)" else "Lv{0} BP {2} (コア {1})",
          nums: [l.lv, l.cost, n]
        }
      | NoBp => { text: if (soul) "Lv{0} (コア {1}/（ソウルコア）)" else "Lv{0} (コア {1})", nums: [l.lv, l.cost] }
    }
  }

  // 効果を発揮する Lv。[L] の書き方: [Lv1-2] / [Lv2]。続き番号でなければ 1 つずつ
  pure def levelsParts(lvs: List[int]): Line =
    if (lvs.length() == 0) []
    else if (lvs.length() == 1) [{ text: "[Lv{0}]", nums: [lvs[0]] }]
    else if (lvs[lvs.length() - 1] - lvs[0] + 1 == lvs.length()) [{ text: "[Lv{0}-{1}]", nums: [lvs[0], lvs[lvs.length() - 1]] }]
    else lvs.foldl([], (acc, lv) => acc.append({ text: "[Lv{0}]", nums: [lv] }))

  pure def keywordParts(k: Keyword): Line =
    if (k.param == "") [txt("【"), txt(k.name), txt("】")]
    else [txt("【"), txt(k.name), txt("："), txt(k.param), txt("】")]

  pure def timingParts(t: Timing): Line = match t {
    | OtherTiming(x) => [txt("『"), txt(x), txt("』")]
    | _ => [txt(TIMING_NAMES[timingTag(t) - 5])]
  }

  // [S 12-3] 制限効果
  pure def limitParts(l: Limit): Line = match l {
    | NoLimit => []
    | OncePerTurn => [txt("〔ターン1回〕")]
    | NoDuplicate => [txt("〔重複不可〕")]
    | NoDuplicateOncePerTurn => [txt("〔重複不可・ターン1回〕")]
  }

  // 効果 1 つを 1 行にする。[L] の並び: Lv → 《真界放》・キーワード効果 → 発揮する時 → 文
  pure def effectLine(e: Effect): Line =
    levelsParts(e.levels)
      .concat(if (e.shinkaiho) [txt("《真界放》")] else [])
      .concat(flatList(e.keywords, keywordParts))
      .concat(flatList(e.timings, timingParts))
      .concat(limitParts(e.limit))
      .concat(if (e.cost == "") [] else [txt(e.cost), txt("▶")])
      .concat([txt(e.text)])

  // カードそのものに付く共通効果を 1 つ 1 行にする。《真界放》は Lv の欄に出すので、ここには出さない
  pure def commonLines(f: Face): List[Line] =
    f.commons.foldl([], (acc, c) => match c {
      | Keisho => acc.append([txt("《継召》")])
      | SoulMagic(syms) => acc.append(
          [txt("《ソウルマジック：")].concat(joinWith(mapList(syms, x => txt(SYMBOL_NAMES[symbolIndex(x)])), "・"))
            .concat([txt("》")]))
      | OtherCommon(x) => acc.append([txt(x)])
      | Shinkaiho => acc
    })

  pure def listRow(e: Entry): ListRow = {
    val f = e.card.face
    {
      cells: [
        [numText(e.copies)],
        [numText(f.cost)],
        [txt(f.name)],
        [txt(e.card.number)],
        typeLine(f),
        orNone(joinWith(mapList(f.colors, c => txt(COLOR_NAMES[colorIndex(c)])), "・")),
        orNone(joinWith(mapList(f.reductions, x => txt(REDUCTION_NAMES[reductionIndex(x)])), "・")),
        orNone(joinWith(mapList(f.symbols, x => txt(SYMBOL_NAMES[symbolIndex(x)])), "・")),
        orNone(joinWith(mapList(f.families, x => txt(x)), "・")),
        orNone(joinWith(mapList(f.levels, l => levelText(f, l)), " / "))
      ],
      notes: commonLines(f).concat(f.effects.foldl([], (acc, x) => acc.append(effectLine(x))))
    }
  }

  // 注意: ここと上の notes は mapList でなく組み込みの foldl で書く。
  // mapList に渡す関数の中から mapList を呼ぶと、公式の評価器 (quint 0.35.1 の run / REPL) では外側の mapList の引数が
  // 内側のものに置き換わり、結果が変わる (例: mapList([1, 2, 3], x => mapList([10, 20], y => x + y)) が [[11, 21], 3, 4])
  pure def listing(es: List[Entry]): Listing = {
    title: "カード一覧",
    columns: ["枚数", "コスト", "カード名", "カード番号", "カード種類", "色", "軽減シンボル", "シンボル", "系統", "Lv と BP (必要なコア)"],
    rows: es.foldl([], (acc, e) => acc.append(listRow(e)))
  }

  // ---- まとめ ----
  pure def report(title: str, es: List[Entry]): Report = {
    title: title,
    size: deckSize(es),
    hand: OPENING_HAND,
    cards: listing(es),
    tables: [costTable(es), colorTable(es), symbolTable(es), familyTable(es)],
    draws: mapList(es, e => { label: txt(e.card.face.name), count: e.copies })
  }

  // ---- 評価値の入力 (Token) に変換する時の番号の割り当て ----
  // デッキに出てくるキーワード効果の名前 (出てきた順)
  pure def keywordsIn(es: List[Entry]): List[str] =
    es.foldl([], (acc, e) => e.card.face.effects.foldl(acc, (a, x) => x.keywords.foldl(a, (b, k) => addUnique(b, k.name))))

  // カードの種類の番号は、デッキの並びの位置 + 1 (0 は「不明」)
  pure def vocabOf(es: List[Entry]): Vocab =
    { kinds: es.length() + 1, families: familiesIn(es), keywords: keywordsIn(es) }
}
