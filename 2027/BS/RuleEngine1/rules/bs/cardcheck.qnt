// 🤖 AI 生成: bscard (card.qnt) の確認用。架空の例 (実在のカードではない) で全項目を使い、値と Token を確かめる
// 進め方は tests/conformance.qnt と同じ (公式の評価器のトレースとサーバー側の評価器の突き合わせに使う)
module cardcheck {
  import bscard.* from "./card"

  pure val vocab: Vocab = {
    kinds: 10,
    families: ["例の系統A", "例の系統B", "異魔神", "創界神"],
    keywords: ["例示", "神託", "煌臨"]
  }

  // ---- 架空のカード ----
  pure val exSpirit: Card = {
    ...blankCard,
    number: "EX00-001", block: BlockLetter("A"), blockColor: "白", rarity: RarityR,
    copyright: "(例)", illustrator: "例の絵師", designer: "例の設計者",
    face: {
      ...blankFace,
      name: "例のスピリット", nameId: 2, cost: 3, reductions: [Reduce(Red), Reduce(Red)],
      illustration: "images/ex001.png", cardType: Spirit, families: ["例の系統A", "例の系統B"],
      effects: [
        { ...blankEffect, levels: [1, 2], kind: Triggered, timings: [OnSummon], text: "例の文章 1" },
        { ...blankEffect, levels: [2], kind: Triggered, timings: [OnAttack], limit: OncePerTurn,
          keywords: [{ name: "例示", param: "1" }], shinkaiho: true, text: "例の文章 2" }
      ],
      commons: [Shinkaiho],
      levels: [{ lv: 1, cost: 1, bp: Bp(3000) }, { lv: 2, cost: 3, bp: Bp(5000) }],
      symbols: [Sym(Red)], colors: [Red], flavor: "例の一文"
    }
  }

  pure val exNexus: Card = {
    ...blankCard,
    number: "EX00-002", block: BlockLetter("A"), rarity: RarityC, workIcon: "例の作品",
    face: {
      ...blankFace,
      name: "例のネクサス", cost: 4, reductions: [Reduce(Purple), Reduce(White)], cardType: Nexus,
      effects: [
        { ...blankEffect, levels: [1, 2], kind: Triggered, timings: [OnDeploy], limit: NoDuplicate, text: "例の文章 3" },
        { ...blankEffect, levels: [2], kind: Continuous, text: "例の文章 4" },
        { ...blankEffect, levels: [1, 2], kind: Triggered, timings: [OnDestroyedByOpponent, OnDestroyed],
          limit: NoDuplicateOncePerTurn, text: "例の文章 5" }
      ],
      levels: [{ lv: 1, cost: 0, bp: NoBp }, { lv: 2, cost: 2, bp: NoBp }],
      symbols: [Sym(Purple), Sym(White)], colors: [Purple, White]
    }
  }

  pure val exMagic: Card = {
    ...blankCard,
    number: "EX00-003", block: BlockLetter("B"), rarity: RarityM,
    face: {
      ...blankFace,
      name: "例のマジック", cost: 5, reductions: [Reduce(Blue), Reduce(Blue), Reduce(Green)], cardType: Magic,
      effects: [
        { ...blankEffect, kind: Declared, timings: [MainTiming], text: "例の文章 6" },
        { ...blankEffect, kind: Declared, timings: [FlashTiming], text: "例の文章 7" },
        { ...blankEffect, kind: Replacement, text: "例の文章 8" }
      ],
      commons: [SoulMagic([Sym(Blue)]), Keisho],
      symbols: [ExSym(Blue)], colors: [Blue]
    }
  }

