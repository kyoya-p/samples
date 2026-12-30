// 🤖 AI 生成: Battle Spirits のカードの情報 (属性) の型と、評価値の入力 (Token) への変換。デッキ検討用のデータの入れ物
// 根拠 (公式):
//   [S] スタンダード 総合ルール Ver.1.1 (最終更新日 2026/11/27) https://www.battlespirits.com/pdf/comprehensive-rules-standard.pdf
//       2 章 カードの情報 / 3 章 カードの種類 / 4 章 ゲームの領域 / 5-5 カードの表示形式 / 5-7 コア / 9-1-3 効果の分類 / 12 章
//   [SM] オフィシャル・ルールマニュアル [スタンダード] page03 https://www.battlespirits.com/rule/official-rule-manual-standard/page03.html
//   [E] オフィシャル・ルールマニュアル [エターナル] https://www.battlespirits.com/rule/official-rule-manual-eternal/
//       page02 カードの種類 / page03 カードの見方 / page09 ブレイヴ / page10 アルティメット / page11 特殊なネクサス /
//       page12 特殊な効果 / page15 用語集
// 含まないもの: カードの実データ、ゲームの進行 (ターン・コストの支払い・バトル・効果の解決) の処理
module bscard {
  // ================= カードに記されている情報 =================

  // [S 2-11] 属性 (色)。6 色
  type Color = Red | Purple | Green | White | Yellow | Blue

  // [S 2-5] カード種類。スタンダードは Spirit / Nexus / Magic の 3 種類
  // [E page02] エターナルは Ultimate / Brave を加えた 5 種類
  type CardType = Spirit | Nexus | Magic | Ultimate | Brave | OtherType(str)

  // [S 2-10] シンボル。色のシンボルと EX シンボル
  // [E page03] 神・究極などの特殊なシンボル、色を持つ神シンボル
  type Symbol = Sym(Color) | ExSym(Color) | GodSym | GodSymOf(Color) | UltimateSym | OtherSym(str)

  // [S 2-3] 軽減シンボル (対応するシンボルの色)
  // [E page10, page11] 軽減シンボル「究極」「神」
  type Reduction = Reduce(Color) | ReduceGod | ReduceUltimate | ReduceOther(str)

  // [S 2-9] BP。BP を持たないカード (ネクサスなど) は NoBp
  type BpValue = NoBp | Bp(int)

  // [S 2-8] Lv と Lv コスト (その Lv に必要なコアの数)
  type Level = { lv: int, cost: int, bp: BpValue }

  // [S 12-2] 共通効果のうち、効果を発揮する時を表すもの
  type Timing =
    | MainTiming              // [メイン]
    | FlashTiming             // [フラッシュ]
    | OnSummon                // 『召喚時』
    | OnAttack                // 『アタック時』
    | WhileAttacking          // 『アタック中』
    | OnBlock                 // 『ブロック時』
    | WhileBlocking           // 『ブロック中』
    | OnDeploy                // 『配置時』
    | OnDestroyed             // 『破壊時』
    | OnDestroyedByOpponent   // 『相手による破壊時』
    | BurstTiming             // [E page12] [バースト：条件] (条件は Effect.text に書く)
    | WhileBraved             // [E page09] 【合体中】
    | OtherTiming(str)

  // [S 9-1-3] 効果の分類: 常在型 / 誘発型 / 起動型 / 宣言型 / 置換型
  type EffectKind = Continuous | Triggered | Activated | Declared | Replacement

  // [S 12-3] 制限効果: なし / 〔ターン1回〕 / 〔重複不可〕 / 〔重複不可・ターン1回〕
  type Limit = NoLimit | OncePerTurn | NoDuplicate | NoDuplicateOncePerTurn

  // [S 12-1] キーワード効果。【名前：内容】 (内容が無ければ空)
  type Keyword = { name: str, param: str }

  // [S 12-2] 共通効果のうち、カードそのものに付くもの
  type Common =
    | Shinkaiho                 // 《真界放》 (Lv2 コストに真界放と書かれている)
    | SoulMagic(List[Symbol])   // 《ソウルマジック》 (指定されたシンボル)
    | Keisho                    // 《継召》
    | OtherCommon(str)