  pure val exUltimate: Card = {
    ...blankCard,
    number: "EX00-004", block: BlockNumber(5), rarity: RarityXX,
    face: {
      ...blankFace,
      name: "例のアルティメット", cost: 6, reductions: [ReduceUltimate, Reduce(Yellow), ReduceGod, ReduceOther("例")],
      cardType: Ultimate, families: ["例の系統A", "一覧に無い系統"],
      effects: [
        { ...blankEffect, levels: [3, 4, 5], kind: Activated, timings: [WhileAttacking, FlashTiming],
          cost: "例の支払い", text: "例の文章 9" },
        { ...blankEffect, levels: [5], kind: Triggered, timings: [OnBlock, WhileBlocking, OtherTiming("例の時")],
          keywords: [{ name: "煌臨", param: "例の条件" }, { name: "一覧に無いキーワード", param: "" }],
          text: "例の文章 10" }
      ],
      levels: [{ lv: 3, cost: 1, bp: Bp(10000) }, { lv: 4, cost: 3, bp: Bp(13000) }, { lv: 5, cost: 5, bp: Bp(16000) }],
      symbols: [UltimateSym], colors: [Yellow], summonCondition: "例の召喚条件"
    }
  }

  pure val exBrave: Card = {
    ...blankCard,
    number: "EX00-005", block: BlockNumber(3), rarity: RarityX,
    face: {
      ...blankFace,
      name: "例のブレイヴ", cost: 2, reductions: [Reduce(Green)], cardType: Brave, families: ["異魔神"],
      effects: [
        { ...blankEffect, levels: [1], kind: Continuous, text: "例の文章 11" },
        { ...blankEffect, kind: Continuous, timings: [WhileBraved], text: "例の文章 12" }
      ],
      levels: [{ lv: 1, cost: 1, bp: Bp(2000) }],
      symbols: [Sym(Green)], colors: [Green], braveConditions: ["例の右合体の条件", "例の左合体の条件"], braveBp: 3000
    }
  }

  // 契約・転醒・トークンと、その他の扱いになる値をまとめて使う
  pure val exSpecial: Card = {
    ...blankCard,
    number: "EX00-006", block: NoBlock, rarity: OtherRarity("例のレアリティ"),
    face: {
      ...blankFace,
      name: "例の特殊なネクサス", cost: 3, reductions: [ReduceGod], cardType: Nexus, contract: true,
      families: ["創界神"],
      effects: [
        { ...blankEffect, kind: Triggered, timings: [BurstTiming], text: "例の文章 13" },
        { ...blankEffect, levels: [1, 2], kind: Triggered, keywords: [{ name: "神託", param: "例の対象" }], text: "例の文章 14" }
      ],
      commons: [OtherCommon("例の共通効果")],
      levels: [{ lv: 1, cost: 0, bp: NoBp }, { lv: 2, cost: 4, bp: NoBp }],
      symbols: [GodSymOf(Yellow), GodSym, OtherSym("例")], colors: [Yellow]
    },
    back: [{
      ...blankFace,
      name: "例の特殊なスピリット", cost: 7, cardType: OtherType("例の種類"), token: true,
      effects: [{ ...blankEffect, levels: [1], kind: Continuous, text: "例の文章 15" }],
      commons: [Shinkaiho],
      levels: [{ lv: 1, cost: 1, bp: Bp(7000) }, { lv: 2, cost: 6, bp: Bp(12000) }],
      symbols: [Sym(Yellow), Sym(Yellow)], colors: [Yellow, Red]
    }]
  }

  pure val cards: List[Card] = [exSpirit, exNexus, exMagic, exUltimate, exBrave, exSpecial]

  pure def onField(c: Card, cores: int, soul: bool, d: Display): FieldCard =
    { card: c, cores: cores, soul: soul, display: d, faceUp: true, backSide: false, braves: [] }

  // ---- フィールドに置いた例 ----
  pure val objects: List[FieldCard] = [
    onField(exSpirit, 0, false, Refreshed),          // コア不足: Lv 0
    onField(exSpirit, 1, false, Exhausted),          // Lv1
    onField(exSpirit, 0, true, Refreshed),           // 《真界放》: ソウルコアで Lv2
    onField(exSpirit, 2, true, DeepExhausted),       // コア 3 個で Lv2
    onField(exNexus, 0, false, Refreshed),           // ネクサスは Lv1 コスト 0
    onField(exNexus, 1, true, Refreshed),            // コア 2 個で Lv2
    onField(exUltimate, 0, false, Refreshed),        // Lv 0
    onField(exUltimate, 2, false, Refreshed),        // Lv3
    onField(exUltimate, 4, true, Exhausted),         // Lv5
    onField(exBrave, 1, false, Refreshed),
    { ...onField(exSpirit, 3, false, Refreshed), braves: [exBrave] },
    { ...onField(exUltimate, 3, false, Refreshed), braves: [exBrave, exBrave] },
    onField(exSpecial, 4, false, Refreshed),
    { ...onField(exSpecial, 0, true, Refreshed), backSide: true },
    { ...onField(exSpecial, 5, true, Exhausted), backSide: true, faceUp: false }
  ]