  // [S 2-7] カードテキストのうち、効果 1 つ
  type Effect = {
    levels: List[int],          // 発揮する Lv (Lv の指定が無ければ空) [S 2-8-2]
    kind: EffectKind,
    timings: List[Timing],
    keywords: List[Keyword],
    limit: Limit,
    shinkaiho: bool,            // 真界放効果か [S 12-2-1-1-3]
    cost: str,                  // 起動型効果の「▶」より前 [S 9-1-6-2] (無ければ空)
    text: str                   // 効果の文章 (注釈文 [S 2-7-1-1] を含む)
  }

  // [S 2-13] ブロックアイコン (英字 / 数字 / なし)
  type BlockIcon = BlockLetter(str) | BlockNumber(int) | NoBlock

  // [S 2-16-1-1] レアリティ。 [SM] X > M > R > C  [E page03] XX > X > M > R > C と特別なもの (転醒X、契約X など)
  type Rarity = RarityC | RarityR | RarityM | RarityX | RarityXX | OtherRarity(str)

  // カードの片面に記されている情報
  type Face = {
    name: str,                  // [S 2-1] カード名 (同名カード識別番号を含まない)
    nameId: int,                // [S 2-1-4] 同名カード識別番号 (無ければ 0)
    cost: int,                  // [S 2-2] コスト
    reductions: List[Reduction],  // [S 2-3] 軽減シンボル (個数ぶん並べる)
    illustration: str,          // [S 2-4] イラスト (画像の参照先。ルール上の意味は無い)
    cardType: CardType,         // [S 2-5] カード種類
    contract: bool,             // [E page12] カード種類の欄に「契約」
    token: bool,                // [E page12] カード種類の欄に「トークン」
    families: List[str],        // [S 2-6] 系統
    effects: List[Effect],      // [S 2-7] カードテキスト (効果)
    commons: List[Common],      // [S 12-2] 共通効果 (カードそのものに付くもの)
    levels: List[Level],        // [S 2-8] Lv と Lv コスト、[S 2-9] BP (マジックは空)
    symbols: List[Symbol],      // [S 2-10] シンボル (個数ぶん並べる)
    colors: List[Color],        // [S 2-11] 属性
    flavor: str,                // [S 2-15] フレーバーテキスト
    summonCondition: str,       // [E page10] アルティメットの召喚条件 (無ければ空)
    braveConditions: List[str], // [E page09] ブレイヴの合体条件 (異魔神ブレイヴは右合体・左合体の 2 つ)
    braveBp: int                // [E page09] ブレイヴの BP＋ (無ければ 0)
  }

  // カード 1 枚に記されている情報
  type Card = {
    number: str,                // [S 2-12] カードナンバー
    block: BlockIcon,           // [S 2-13] ブロックアイコン
    blockColor: str,            // [S 2-13-1-5] ブロックアイコンの色
    workIcon: str,              // [S 2-14] 作品アイコン (無ければ空)
    rarity: Rarity,             // [S 2-16-1-1] レアリティ
    copyright: str,             // [S 2-16-1-2] 著作権表記
    illustrator: str,           // [S 2-16-1-3] イラストレーター
    designer: str,              // [S 2-16-1-3] コンセプトデザイナー
    face: Face,                 // 表面。転醒カードでは A 面
    back: List[Face]            // [E page12] 転醒カードの B 面 (無ければ空)
  }

  // 何も書かれていない状態。カードごとのファイルではこれに上書きして書く
  pure val blankFace: Face = {
    name: "", nameId: 0, cost: 0, reductions: [], illustration: "", cardType: Spirit, contract: false, token: false,
    families: [], effects: [], commons: [], levels: [], symbols: [], colors: [], flavor: "",
    summonCondition: "", braveConditions: [], braveBp: 0
  }

  pure val blankCard: Card = {
    number: "", block: NoBlock, blockColor: "", workIcon: "", rarity: RarityC, copyright: "", illustrator: "",
    designer: "", face: blankFace, back: []
  }

  pure val blankEffect: Effect = {
    levels: [], kind: Continuous, timings: [], keywords: [], limit: NoLimit, shinkaiho: false, cost: "", text: ""
  }

  // ================= フィールドに置かれたカードと、領域 =================

  // [S 5-5] カードの表示形式: 回復状態 / 疲労状態 / 重疲労状態
  type Display = Refreshed | Exhausted | DeepExhausted

  // フィールドのカード 1 枚と、その上のコア
  type FieldCard = {
    card: Card,
    cores: int,                 // 上に置かれたコアの数 (ソウルコアを除く)
    soul: bool,                 // ソウルコアが置かれているか [S 5-7]
    display: Display,
    faceUp: bool,               // 表向きか [S 4-5-2]
    backSide: bool,             // [E page12] 転醒カードが B 面か
    braves: List[Card]          // [E page09] 合体しているブレイヴ
  }

  // [S 4-1-1] 領域。 [E page15] バーストエリア・カウントエリア・手元
  type Area =
    | DeckArea | HandArea | TrashArea | FieldArea | ReserveArea | LifeArea | VoidArea | RemovedArea
    | BurstArea | CountArea | OpenArea

  // ================= 情報から決まる値 =================

  pure def mapList(l: List[a], f: a => b): List[b] = l.foldl([], (acc, x) => acc.append(f(x)))

  pure def flatList(l: List[a], f: a => List[b]): List[b] = l.foldl([], (acc, x) => acc.concat(f(x)))

  pure def hasShinkaiho(f: Face): bool =
    f.commons.foldl(false, (found, c) => match c { | Shinkaiho => true | _ => found })

  pure def bpNumber(b: BpValue): int = match b { | Bp(n) => n | NoBp => 0 }

  // [S 2-13-1-2-1] ブロックアイコンが英字のカードは「スタンダード」で使える
  pure def usableInStandard(c: Card): bool = match c.block { | BlockLetter(_) => true | _ => false }

  // [S 2-1-4] デッキ構築で同じカードとして数える名前 (同名カード識別番号が違えば別)
  pure def deckName(f: Face): (str, int) = (f.name, f.nameId)

  // [S 2-8-3] Lv コスト以上のコアが置かれている Lv のうち最大 (どれも満たさなければ 0)。
  // [S 12-2-1-1-2] 《真界放》を持つカードはソウルコアが置かれていれば Lv2
  pure def levelOf(f: Face, cores: int, soul: bool): int = {
    val total = cores + (if (soul) 1 else 0)
    val byCores = f.levels.foldl(0, (best, l) => if (l.cost <= total and l.lv > best) l.lv else best)
    val hasLv2 = f.levels.select(l => l.lv == 2).length() > 0
    if (soul and byCores < 2 and hasLv2 and hasShinkaiho(f)) 2 else byCores
  }

  // [S 2-8-4] その Lv の BP (無ければ 0)
  pure def bpAt(f: Face, lv: int): int = f.levels.foldl(0, (b, l) => if (l.lv == lv) bpNumber(l.bp) else b)

  // [E page12] フィールドの転醒カードが表にしている面
  pure def shownFace(o: FieldCard): Face = if (o.backSide and o.card.back.length() > 0) o.card.back[0] else o.card.face

  pure def coreCount(o: FieldCard): int = o.cores + (if (o.soul) 1 else 0)

  pure def fieldLevel(o: FieldCard): int = levelOf(shownFace(o), o.cores, o.soul)

  // [E page09] 合体しているブレイヴの BP＋ を加えた BP
  pure def fieldBp(o: FieldCard): int =
    bpAt(shownFace(o), fieldLevel(o)) + o.braves.foldl(0, (a, b) => a + b.face.braveBp)

  // [E page09] 合体しているブレイヴのコストを加えたコスト
  pure def fieldCost(o: FieldCard): int = shownFace(o).cost + o.braves.foldl(0, (a, b) => a + b.face.cost)

  pure def hasTiming(e: Effect, t: Timing): bool = e.timings.select(x => x == t).length() > 0

  // その Lv で発揮する効果 [S 2-8-2]。lv が 0 以下なら全部
  pure def effectsAt(f: Face, lv: int): List[Effect] =
    f.effects.select(e => lv <= 0 or e.levels.length() == 0 or e.levels.select(x => x == lv).length() > 0)

  // フィールドのカードが持つ効果。 [E page09] 合体しているブレイヴの【合体中】の効果を含む
  pure def fieldEffects(o: FieldCard): List[Effect] =
    effectsAt(shownFace(o), fieldLevel(o))
      .concat(flatList(o.braves, b => b.face.effects.select(e => hasTiming(e, WhileBraved))))

  // ================= 評価値の入力 (Token) への変換 =================