  // ---- 突き合わせ用の進行 ----
  type State = int
  pure val COUNT = objects.length()
  pure def initial(seed: int): State = seed % COUNT
  pure def choices(s: State): List[int] = if (s < 2 * COUNT) [1] else []
  pure def nextState(s: State, c: int): State = s + c
  pure def actor(s: State): int = if (s < 2 * COUNT) 0 else -1
  pure def winner(s: State): int = -1

  type Obs = {
    field: Token, hand: Token, hidden: Token,
    level: int, bp: int, cost: int, cores: int, effects: int,
    standard: bool, deckName: (str, int), shape: { cats: List[int], sets: List[int], nums: int }
  }

  pure def observe(s: State): Obs = {
    val o = objects[s % COUNT]
    val c = cards[s % cards.length()]
    {
      field: fieldToken(0, 1 + s % 9, o, vocab),
      hand: cardToken(2, 1 + s % 9, c, vocab),
      hidden: hiddenToken(1),
      level: fieldLevel(o), bp: fieldBp(o), cost: fieldCost(o), cores: coreCount(o), effects: fieldEffects(o).length(),
      standard: usableInStandard(c), deckName: deckName(c.face), shape: tokenShape(vocab)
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

  // 例で確かめる値 (根拠は card.qnt の各定義の注記)
  val inv = and {
    // Lv と BP
    fieldLevel(objects[0]) == 0,
    fieldLevel(objects[1]) == 1, fieldBp(objects[1]) == 3000,
    fieldLevel(objects[2]) == 2, fieldBp(objects[2]) == 5000,
    fieldLevel(objects[3]) == 2,
    fieldLevel(objects[4]) == 1, fieldBp(objects[4]) == 0,
    fieldLevel(objects[5]) == 2,
    fieldLevel(objects[6]) == 0,
    fieldLevel(objects[7]) == 3, fieldBp(objects[7]) == 10000,
    fieldLevel(objects[8]) == 5, fieldBp(objects[8]) == 16000,
    // 合体: BP＋ とコストの加算、【合体中】の効果の追加
    fieldBp(objects[10]) == 5000 + 3000, fieldCost(objects[10]) == 3 + 2,
    fieldEffects(objects[10]).length() == 2 + 1,
    fieldBp(objects[11]) == 13000 + 6000, fieldCost(objects[11]) == 6 + 4,
    // 転醒: B 面を表にしている時はその面の情報
    fieldLevel(objects[13]) == 2, fieldBp(objects[13]) == 12000, fieldCost(objects[13]) == 7,
    // 使えるフォーマット
    usableInStandard(exSpirit), not(usableInStandard(exUltimate)), not(usableInStandard(exSpecial)),
    // Token の大きさ
    objects.foldl(true, (ok, o) => ok and tokenFits(fieldToken(0, 1, o, vocab), vocab)),
    cards.foldl(true, (ok, c) => ok and tokenFits(cardToken(2, 1, c, vocab), vocab)),
    tokenFits(hiddenToken(1), vocab),
    // 番号の割り当て
    fieldToken(0, 1, objects[1], vocab).cats == [0, 2, 1],
    fieldToken(0, 1, objects[1], vocab).sets[3] == [1, 2],
    cardToken(2, 4, exUltimate, vocab).sets[3] == [1, 0],
    cardToken(2, 4, exUltimate, vocab).sets[2] == [7, 4, 6, 8],
    cardToken(2, 6, exSpecial, vocab).sets[1] == [16, 18, 20],
    cardToken(2, 6, exSpecial, vocab).sets[6] == [0, 2],
    cardToken(2, 3, exMagic, vocab).sets[4] == [3, 5, 3, 6, 4, 20, 21],
  }
}