  // カード 1 枚ぶんの入力。zone は置き場の番号 (ルール側で決める)
  //   cats: [カード種類, 表示形式, カードの種類の番号]
  //   sets: [属性, シンボル, 軽減シンボル, 系統, 効果の印, キーワード効果, その他の印]  (同じ番号を個数ぶん並べる)
  //   nums: 下の NUM_COUNT 個
  type Token = { zone: int, cats: List[int], sets: List[List[int]], nums: List[int] }

  // 番号を割り当てるための一覧
  //   kinds: カードの種類の番号の個数。0 は「不明」(裏向きなど) に使い、実際のカードは 1 から
  //   families / keywords: 系統とキーワード効果の名前の一覧。一覧に無い名前は番号 0
  type Vocab = { kinds: int, families: List[str], keywords: List[str] }

  pure val MAX_LV = 5
  pure val TYPE_COUNT = 6
  pure val DISPLAY_COUNT = 4
  pure val COLOR_COUNT = 6
  pure val SYMBOL_COUNT = 21
  pure val REDUCTION_COUNT = 9
  pure val EFFECT_TAG_COUNT = 23
  pure val FLAG_COUNT = 4
  // nums: [コスト, 軽減シンボルの数, シンボルの数, 系統の数, 効果の数, BP＋,
  //        Lv1〜Lv5 の (あるか, Lv コスト, BP) × 5,
  //        上のコアの数, ソウルコア, 現在の Lv, 現在の BP, 合体しているブレイヴの数, 表向きか]
  pure val NUM_COUNT = 27

  pure def tokenShape(v: Vocab): { cats: List[int], sets: List[int], nums: int } = {
    cats: [TYPE_COUNT, DISPLAY_COUNT, v.kinds],
    sets: [COLOR_COUNT, SYMBOL_COUNT, REDUCTION_COUNT, v.families.length() + 1, EFFECT_TAG_COUNT,
           v.keywords.length() + 1, FLAG_COUNT],
    nums: NUM_COUNT
  }

  // 一覧での位置 + 1 (一覧に無ければ 0)
  pure def indexIn(names: List[str], x: str): int =
    range(0, names.length()).foldl(0, (found, i) => if (found == 0 and names[i] == x) i + 1 else found)

  pure def colorIndex(c: Color): int =
    match c { | Red => 0 | Purple => 1 | Green => 2 | White => 3 | Yellow => 4 | Blue => 5 }

  pure def typeIndex(t: CardType): int =
    match t { | Spirit => 0 | Ultimate => 1 | Brave => 2 | Nexus => 3 | Magic => 4 | OtherType(_) => 5 }

  // 0 はフィールド以外
  pure def displayIndex(d: Display): int = match d { | Refreshed => 1 | Exhausted => 2 | DeepExhausted => 3 }

  // 0〜5 色のシンボル / 6〜11 EX / 12〜17 色を持つ神 / 18 神 / 19 究極 / 20 その他
  pure def symbolIndex(s: Symbol): int = match s {
    | Sym(c) => colorIndex(c)
    | ExSym(c) => 6 + colorIndex(c)
    | GodSymOf(c) => 12 + colorIndex(c)
    | GodSym => 18
    | UltimateSym => 19
    | OtherSym(_) => 20
  }

  // 0〜5 色 / 6 神 / 7 究極 / 8 その他
  pure def reductionIndex(r: Reduction): int = match r {
    | Reduce(c) => colorIndex(c)
    | ReduceGod => 6
    | ReduceUltimate => 7
    | ReduceOther(_) => 8
  }

  // 効果の印: 0〜4 分類 / 5〜17 発揮する時 / 18 ターン1回 / 19 重複不可 / 20 ソウルマジック / 21 継召 / 22 真界放効果
  pure def kindTag(k: EffectKind): int =
    match k { | Continuous => 0 | Triggered => 1 | Activated => 2 | Declared => 3 | Replacement => 4 }

  pure def timingTag(t: Timing): int = match t {
    | MainTiming => 5
    | FlashTiming => 6
    | OnSummon => 7
    | OnAttack => 8
    | WhileAttacking => 9
    | OnBlock => 10
    | WhileBlocking => 11
    | OnDeploy => 12
    | OnDestroyed => 13
    | OnDestroyedByOpponent => 14
    | BurstTiming => 15
    | WhileBraved => 16
    | OtherTiming(_) => 17
  }

  pure def limitTags(l: Limit): List[int] =
    match l { | NoLimit => [] | OncePerTurn => [18] | NoDuplicate => [19] | NoDuplicateOncePerTurn => [18, 19] }

  pure def commonTags(c: Common): List[int] =
    match c { | SoulMagic(_) => [20] | Keisho => [21] | _ => [] }

  pure def effectTags(e: Effect): List[int] =
    [kindTag(e.kind)].concat(mapList(e.timings, timingTag)).concat(limitTags(e.limit))
      .concat(if (e.shinkaiho) [22] else [])

  // その他の印: 0 契約 / 1 トークン / 2 転醒カード / 3 《真界放》
  pure def flagList(f: Face, twoFaced: bool): List[int] =
    (if (f.contract) [0] else []).concat(if (f.token) [1] else []).concat(if (twoFaced) [2] else [])
      .concat(if (hasShinkaiho(f)) [3] else [])

  pure def levelNums(f: Face): List[int] =
    range(1, MAX_LV + 1).foldl([], (acc, lv) => {
      val found = f.levels.select(l => l.lv == lv)
      if (found.length() == 0) acc.concat([0, 0, 0]) else acc.concat([1, found[0].cost, bpNumber(found[0].bp)])
    })

  pure def faceSets(
    f: Face, effects: List[Effect], colors: List[Color], symbols: List[Symbol], v: Vocab, twoFaced: bool
  ): List[List[int]] = [
    mapList(colors, colorIndex),
    mapList(symbols, symbolIndex),
    mapList(f.reductions, reductionIndex),
    mapList(f.families, x => indexIn(v.families, x)),
    flatList(effects, effectTags).concat(flatList(f.commons, commonTags)),
    flatList(effects, e => mapList(e.keywords, k => indexIn(v.keywords, k.name))),
    flagList(f, twoFaced)
  ]

  // フィールド以外にあるカード。 [E page12] 転醒カードは A 面として扱う
  pure def cardToken(zone: int, kind: int, c: Card, v: Vocab): Token = {
    val f = c.face
    {
      zone: zone,
      cats: [typeIndex(f.cardType), 0, kind],
      sets: faceSets(f, f.effects, f.colors, f.symbols, v, c.back.length() > 0),
      nums: [f.cost, f.reductions.length(), f.symbols.length(), f.families.length(), f.effects.length(), f.braveBp]
        .concat(levelNums(f)).concat([0, 0, 0, 0, 0, 1])
    }
  }

  // フィールドのカード。 [E page09] 合体しているブレイヴの属性・シンボル・【合体中】の効果・コスト・BP＋ を加える
  pure def fieldToken(zone: int, kind: int, o: FieldCard, v: Vocab): Token = {
    val f = shownFace(o)
    val effects = fieldEffects(o)
    val colors = f.colors.concat(flatList(o.braves, b => b.face.colors))
    val symbols = f.symbols.concat(flatList(o.braves, b => b.face.symbols))
    {
      zone: zone,
      cats: [typeIndex(f.cardType), displayIndex(o.display), kind],
      sets: faceSets(f, effects, colors, symbols, v, o.card.back.length() > 0),
      nums: [fieldCost(o), f.reductions.length(), symbols.length(), f.families.length(), effects.length(), f.braveBp]
        .concat(levelNums(f))
        .concat([o.cores, if (o.soul) 1 else 0, fieldLevel(o), fieldBp(o), o.braves.length(), if (o.faceUp) 1 else 0])
    }
  }

  // 内容が見えないカード (裏向きなど)
  pure def hiddenToken(zone: int): Token = {
    zone: zone,
    cats: [typeIndex(OtherType("")), 0, 0],
    sets: [[], [], [], [], [], [], []],
    nums: range(0, NUM_COUNT).foldl([], (acc, _) => acc.append(0))
  }

  // Token が tokenShape(v) の大きさに収まっているか
  pure def tokenFits(t: Token, v: Vocab): bool = {
    val shape = tokenShape(v)
    and {
      t.cats.length() == shape.cats.length(),
      range(0, shape.cats.length()).foldl(true, (ok, i) => ok and t.cats[i] >= 0 and t.cats[i] < shape.cats[i]),
      t.sets.length() == shape.sets.length(),
      range(0, shape.sets.length()).foldl(true, (ok, i) =>
        ok and t.sets[i].foldl(true, (ok2, x) => ok2 and x >= 0 and x < shape.sets[i])),
      t.nums.length() == shape.nums,
    }
  }
}
