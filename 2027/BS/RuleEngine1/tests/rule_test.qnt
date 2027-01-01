// 🤖 AI 生成: 進行 (rules/rule.qnt) の場面ごとの確認。手で作った局面で選択肢を選び、結果を期待の値と比べる
// 期待の値の出典: [bs] ../bs.md の STANDARD rule、[U] ユーザーの指示 (同一局面)、[S] 公式 スタンダード 総合ルール Ver.1.1、[SM] 公式 ルールマニュアル [スタンダード]、
// [L] 公式カードリストの各カードのページの効果の文と Q&A (rules/rule.qnt の先頭の注記と同じ)
// 実行: mise run bscheck (その中の quint test tests\rule_test.qnt --main ruleTest --max-samples 1)
// 手で作る局面は、確かめたい所だけを置いたもの (デッキの中身と手札・フィールドのカードの重なりなどは合わせていない)
module ruleTest {
  import bscard.* from "../rules/bs/card"
  import deck.* from "../rules/bs/deck"
  import rule.* from "../rules/rule"

  // ---- 局面を作る部品 ----
  // 名前からカードの種類の番号 (無ければ 0)
  pure def tKind(name: str): int =
    range(0, entries.length()).foldl(0, (a, k) => if (entries[k].card.face.name == name) k + 1 else a)

  // デッキの 15 種 (値は cardFactsTest が確かめる)
  pure val K_RARAIA = tKind("ラライア")                // スピリット コスト 0 軽減なし  Lv1 コア 1 BP1000 / Lv2 コア 3 BP2000 《真界放》
  pure val K_ROP = tKind("ロップ＝ヤーラ")             // スピリット コスト 2 軽減 赤 1  Lv1 コア 1 BP2000 / Lv2 コア 2 BP3000  EX
  pure val K_SCUD = tKind("スカッドビースト")          // スピリット コスト 3 軽減 赤 2  Lv1 コア 1 BP4000 / Lv2 コア 2 BP6000  EX
  pure val K_FAL = tKind("ファルテックス")             // スピリット コスト 3 軽減 赤 2  Lv1 コア 1 BP3000 / Lv2 コア 3 BP4000 《真界放》 EX
  pure val K_RITE = tKind("真紅の刀華リテニア")        // スピリット コスト 6 軽減 赤 2  Lv1 コア 1 BP6000 / Lv2 コア 3 BP8000 《継召》《真界放》
  pure val K_VAL = tKind("轟風ヴァルディガイヤー")     // スピリット コスト 7 軽減 赤 4  Lv1 コア 1 BP7000 / Lv2 コア 4 BP10000 《継召》《真界放》
  pure val K_ZEKU = tKind("煉凰ゼクーガ")              // スピリット コスト 7 軽減 赤 4  Lv1 コア 1 BP8000 / Lv2 コア 5 BP11000 《継召》《真界放》
  pure val K_LEON = tKind("獅龍王レオン・ハウル")      // スピリット コスト 8 軽減 赤 3  Lv1 コア 1 BP7000 / Lv2 コア 5 BP10000 《継召》《真界放》
  pure val K_RIPPER = tKind("ラピッドリッパー")        // マジック   コスト 3 軽減 緑 1  [フラッシュ] 《ソウルマジック：緑》 EX (緑)
  pure val K_CLAW = tKind("ブレイククロー")            // マジック   コスト 3 軽減 赤 2  [メイン] [フラッシュ] EX
  pure val K_ARROW = tKind("ハートアロー")             // マジック   コスト 3 軽減 赤 2  [メイン] [フラッシュ] EX
  pure val K_BLAZE = tKind("ブレイズドロー")           // マジック   コスト 4 軽減 赤 2  [メイン] [フラッシュ] 《継召》
  pure val K_GATE = tKind("ゲートオープン、界放")      // マジック   コスト 4 軽減 赤 2  [メイン] [フラッシュ]
  pure val K_STORM = tKind("フレイムストーム")         // マジック   コスト 6 軽減 赤 2  [フラッシュ] 《ソウルマジック：赤》
  pure val K_HURR = tKind("フレイムハリケーン")        // マジック   コスト 6 軽減 赤 3  [フラッシュ] 《ソウルマジック：赤》 EX

  // 席 seat のデッキにある、種類 kind の i 枚目 (0 始まり)
  pure def tCard(seat: int, kind: int, i: int): DeckCard = deckCards(seat).select(c => c.kind == kind)[i]

  pure def tUnit(seat: int, kind: int, i: int, cores: int, soul: bool, tired: bool): Unit =
    { card: tCard(seat, kind, i), cores: cores, soul: soul, tired: tired }

  // 続いている効果: マジック c の「このターン中、それをBP+Nする」(n は N、u は指定したスピリット)
  pure def tLasting(c: DeckCard, u: Unit, n: int): Lasting = { card: c, unit: u.card.id, bp: n }

  // 手札・フィールド・トラッシュ・コアが空の席 (ライフ 5、デッキ 40 枚)
  pure def tBoard(seat: int): Board = {
    deck: deckCards(seat), hand: [], field: [], trush: [], removed: [],
    life: LIFE, coreReserve: 0, coreReserveSoul: false, coreTrash: 0, coreTrashSoul: false, effects: [], fromVoid: 0,
    fresh: 0, lifeLost: false, awake: false, zeku: false
  }

  // 席 0 (P1) が先攻で、席 0 のターン 3。位置が steps の局面 (マリガンは終わっている)
  pure def tGame(steps: int, p0: Board, p1: Board): Game = {
    ...initial(1), board: [p0, p1], first: 0, player: 0, turn: 3, steps: steps, ask: A_NONE, askSeat: -1, notes: []
  }

  // マジックを使う選択肢 (eff は 0 [メイン] / 1 [フラッシュ])。tSoul は《ソウルマジック》で支払う使い方
  pure def tUse(id: int, eff: int): Choice = Use({ id: id, eff: eff, soul: false })
  pure def tSoul(id: int, eff: int): Choice = Use({ id: id, eff: eff, soul: true })

  // 選択肢ごとの、同一局面の印 (choices の順)
  pure def tRepeats(s: Game): List[bool] = choices(s).foldl([], (acc, c) => acc.append(repeated(nextState(s, c))))

  // 評価値の入力のうち、置き場 zone にあるカードの種類の番号の一覧 (伏せたカードは 0)
  pure def tKinds(e: Encoding, zone: int): List[int] =
    e.tokens.select(t => t.zone == zone).foldl([], (acc, t) => acc.append(t.cats[2]))

  // 評価値の入力の、置き場ごとのカードの種類の番号の一覧 (置き場 0 から順)
  pure def tZones(e: Encoding): List[List[int]] = range(0, ZONES).foldl([], (acc, z) => acc.append(tKinds(e, z)))

  // 画面の表示 v の、席 seat の側にある、名前が name の数値 (無ければ空)
  pure def tCounter(v: View, seat: int, name: str): List[int] =
    v.sides[seat].counters.select(c => c.name == name).foldl([], (acc, c) => acc.append(c.value))

  // 画面の表示 v の、席 seat の側の置き場 zone (名前) にあるカードの印の一覧 (カードごと)
  pure def tTags(v: View, seat: int, zone: str): List[List[str]] =
    v.sides[seat].zones.select(z => z.name == zone)[0].items.foldl([], (acc, x) => acc.append(x.tags))

  // 種類 kind のカードの、効果の文の一覧
  pure def tTexts(kind: int): List[str] = cardOf(kind).face.effects.foldl([], (acc, e) => acc.append(e.text))

  // 条件 f を満たす種類の番号の一覧
  pure def tKindsOf(f: CardInfo => bool): List[int] =
    range(1, entries.length() + 1).foldl([], (acc, k) => if (f(cardInfos[k - 1])) acc.append(k) else acc)

  // ---- カードの値と効果の文 (進行の処理と、下のテストの前提) ----
  run cardFactsTest = {
    val raraia = info(tCard(0, K_RARAIA, 0))
    val rop = info(tCard(0, K_ROP, 0))
    val scud = info(tCard(0, K_SCUD, 0))
    val claw = info(tCard(0, K_CLAW, 0))
    val ripper = info(tCard(0, K_RIPPER, 0))
    all {
      assert([K_RARAIA, K_ROP, K_SCUD, K_FAL, K_RITE, K_VAL, K_ZEKU, K_LEON, K_RIPPER, K_CLAW, K_ARROW, K_BLAZE, K_GATE, K_STORM, K_HURR]
        == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]),
      assert(raraia.spirit and raraia.cost == 0 and raraia.cutColors == [] and raraia.lv1 == 1 and raraia.symbols == 1),
      assert(rop.spirit and rop.cost == 2 and rop.cutColors.length() == 1 and rop.lv1 == 1 and rop.symbols == 1),
      assert(scud.spirit and scud.cost == 3 and scud.cutColors.length() == 2 and scud.lv1 == 1 and scud.symbols == 1),
      assert(claw.magic and claw.cost == 3 and claw.cutColors.length() == 2 and claw.lv1 == 0 and claw.hasFlash and claw.hasMain),
      assert(ripper.magic and ripper.cost == 3 and ripper.cutColors.length() == 1 and ripper.cutColors[0] != rop.cutColors[0]),
      assert(ripper.hasFlash and not(ripper.hasMain) and ripper.soulColors == ripper.cutColors and ripper.exColors == ripper.cutColors),
      // シンボルの色は軽減シンボルの色 (赤) と同じ
      assert(raraia.symColors == [rop.cutColors[0]] and scud.symColors == [rop.cutColors[0]]),
      assert(info(tCard(0, K_FAL, 0)).cost == 3 and info(tCard(0, K_FAL, 0)).cutColors.length() == 2),
      assert(info(tCard(0, K_RITE, 0)).cost == 6 and info(tCard(0, K_RITE, 0)).cutColors.length() == 2),
      assert(info(tCard(0, K_VAL, 0)).cost == 7 and info(tCard(0, K_VAL, 0)).cutColors.length() == 4),
      assert(info(tCard(0, K_ZEKU, 0)).cost == 7 and info(tCard(0, K_ZEKU, 0)).cutColors.length() == 4),
      assert(info(tCard(0, K_LEON, 0)).cost == 8 and info(tCard(0, K_LEON, 0)).cutColors.length() == 3),
      assert(info(tCard(0, K_BLAZE, 0)).cost == 4 and info(tCard(0, K_GATE, 0)).cost == 4),
      assert(info(tCard(0, K_STORM, 0)).cost == 6 and info(tCard(0, K_STORM, 0)).cutColors.length() == 2),
      assert(info(tCard(0, K_HURR, 0)).cost == 6 and info(tCard(0, K_HURR, 0)).cutColors.length() == 3),
      // スピリットはどれもシンボル 1 つ。EX シンボルを持つカードと、その数 (どれも 1 つ)
      assert(tKindsOf(k => k.spirit) == [1, 2, 3, 4, 5, 6, 7, 8] and tKindsOf(k => k.spirit and k.symbols != 1) == []),
      // ネクサスと、【レッドステラ】を持つスピリットは無い (あるのはハートアローだけ)。これらの場面は nexus_test.qnt
      assert(tKindsOf(k => k.nexus) == [] and tKindsOf(k => k.stella) == [K_ARROW]),
      assert(tKindsOf(k => k.exColors.length() > 0) == [K_ROP, K_SCUD, K_FAL, K_RIPPER, K_CLAW, K_ARROW, K_HURR]),
      assert(tKindsOf(k => k.exColors.length() > 1) == []),
      // 《継召》、《ソウルマジック》、[メイン]、[フラッシュ]、系統 紅雲/煉翼、属性 赤
      assert(tKindsOf(k => k.keisho) == [K_RITE, K_VAL, K_ZEKU, K_LEON, K_BLAZE]),
      assert(tKindsOf(k => k.soulColors.length() > 0) == [K_RIPPER, K_STORM, K_HURR]),
      assert(info(tCard(0, K_STORM, 0)).soulColors == [rop.cutColors[0]] and info(tCard(0, K_HURR, 0)).soulColors == [rop.cutColors[0]]),
      assert(tKindsOf(k => k.hasMain) == [K_CLAW, K_ARROW, K_BLAZE, K_GATE]),
      assert(tKindsOf(k => k.hasFlash) == [K_RIPPER, K_CLAW, K_ARROW, K_BLAZE, K_GATE, K_STORM, K_HURR]),
      assert(tKindsOf(k => k.kumoRen) == [K_RARAIA, K_ROP, K_SCUD, K_FAL, K_RITE, K_VAL, K_ZEKU, K_LEON, K_BLAZE, K_GATE, K_STORM]),
      assert(tKindsOf(k => not(k.red)) == [K_RIPPER]),
      // 効果の処理の番号
      assert(tKindsOf(k => k.fx == FX_NONE) == [K_ROP, K_SCUD]),
      assert(cardInfos.foldl([], (acc, k) => acc.append(k.fx))
        == [FX_RARAIA, FX_NONE, FX_NONE, FX_FALTEX, FX_RITENIA, FX_VALDI, FX_ZEKU, FX_LEON,
            FX_RIPPER, FX_CLAW, FX_ARROW, FX_BLAZE, FX_GATE, FX_STORM, FX_HURRICANE]),
      // 効果の文 (進行の処理は、この文のとおりに書いてある。データが変わったら処理も見直す)
      assert(tTexts(K_RARAIA) == ["（ソウルコア）が置かれていないこのスピリットはアタックできない。"]),
      assert(tTexts(K_ROP) == [] and tTexts(K_SCUD) == []),
      assert(tTexts(K_FAL) == ["このスピリットをBP+2000する。", "自分の手札が5枚以下なら、1枚ドローする。"]),
      assert(tTexts(K_RITE) == [
        "BP4000以下の相手のスピリット1体を指定する。それを破壊する。この継召で除外した系統：「紅雲」/「煉翼」を持つカードのEXシンボル1つにつき、指定するBPを+2000する。",
        "自分のトラッシュの（ソウルコア）以外のコア1個をこのスピリットに置ける。"]),
      assert(tTexts(K_VAL) == ["相手のスピリットすべては、可能ならブロックする。",
                               "BP5000以下の相手のスピリットにブロックされた時、このスピリットを回復させる。"]),
      assert(tTexts(K_ZEKU) == [
        "自分のフィールド/トラッシュの（ソウルコア）を、このスピリットに置ける。そうしたなら、このスピリットを回復させる。自身は【ソウル覚醒】をターンに1回しか使えない。",
        "バトル終了時、相手のライフのコア1個をリザーブに置く。自身は同じカード名のこの効果をターンに1回しか使えない。"]),
      assert(tTexts(K_LEON) == [
        "BP4000以下の自分と相手のスピリット合計5体を指定する。それらを破壊する。破壊したスピリット1体につき、1枚ドローする。",
        "このスピリットをBP+4000する。"]),
      assert(tTexts(K_RIPPER) == ["回復状態の相手のスピリット1体を、相手が指定する。それを疲労させる。"]),
      assert(tTexts(K_CLAW) == [
        "真界放していない相手のネクサス1つを指定する。それを破壊する。その後、疲労状態の自分の赤のスピリットがいるなら、自分のトラッシュの（ソウルコア）以外のコア1個をリザーブに置く。",
        "自分のスピリット1体を指定する。このターン中、それをBP+3000する。"]),
      assert(tTexts(K_ARROW) == [
        "疲労状態の【レッドステラ】を持つ自分のスピリットがいるなら、コスト4以下の相手のネクサス1つを指定する。それを破壊する。",
        "自分のスピリット1体を指定する。このターン中、それをBP+3000する。"]),
      assert(tTexts(K_BLAZE) == ["2枚ドローする。", "自分のスピリット1体を指定する。このターン中、それをBP+2000する。"]),
      assert(tTexts(K_GATE) == [
        "自分のデッキの上から4枚をオープンする。その中の継召を持つスピリットカード2枚までを手札に加える。残りは好きな順でデッキの下に戻す。",
        "自分のスピリット1体を指定する。このターン中、それをBP+2000する。"]),
      assert(tTexts(K_STORM) == [
        "BP合計7000まで相手のスピリット3体までを指定する。それらを破壊する。このターンに自分のライフが減っていたなら、かわりに指定するBPを合計10000までにする。"]),
      assert(tTexts(K_HURR) == [
        "BP7000以下の相手のスピリット1体を指定する。それを破壊する。このターンに自分のライフが減っていたなら、かわりに指定するBPを10000以下にする。"]),
    }
  }

  // ---- [bs] 初期状態: ライフのコア 5 個、リザーブのコア 4 個 (ソウルコア 1 個、普通コア 3 個)、デッキをシャッフル、4 枚ドロー。先攻後攻を乱数で決める ----
  // initial は、先攻がマリガンを選ぶ所で止まる
  pure def initialOk(seed: int): bool = {
    val s = initial(seed)
    val f = s.first
    and {
      s.steps == STEP_ASK, s.ask == A_MULLIGAN, s.askSeat == f, s.player == f, s.turn == 1, s.winner == -1, actor(s) == f,
      choices(s) == [Yes, No],
      s.board.foldl(true, (ok, p) => ok and p.hand.length() == 4 and p.deck.length() == DECK_SIZE - 4
        and p.life == 5 and p.coreReserve == 3 and p.coreReserveSoul and p.fromVoid == 0 and p.fresh == 0
        and p.field == [] and p.trush == [] and p.removed == [] and p.coreTrash == 0 and not(p.coreTrashSoul)),
      sameCards(s.board[0].hand.concat(s.board[0].deck), 0),
      sameCards(s.board[1].hand.concat(s.board[1].deck), 1),
    }
  }

  run initialTest = all {
    assert(DECK_SIZE == 40),
    assert(range(0, 20).foldl(true, (ok, seed) => ok and initialOk(seed))),
    // 先攻はどちらの席にもなる
    assert(range(0, 20).select(seed => initial(seed).first == 0).length() > 0),
    assert(range(0, 20).select(seed => initial(seed).first == 1).length() > 0),
    // 同じ seed からは同じ局面
    assert(initial(5) == initial(5)),
    // デッキの並びは seed で変わる
    assert(initial(5).board[0].deck != initial(6).board[0].deck),
    // 評価値の入力の大きさ
    assert(GLOBALS == 75 and encode(initial(5), 0).globals.length() == GLOBALS and encodeShape.zones == 13),
  }

  // ---- [bs] 先攻後攻の順でマリガン (再初期化)。任意で 1 度だけ [S 6-2-1-6]。手札すべてをデッキに戻して並べ替え、4 枚ドロー [S 6-2-1-7] ----
  run mulliganTest = {
    val s0 = initial(3)
    val f = s0.first
    val n1 = nextState(s0, No)
    val n2 = nextState(n1, No)
    val y1 = nextState(s0, Yes)
    val y2 = nextState(y1, Yes)
    all {
      assert(describe(s0, Yes) == { label: { text: "手札を引き直す", nums: [] }, item: -1 }),
      assert(describe(s0, No) == { label: { text: "手札を引き直さない", nums: [] }, item: -1 }),
      // 先攻が選んだら、後攻が選ぶ
      assert(n1.steps == STEP_ASK and n1.ask == A_MULLIGAN and n1.askSeat == 1 - f and actor(n1) == 1 - f and choices(n1) == [Yes, No]),
      // 引き直さない: 手札もデッキもそのまま
      assert(n1.board == s0.board),
      // 後攻が選び終えると、先攻のターン 1 のメインステップ (DRAW で 5 枚。ターン 1 に CORE は無い)
      assert(n2.steps == STEP_MAIN1 and n2.player == f and n2.turn == 1 and n2.ask == A_NONE and n2.askSeat == -1 and actor(n2) == f),
      assert(n2.board[f].hand.length() == 5 and n2.board[f].coreReserve == 3 and n2.board[f].fromVoid == 0),
      assert(n2.board[1 - f] == s0.board[1 - f]),
      // 引き直す: カードは 40 枚のまま、手札 4 枚。相手の内容は変わらない
      assert(y1.board[f].hand.length() == 4 and y1.board[f].deck.length() == DECK_SIZE - 4),
      assert(sameCards(y1.board[f].hand.concat(y1.board[f].deck), f)),
      assert(y1.board[f].deck != s0.board[f].deck),
      assert(y1.board[1 - f] == s0.board[1 - f] and y1.askSeat == 1 - f and y1.steps == STEP_ASK),
      assert(y2.board[1 - f].hand.length() == 4 and sameCards(y2.board[1 - f].hand.concat(y2.board[1 - f].deck), 1 - f)),
      assert(y2.steps == STEP_MAIN1 and y2.player == f and y2.board[f].hand.length() == 5),
      // 引き直しで手札が変わる seed がある
      assert(range(0, 10).select(seed =>
        nextState(initial(seed), Yes).board[initial(seed).first].hand != initial(seed).board[initial(seed).first].hand).length() > 0),
      // 選んだ結果として引いた手札は、その選択の評価値の入力では伏せる (種類の番号が 0)。引き直さなければ見えたまま
      assert(y1.board[f].fresh == 4 and tKinds(encode(y1, f), 0) == [0, 0, 0, 0]),
      assert(n1.board[f].fresh == 0 and tKinds(encode(n1, f), 0).select(k => k == 0) == []),
      // 画面 (自分の席から) には見える。相手の席からは裏向き
      assert(view(y1, f).sides[f].zones[1].items.foldl(true, (ok, x) => ok and x.face)),
      assert(view(y1, 1 - f).sides[f].zones[1].items.foldl(true, (ok, x) => ok and not(x.face))),
      // 次に自分が選ぶ時には、引いた手札は見えている
      assert(y2.board[f].fresh == 5 and nextState(y2, EndStep).board[f].fresh == 0),
    }
  }

  // ---- [bs] Steps: START → CORE → DRAW → MAIN → ATTACK → MAIN → END。ターン 1 は CORE・ATTACK・2 回目の MAIN が無い ([第1ターンを除く]) ----
  run turnFlowTest = {
    val s0 = nextState(nextState(initial(1), No), No)
    val f = s0.first
    val s1 = nextState(s0, EndStep)
    val s2 = nextState(s1, EndStep)
    val s3 = nextState(s2, EndStep)
    val s4 = nextState(s3, EndStep)
    all {
      assert(s0.steps == STEP_MAIN1 and s0.player == f and s0.turn == 1),
      // ターン 1: メインステップを終えると END。後攻のターン 2: CORE で +1 個、DRAW で +1 枚
      assert(s1.player == 1 - f and s1.turn == 2 and s1.steps == STEP_MAIN1),
      assert(s1.board[1 - f].coreReserve == 4 and s1.board[1 - f].fromVoid == 1),
      assert(s1.board[1 - f].hand.length() == 5 and s1.board[1 - f].deck.length() == DECK_SIZE - 5),
      assert(s1.board[f].coreReserve == 3 and s1.board[f].fromVoid == 0 and s1.board[f].hand.length() == 5),
      // ターン 2: メインステップを終える → ATTACK (アタックできるスピリットがいないので選ばずに進む) → 2 回目の MAIN
      assert(s2.player == 1 - f and s2.turn == 2 and s2.steps == STEP_MAIN2),
      // END → 先攻のターン 3 (ここで初めて先攻に CORE がある)
      assert(s3.player == f and s3.turn == 3 and s3.steps == STEP_MAIN1),
      assert(s3.board[f].coreReserve == 4 and s3.board[f].fromVoid == 1 and s3.board[f].hand.length() == 6),
      assert(s4.player == f and s4.turn == 3 and s4.steps == STEP_MAIN2),
    }
  }

  // ---- [bs] [第1ターンを除く] ATTACK / MAIN: ターン 1 は、アタックできるスピリットがいても MAIN の次が END ----
  run firstTurnTest = {
    val a = tUnit(0, K_SCUD, 0, 1, false, false)
    val s0 = { ...tGame(STEP_MAIN1, { ...tBoard(0), field: [a] }, tBoard(1)), turn: 1 }
    val s1 = nextState(s0, EndStep)
    // 同じ局面がターン 3 なら、アタックステップに進む
    val t1 = nextState({ ...s0, turn: 3 }, EndStep)
    all {
      // ターン 1 のメインステップでも、コアの移動は選べる (アタックは選べない)
      assert(choices(s0) == [MoveDown(a.card.id), EndStep]),
      assert(s1.player == 1 and s1.turn == 2 and s1.steps == STEP_MAIN1 and s1.board[1].life == 5 and s1.board[0].field == [a]),
      assert(t1.steps == STEP_ATTACK and t1.player == 0 and t1.turn == 3 and choices(t1) == [Attack(a.card.id), EndStep]),
    }
  }

  // アタックできるスピリットがいれば、メインステップの次はアタックステップ
  run toAttackStepTest = {
    val a = tUnit(0, K_SCUD, 0, 1, false, false)
    val s1 = nextState(tGame(STEP_MAIN1, { ...tBoard(0), field: [a] }, tBoard(1)), EndStep)
    val s2 = nextState(s1, EndStep)
    all {
      assert(s1.steps == STEP_ATTACK and actor(s1) == 0 and choices(s1) == [Attack(a.card.id), EndStep]),
      assert(s2.steps == STEP_MAIN2 and s2.player == 0),
    }
  }

  // ---- [bs] START: デッキが 0 枚ならば敗北 ----
  run deckOutTest = {
    val s1 = nextState(tGame(STEP_MAIN2, tBoard(0), { ...tBoard(1), deck: [] }), EndStep)
    all {
      assert(s1.steps == STEP_OVER and s1.winner == 0 and winner(s1) == 0 and s1.player == 1),
      assert(actor(s1) == -1 and choices(s1) == []),
    }
  }

  // ---- [bs] REFRESH: 全 UNIT を回復状態にする / トラッシュのコアをすべてリザーブに置く (ターンを進めている席のぶん [S 7-5-2]) ----
  // エンドステップ: 「このターン中」の効果が終わる [S 7-9-1-1]。ターンごとの記録も戻る
  run refreshTest = {
    val a = tUnit(0, K_SCUD, 0, 1, false, true)
    val b = tUnit(1, K_ROP, 0, 1, false, true)
    val s0 = tGame(STEP_MAIN2, { ...tBoard(0), field: [a], effects: [tLasting(tCard(0, K_CLAW, 0), a, 3000)],
                               coreTrash: 1, lifeLost: true, awake: true, zeku: true },
                    { ...tBoard(1), field: [b], effects: [tLasting(tCard(1, K_CLAW, 0), b, 3000)],
                      coreTrash: 2, coreTrashSoul: true, coreReserve: 1, lifeLost: true })
    val s1 = nextState(s0, EndStep)
    all {
      assert(s1.player == 1 and s1.turn == 4 and s1.steps == STEP_MAIN1),
      assert(s1.board[1].field == [{ ...b, tired: false }]),
      // リザーブ 1 + CORE の 1 個 + トラッシュのコア 2 個。ソウルコアもリザーブへ
      assert(s1.board[1].coreReserve == 4 and s1.board[1].coreReserveSoul and s1.board[1].coreTrash == 0 and not(s1.board[1].coreTrashSoul)),
      assert(s1.board[1].hand.length() == 1 and s1.board[1].deck.length() == DECK_SIZE - 1 and s1.board[1].fromVoid == 1),
      // ターンを進めていない席 (席 0) は回復しない。トラッシュのコアもそのまま
      assert(s1.board[0].field == [a] and s1.board[0].coreTrash == 1),
      // 「このターン中」の効果は、どちらの席のものも終わる
      assert(unitBp(s0, a) == 7000 and unitBp(s1, a) == 4000 and s1.board[0].effects == [] and s1.board[1].effects == []),
      assert(not(s1.board[0].lifeLost) and not(s1.board[0].awake) and not(s1.board[0].zeku) and not(s1.board[1].lifeLost)),
    }
  }

  // ---- [bs] 支払うコストはフィールドのシンボル数だけ軽減する (軽減シンボルの数まで、同じ色だけ [S 2-3-3、11-1-1-4-1]) ----
  run reductionTest = {
    val none = tBoard(0)
    val two = { ...tBoard(0), field: [tUnit(0, K_SCUD, 0, 1, false, false), tUnit(0, K_RARAIA, 0, 1, false, false)] }
    val five = {
      ...tBoard(0),
      field: [tUnit(0, K_SCUD, 0, 1, false, false), tUnit(0, K_SCUD, 1, 1, false, false), tUnit(0, K_SCUD, 2, 1, false, false),
              tUnit(0, K_RARAIA, 0, 1, false, false), tUnit(0, K_RARAIA, 1, 1, false, false)]
    }
    val ex2 = [tCard(0, K_ROP, 0), tCard(0, K_SCUD, 0)]
    all {
      // フィールドにシンボルなし: 軽減なし
      assert(costWith(none, tCard(0, K_FAL, 0), []) == 3 and costWith(none, tCard(0, K_VAL, 0), []) == 7),
      // 赤のシンボル 2 つ (EX シンボルも数える。疲労していても数える)
      assert(costWith(two, tCard(0, K_FAL, 0), []) == 1),       // 3 - 2
      assert(costWith(two, tCard(0, K_ROP, 0), []) == 1),       // 2 - 1 (軽減シンボルは 1 つ)
      assert(costWith(two, tCard(0, K_VAL, 0), []) == 5),       // 7 - 2 (シンボルは 2 つ)
      assert(costWith(two, tCard(0, K_RIPPER, 0), []) == 3),    // 軽減シンボルは緑。赤のシンボルでは減らない
      assert(costWith(two, tCard(0, K_RARAIA, 2), []) == 0),
      // 赤のシンボル 5 つ: 軽減シンボルの数まで
      assert(costWith(five, tCard(0, K_VAL, 0), []) == 3),      // 7 - 4
      assert(costWith(five, tCard(0, K_LEON, 0), []) == 5),     // 8 - 3
      assert(costWith(five, tCard(0, K_CLAW, 0), []) == 1),     // 3 - 2
      // 《継召》で除外したカードの EX シンボルも、フィールドのシンボルと同じように数える [S 12-2-1-3-1、SM page09]
      assert(costWith(none, tCard(0, K_VAL, 0), ex2) == 5),     // 7 - 2
      assert(costWith(two, tCard(0, K_VAL, 0), ex2) == 3),      // 7 - (2 + 2)
      assert(costWith(five, tCard(0, K_VAL, 0), ex2) == 3),     // 軽減シンボルは 4 つまで
      // 除外できるだけ除外した時のコスト (除外は軽減シンボルの数まで)。緑の EX シンボルは赤の軽減シンボルに使えない
      assert(bestCost({ ...none, trush: [tCard(0, K_ROP, 0), tCard(0, K_RIPPER, 0), tCard(0, K_SCUD, 0), tCard(0, K_CLAW, 0)] },
                      tCard(0, K_RITE, 0)) == 4),               // 6 - 2
      assert(bestCost({ ...none, trush: [tCard(0, K_RIPPER, 0)] }, tCard(0, K_RITE, 0)) == 6),
      // 《継召》を持たないカードは、トラッシュに EX シンボルのカードがあっても減らない
      assert(bestCost({ ...none, trush: ex2 }, tCard(0, K_FAL, 0)) == 3),
    }
  }

  // ---- [bs] MAIN: 配置。コストを支払い、Lv1 維持コア数以上を乗せる。コアはリザーブとフィールドから ----
  run summonTest = {
    val c = tCard(0, K_ROP, 0)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [c], coreReserve: 3, coreReserveSoul: true }, tBoard(1))
    val s1 = nextState(s0, Play(c.id))
    val s2 = nextState(s1, CoreReserve(2))
    val s3 = nextState(s2, CoreReserve(1))
    val s4 = nextState(s3, PutDone)
    val t2 = nextState(s1, SoulReserve)
    all {
      assert(choices(s0) == [Play(c.id), EndStep]),
      assert(describe(s0, Play(c.id)) == { label: { text: "召喚: {card} (支払うコスト {0})", nums: [2] }, item: c.id }),
      // コスト 2 の支払い。支払えるのは残りのコストまで (過剰に支払えない [S 11-1-1-5])
      assert(s1.steps == STEP_PAY and s1.payLeft == 2 and s1.pending == [c] and s1.user == 0 and actor(s1) == 0),
      assert(s1.board[0].hand == []),
      assert(choices(s1) == [CoreReserve(1), CoreReserve(2), SoulReserve]),
      // 支払ったコアはトラッシュへ
      assert(s2.steps == STEP_PLACE and s2.payLeft == 0 and s2.board[0].coreReserve == 1 and s2.board[0].coreTrash == 2),
      // 乗せるコア: Lv1 コスト (1) に届くまでは終われない
      assert(choices(s2) == [CoreReserve(1), SoulReserve]),
      assert(s3.steps == STEP_PLACE and s3.placed == 1 and choices(s3) == [SoulReserve, PutDone]),
      // フィールドに回復状態で置かれる [S 4-5-3]
      assert(s4.steps == STEP_MAIN1 and s4.pending == [] and s4.user == -1 and s4.askUnit == -1),
      assert(s4.board[0].field == [{ card: c, cores: 1, soul: false, tired: false }]),
      assert(s4.board[0].coreReserve == 0 and s4.board[0].coreReserveSoul and s4.board[0].coreTrash == 2),
      // ソウルコアでも支払える [SM page07]。残り 1 はリザーブのコアしか無いので選ばずに進み、乗せるコアを選ぶ所に来る
      assert(t2.steps == STEP_PLACE and t2.board[0].coreTrashSoul and not(t2.board[0].coreReserveSoul)),
      assert(t2.board[0].coreTrash == 1 and t2.board[0].coreReserve == 2 and choices(t2) == [CoreReserve(1), CoreReserve(2)]),
    }
  }

  // 選べるものが 1 つだけの所は選ばずに進む: 支払いの後、乗せられるコアが 1 個だけならそのまま置く
  run autoPlaceTest = {
    val c = tCard(0, K_ROP, 0)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [c], coreReserve: 3 }, tBoard(1))
    val s2 = nextState(nextState(s0, Play(c.id)), CoreReserve(2))
    all {
      assert(s2.steps == STEP_MAIN1 and s2.board[0].field == [{ card: c, cores: 1, soul: false, tired: false }]),
      assert(s2.board[0].coreReserve == 0 and s2.board[0].coreTrash == 2 and s2.pending == []),
    }
  }

  // 使えるかどうか: スピリットは コスト + Lv1 コスト、マジックは コスト ぶんのコアが要る。
  // マジック: [メイン] は自分のメインステップ、[フラッシュ] はメインステップでも使える [S 9-1-7-1-1〜9-1-7-1-3]
  run playableTest = {
    val c = tCard(0, K_ROP, 0)
    val c2 = tCard(0, K_ROP, 1)
    val m = tCard(0, K_CLAW, 0)
    val rp = tCard(0, K_RIPPER, 0)
    val z = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 3 }, tBoard(1))
    all {
      assert(choices(tGame(STEP_MAIN1, { ...tBoard(0), hand: [c], coreReserve: 2 }, tBoard(1))) == [EndStep]),
      assert(choices(tGame(STEP_MAIN1, { ...tBoard(0), hand: [c], coreReserve: 2, coreReserveSoul: true }, tBoard(1))) == [Play(c.id), EndStep]),
      assert(choices(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 2 }, tBoard(1))) == [EndStep]),
      // [メイン] と [フラッシュ] の両方を持つカードは、メインステップではどちらか 1 つを選んで使う
      assert(choices(z) == [tUse(m.id, 0), tUse(m.id, 1), EndStep]),
      assert(describe(z, tUse(m.id, 0)) == { label: { text: "使用 [メイン]: {card} (支払うコスト {0})", nums: [3] }, item: m.id }),
      assert(describe(z, tUse(m.id, 1)) == { label: { text: "使用 [フラッシュ]: {card} (支払うコスト {0})", nums: [3] }, item: m.id }),
      // [フラッシュ] だけのマジック
      assert(choices(tGame(STEP_MAIN1, { ...tBoard(0), hand: [rp], coreReserve: 3 }, tBoard(1))) == [tUse(rp.id, 1), EndStep]),
      // 同じ種類の手札は、選択肢を 1 つにまとめる
      assert(choices(tGame(STEP_MAIN1, { ...tBoard(0), hand: [c, c2], coreReserve: 3 }, tBoard(1))) == [Play(c.id), EndStep]),
      // 2 回目のメインステップでも使える
      assert(choices(tGame(STEP_MAIN2, { ...tBoard(0), hand: [c], coreReserve: 3 }, tBoard(1))) == [Play(c.id), EndStep]),
    }
  }

  // ---- [bs] MAIN: リザーブ・フィールド上のコアを移動・交換する [S 7-6-1-2-2、SM page06「コアの移動」] ----
  // 降ろす: フィールドのカードの上のコア 1 個をリザーブへ。
  // 「スピリットの上にあるコアを減らし、Lv1を維持できなくなった場合、スピリットは消滅します。」[SM page06]
  // 「消滅するとカードはトラッシュに置かれ、その上に置かれていたコアはリザーブに戻ります。」[SM page07]
  run coreMoveDownTest = {
    val u = tUnit(0, K_ROP, 0, 2, false, false)       // コア 2 個で Lv2 (BP 3000)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [u] }, tBoard(1))
    val s1 = nextState(s0, MoveDown(u.card.id))
    val s2 = nextState(s1, MoveDown(u.card.id))
    all {
      assert(choices(s0) == [MoveDown(u.card.id), EndStep]),
      assert(describe(s0, MoveDown(u.card.id)) == { label: { text: "移動: {card} #{0} の上のコア 1 個をリザーブへ", nums: [u.card.id] }, item: u.card.id }),
      // 1 個降ろす: コア 1 個で Lv1 (BP 2000)、リザーブ 1。ステップは進まない
      assert(s1.steps == STEP_MAIN1 and actor(s1) == 0 and s1.board[0].field == [{ ...u, cores: 1 }] and s1.board[0].coreReserve == 1),
      assert(unitLevel(s1.board[0].field[0]) == 1 and unitBp(s1, s1.board[0].field[0]) == 2000),
      assert(s1.notes == [{ text: "P{0}: コアの移動 フィールドの #{1} の上のコア 1 個をリザーブに置いた", nums: [1, u.card.id] }]),
      assert(totalCores(s1.board[0]) == 2),
      // 降ろした後は、さらに降ろすことも、リザーブから乗せることもできる
      assert(choices(s1) == [MoveDown(u.card.id), MoveUp(u.card.id), EndStep]),
      // 最後の 1 個も降ろす: 消滅。カードはトラッシュ、コアはリザーブ
      assert(s2.steps == STEP_MAIN1 and s2.board[0].field == [] and s2.board[0].trush == [u.card] and s2.board[0].coreReserve == 2),
      assert(s2.notes == [{ text: "P{0}: コアの移動 フィールドの #{1} の上のコア 1 個をリザーブに置いた", nums: [1, u.card.id] }, { text: "P{0}: コアが最低の Lv コストより少なくなった #{1} が消滅", nums: [1, u.card.id] }]),
      assert(choices(s2) == [EndStep]),
    }
  }

  // 乗せる: リザーブのコア 1 個をフィールドのカードへ。「カードの上に置けるコアの数に制限はありません。」[SM page07]
  run coreMoveUpTest = {
    val u = tUnit(0, K_RARAIA, 0, 1, false, false)    // Lv1 コア 1 BP 1000 / Lv2 コア 3 BP 2000
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [u], coreReserve: 3 }, tBoard(1))
    val s1 = nextState(s0, MoveUp(u.card.id))
    val s2 = nextState(s1, MoveUp(u.card.id))
    val s3 = nextState(s2, MoveUp(u.card.id))
    all {
      assert(choices(s0) == [MoveDown(u.card.id), MoveUp(u.card.id), EndStep]),
      assert(describe(s0, MoveUp(u.card.id)) == { label: { text: "移動: リザーブのコア 1 個を {card} #{0} へ", nums: [u.card.id] }, item: u.card.id }),
      assert(s1.steps == STEP_MAIN1 and actor(s1) == 0 and s1.board[0].field == [{ ...u, cores: 2 }] and s1.board[0].coreReserve == 2),
      assert(totalCores(s1.board[0]) == 4),
      assert(s1.notes == [{ text: "P{0}: コアの移動 リザーブのコア 1 個をフィールドの #{4} に置いた (コア {1} 個、Lv{2}、BP {3})", nums: [1, 2, 1, 1000, u.card.id] }]),
      // 乗せた後も、降ろすことも、さらに乗せることもできる
      assert(choices(s1) == [MoveDown(u.card.id), MoveUp(u.card.id), EndStep]),
      // 3 個で Lv2
      assert(s2.board[0].field == [{ ...u, cores: 3 }] and s2.board[0].coreReserve == 1 and unitLevel(s2.board[0].field[0]) == 2),
      assert(s2.notes == [{ text: "P{0}: コアの移動 リザーブのコア 1 個をフィールドの #{4} に置いた (コア {1} 個、Lv{2}、BP {3})", nums: [1, 3, 2, 2000, u.card.id] }]),
      // 一番上の Lv の Lv コスト (3) より多く乗せられる。Lv は変わらない
      assert(choices(s2) == [MoveDown(u.card.id), MoveUp(u.card.id), EndStep]),
      assert(s3.board[0].field == [{ ...u, cores: 4 }] and s3.board[0].coreReserve == 0 and unitLevel(s3.board[0].field[0]) == 2),
      assert(s3.notes == [{ text: "P{0}: コアの移動 リザーブのコア 1 個をフィールドの #{4} に置いた (コア {1} 個、Lv{2}、BP {3})", nums: [1, 4, 2, 2000, u.card.id] }]),
    }
  }

  // ソウルコアの移動: 「ソウルコアも通常のコアと同様に置き直せます」[SM page06]
  run coreMoveSoulTest = {
    val u = tUnit(0, K_ROP, 0, 1, true, false)        // コア 1 個 + ソウルコア (合わせて 2 個で Lv2)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [u] }, tBoard(1))
    val s1 = nextState(s0, MoveDownSoul(u.card.id))
    val s2 = nextState(s1, MoveUpSoul(u.card.id))
    val t1 = nextState(s0, MoveDown(u.card.id))
    val t2 = nextState(t1, MoveDownSoul(u.card.id))
    all {
      assert(choices(s0) == [MoveDown(u.card.id), MoveDownSoul(u.card.id), EndStep]),
      assert(describe(s0, MoveDownSoul(u.card.id)) == { label: { text: "移動: {card} #{0} の上のソウルコアをリザーブへ", nums: [u.card.id] }, item: u.card.id }),
      // ソウルコアを降ろす: コア 1 個で Lv1。リザーブのコアの数は変わらず、ソウルコアがリザーブにある
      assert(s1.board[0].field == [{ ...u, soul: false }] and s1.board[0].coreReserve == 0 and s1.board[0].coreReserveSoul),
      assert(s1.notes == [{ text: "P{0}: コアの移動 フィールドの #{1} の上のソウルコアをリザーブに置いた", nums: [1, u.card.id] }]),
      assert(choices(s1) == [MoveDown(u.card.id), MoveUpSoul(u.card.id), Swap(u.card.id), EndStep]),
      assert(describe(s1, MoveUpSoul(u.card.id)) == { label: { text: "移動: リザーブのソウルコアを {card} #{0} へ", nums: [u.card.id] }, item: u.card.id }),
      // ソウルコアを乗せる: 元の置き方に戻る
      assert(s2.board[0].field == [u] and s2.board[0].coreReserve == 0 and not(s2.board[0].coreReserveSoul)),
      assert(s2.notes == [{ text: "P{0}: コアの移動 リザーブのソウルコアをフィールドの #{4} に置いた (コア {1} 個、Lv{2}、BP {3})", nums: [1, 2, 2, 3000, u.card.id] }]),
      assert(choices(s2) == choices(s0)),
      // コアを降ろしてソウルコアだけにしても、Lv1 を保つ (消滅しない)
      assert(t1.board[0].field == [{ ...u, cores: 0 }] and t1.board[0].coreReserve == 1 and t1.board[0].trush == []),
      assert(choices(t1) == [MoveDownSoul(u.card.id), MoveUp(u.card.id), Swap(-1), EndStep]),
      // ソウルコアだけのスピリットからソウルコアを降ろすと、消滅
      assert(t2.board[0].field == [] and t2.board[0].trush == [u.card] and t2.board[0].coreReserve == 1 and t2.board[0].coreReserveSoul),
      assert(t2.notes == [{ text: "P{0}: コアの移動 フィールドの #{1} の上のソウルコアをリザーブに置いた", nums: [1, u.card.id] }, { text: "P{0}: コアが最低の Lv コストより少なくなった #{1} が消滅", nums: [1, u.card.id] }]),
    }
  }

  // 移す: 「フィールドのスピリットやネクサスに置かれているコアを別のスピリットやネクサスへ移動することも可能です。」[S 7-6-1-2-2]
  run coreMoveOverTest = {
    val a = tUnit(0, K_RARAIA, 0, 2, false, false)    // Lv1 コア 1 BP 1000 / Lv2 コア 3 BP 2000
    val b = tUnit(0, K_ROP, 0, 1, false, false)       // Lv1 コア 1 BP 2000 / Lv2 コア 2 BP 3000
    val ab = MoveOver({ src: a.card.id, dst: b.card.id })
    val ba = MoveOver({ src: b.card.id, dst: a.card.id })
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [a, b] }, tBoard(1))
    val s1 = nextState(s0, ab)
    val s2 = nextState(s0, ba)
    // ソウルコア
    val c = tUnit(0, K_RARAIA, 0, 1, true, false)
    val cb = MoveOverSoul({ src: c.card.id, dst: b.card.id })
    val c0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [c, b] }, tBoard(1))
    val c1 = nextState(c0, cb)
    all {
      assert(choices(s0) == [MoveDown(a.card.id), MoveDown(b.card.id), ab, ba, EndStep]),
      assert(describe(s0, ab) == { label: { text: "移動: {card} #{0} の上のコア 1 個を #{1} へ", nums: [a.card.id, b.card.id] }, item: a.card.id }),
      // 移した先は Lv2 になり、リザーブは変わらない。ステップは進まない
      assert(s1.steps == STEP_MAIN1 and actor(s1) == 0 and s1.board[0].field == [{ ...a, cores: 1 }, { ...b, cores: 2 }] and s1.board[0].coreReserve == 0),
      assert(s1.notes == [{ text: "P{0}: コアの移動 フィールドの #{4} の上のコア 1 個を #{5} に置いた (コア {1} 個、Lv{2}、BP {3})", nums: [1, 2, 2, 3000, a.card.id, b.card.id] }]),
      // 最後の 1 個を移すと、移した元は消滅してトラッシュへ。コアは移した先にある
      assert(s2.board[0].field == [{ ...a, cores: 3 }] and s2.board[0].trush == [b.card] and s2.board[0].coreReserve == 0),
      assert(s2.notes == [{ text: "P{0}: コアの移動 フィールドの #{4} の上のコア 1 個を #{5} に置いた (コア {1} 個、Lv{2}、BP {3})", nums: [1, 3, 2, 2000, b.card.id, a.card.id] },
                          { text: "P{0}: コアが最低の Lv コストより少なくなった #{1} が消滅", nums: [1, b.card.id] }]),
      // ソウルコアも同じ
      assert(choices(c0) == [MoveDown(c.card.id), MoveDownSoul(c.card.id), MoveDown(b.card.id), MoveOver({ src: c.card.id, dst: b.card.id }), cb,
                             MoveOver({ src: b.card.id, dst: c.card.id }), Swap(b.card.id), EndStep]),
      assert(describe(c0, cb) == { label: { text: "移動: {card} #{0} の上のソウルコアを #{1} へ", nums: [c.card.id, b.card.id] }, item: c.card.id }),
      assert(c1.board[0].field == [{ ...c, soul: false }, { ...b, soul: true }] and c1.board[0].coreReserve == 0 and not(c1.board[0].coreReserveSoul)),
      assert(c1.notes == [{ text: "P{0}: コアの移動 フィールドの #{4} の上のソウルコアを #{5} に置いた (コア {1} 個、Lv{2}、BP {3})", nums: [1, 2, 2, 3000, c.card.id, b.card.id] }]),
    }
  }

  // 交換: 「フィールドやリザーブのソウルコアとコアの場所を交換することも可能です。」[S 7-6-1-2-2]
  // [SM page11 ソウルコア Q1]「ソウルコア1個のスピリットと、コア1個のスピリットのコアを入れ替えてもいいの？」
  //   →「はい、自分のメインステップなら、「コアの移動」で消滅せずに入れ替えることができます。」
  run coreSwapTest = {
    val a = tUnit(0, K_RARAIA, 0, 0, true, false)     // ソウルコア 1 個だけ
    val b = tUnit(0, K_ROP, 0, 1, false, false)       // コア 1 個だけ
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [a, b] }, tBoard(1))
    val s1 = nextState(s0, Swap(b.card.id))
    // フィールドのソウルコアと、リザーブのコア
    val c = tUnit(0, K_ROP, 0, 1, true, false)
    val c0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [c], coreReserve: 2 }, tBoard(1))
    val c1 = nextState(c0, Swap(-1))
    // リザーブのソウルコアと、フィールドのカードの上のコア
    val d0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [b], coreReserveSoul: true }, tBoard(1))
    val d1 = nextState(d0, Swap(b.card.id))
    all {
      assert(choices(s0) == [MoveDownSoul(a.card.id), MoveDown(b.card.id), MoveOverSoul({ src: a.card.id, dst: b.card.id }), MoveOver({ src: b.card.id, dst: a.card.id }), Swap(b.card.id), EndStep]),
      assert(describe(s0, Swap(b.card.id)) == { label: { text: "交換: ソウルコアと、{card} #{0} の上のコア 1 個", nums: [b.card.id] }, item: b.card.id }),
      // どちらも消滅せず、コアの数も変わらない。ソウルコアが ロップ＝ヤーラ に、コアが ラライア に移る
      assert(s1.steps == STEP_MAIN1 and s1.board[0].field == [{ ...a, cores: 1, soul: false }, { ...b, cores: 0, soul: true }]),
      assert(s1.board[0].trush == [] and s1.board[0].coreReserve == 0 and not(s1.board[0].coreReserveSoul)),
      assert(s1.notes == [{ text: "P{0}: コアの交換 ソウルコアと、フィールドの #{1} の上のコア 1 個を入れ替えた", nums: [1, b.card.id] }]),
      // 交換の後も、続けて交換できる
      assert(choices(s1) == [MoveDown(a.card.id), MoveDownSoul(b.card.id), MoveOver({ src: a.card.id, dst: b.card.id }), MoveOverSoul({ src: b.card.id, dst: a.card.id }), Swap(a.card.id), EndStep]),
      // フィールドのソウルコア ⇔ リザーブのコア
      assert(choices(c0) == [MoveDown(c.card.id), MoveDownSoul(c.card.id), MoveUp(c.card.id), Swap(-1), EndStep]),
      assert(describe(c0, Swap(-1)) == { label: { text: "交換: {card} #{0} の上のソウルコアと、リザーブのコア 1 個", nums: [c.card.id] }, item: c.card.id }),
      assert(c1.board[0].field == [{ ...c, cores: 2, soul: false }] and c1.board[0].coreReserve == 1 and c1.board[0].coreReserveSoul),
      assert(c1.notes == [{ text: "P{0}: コアの交換 フィールドの #{1} の上のソウルコアと、リザーブのコア 1 個を入れ替えた", nums: [1, c.card.id] }]),
      assert(choices(c1) == [MoveDown(c.card.id), MoveUp(c.card.id), MoveUpSoul(c.card.id), Swap(c.card.id), EndStep]),
      // リザーブのソウルコア ⇔ フィールドのカードの上のコア
      assert(choices(d0) == [MoveDown(b.card.id), MoveUpSoul(b.card.id), Swap(b.card.id), EndStep]),
      assert(d1.board[0].field == [{ ...b, cores: 0, soul: true }] and d1.board[0].coreReserve == 1 and not(d1.board[0].coreReserveSoul)),
      assert(d1.notes == [{ text: "P{0}: コアの交換 ソウルコアと、フィールドの #{1} の上のコア 1 個を入れ替えた", nums: [1, b.card.id] }]),
      assert(choices(d1) == [MoveDownSoul(b.card.id), MoveUp(b.card.id), Swap(-1), EndStep]),
    }
  }

  // [bs] UNIT は id で区別する: 同じ種類・同じ内容の 2 体でも、選択肢は 1 体ずつ出て、表示名の番号が違う
  run coreMoveEachUnitTest = {
    val a1 = tUnit(0, K_ROP, 0, 1, false, false)
    val a2 = tUnit(0, K_ROP, 1, 1, false, false)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [a1, a2], coreReserve: 1 }, tBoard(1))
    val s1 = nextState(s0, MoveUp(a1.card.id))
    all {
      assert(choices(s0) == [MoveDown(a1.card.id), MoveDown(a2.card.id), MoveUp(a1.card.id), MoveUp(a2.card.id), MoveOver({ src: a1.card.id, dst: a2.card.id }), MoveOver({ src: a2.card.id, dst: a1.card.id }), EndStep]),
      assert(a1.card.id != a2.card.id and describe(s0, MoveUp(a1.card.id)).label.text == describe(s0, MoveUp(a2.card.id)).label.text),
      assert(describe(s0, MoveUp(a1.card.id)).label.nums == [a1.card.id] and describe(s0, MoveUp(a2.card.id)).label.nums == [a2.card.id]),
      // 乗せた 1 体だけが変わる
      assert(s1.board[0].field == [{ ...a1, cores: 2 }, a2] and s1.board[0].coreReserve == 0),
      assert(choices(s1) == [MoveDown(a1.card.id), MoveDown(a2.card.id), MoveOver({ src: a1.card.id, dst: a2.card.id }), MoveOver({ src: a2.card.id, dst: a1.card.id }), EndStep]),
    }
  }

  // ---- [U] 同一局面: すでに現れた局面と同じ局面に戻る選択肢も一覧に出し、印を付ける。印が付いていても選べる (人)。
  //      PC が選ばないことは、サーバーの側で確かめる (server.exe selftest、scripts の watch-ui-check.cjs) ----
  run repeatTest = {
    val u = tUnit(0, K_RARAIA, 0, 1, false, false)    // Lv2 はコア 3 個
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [u], coreReserve: 2 }, tBoard(1))
    val s1 = nextState(s0, MoveUp(u.card.id))         // コア 2 個
    val s2 = nextState(s1, MoveUp(u.card.id))         // コア 3 個
    val b1 = nextState(s2, MoveDown(u.card.id))       // コア 2 個に戻す (s1 と同じ)
    val b0 = nextState(b1, MoveDown(u.card.id))       // コア 1 個に戻す (s0 と同じ)
    val g = nextState(b0, MoveDown(u.card.id))        // コア 0 個 = 消滅 (初めての局面)
    all {
      // 最初: 降ろす (消滅) / 乗せる / 終える のどれも初めて
      assert(choices(s0) == [MoveDown(u.card.id), MoveUp(u.card.id), EndStep] and tRepeats(s0) == [false, false, false]),
      // 乗せた後: 降ろすと最初の局面に戻る
      assert(choices(s1) == [MoveDown(u.card.id), MoveUp(u.card.id), EndStep] and tRepeats(s1) == [true, false, false]),
      assert(choices(s2) == [MoveDown(u.card.id), EndStep] and tRepeats(s2) == [true, false]),
      assert(not(repeated(s0)) and not(repeated(s1)) and not(repeated(s2))),
      // 印の付いた選択肢も選べる。戻った局面は、選択肢・盤面・評価値の入力が、前に現れた時と同じ
      assert(repeated(b1) and b1.board == s1.board and choices(b1) == choices(s1)),
      assert(view(b1, 0).sides == view(s1, 0).sides and encode(b1, 0) == encode(s1, 0) and encode(b1, 1) == encode(s1, 1)),
      // 戻った後は、前後の局面のどちらにも印が付く
      assert(tRepeats(b1) == [true, true, false]),
      assert(repeated(b0) and b0.board == s0.board and tRepeats(b0) == [false, true, false]),
      // 消滅した局面は初めて。残っているのは、終える選択肢だけ
      assert(not(repeated(g)) and g.board[0].field == [] and choices(g) == [EndStep] and tRepeats(g) == [false]),
    }
  }

  // ソウルコアの移動と交換も同じ。交換は、続けて選ぶと元に戻る
  run repeatSoulTest = {
    val a = tUnit(0, K_RARAIA, 0, 0, true, false)     // ソウルコア 1 個だけ
    val b = tUnit(0, K_ROP, 0, 1, false, false)       // コア 1 個だけ
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [a, b] }, tBoard(1))
    val s1 = nextState(s0, Swap(b.card.id))           // ラライア にコア、ロップ＝ヤーラ にソウルコア
    val s2 = nextState(s1, Swap(a.card.id))           // 元に戻す
    val c = tUnit(0, K_ROP, 0, 1, true, false)
    val t0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [c] }, tBoard(1))
    val t1 = nextState(t0, MoveDownSoul(c.card.id))
    all {
      assert(choices(s0) == [MoveDownSoul(a.card.id), MoveDown(b.card.id), MoveOverSoul({ src: a.card.id, dst: b.card.id }), MoveOver({ src: b.card.id, dst: a.card.id }), Swap(b.card.id), EndStep]),
      assert(tRepeats(s0) == [false, false, false, false, false, false]),
      assert(choices(s1) == [MoveDown(a.card.id), MoveDownSoul(b.card.id), MoveOver({ src: a.card.id, dst: b.card.id }), MoveOverSoul({ src: b.card.id, dst: a.card.id }), Swap(a.card.id), EndStep]),
      assert(tRepeats(s1) == [false, false, false, false, true, false]),
      assert(repeated(s2) and s2.board == s0.board),
      // ソウルコアを降ろしただけの局面は初めて
      assert(choices(t0) == [MoveDown(c.card.id), MoveDownSoul(c.card.id), EndStep] and tRepeats(t0) == [false, false, false] and not(repeated(t1))),
      // ソウルコアを降ろした後: コアを降ろす (消滅) / ソウルコアを乗せる (元に戻る) / 交換 (ソウルコアだけが乗る。初めて) / 終える
      assert(choices(t1) == [MoveDown(c.card.id), MoveUpSoul(c.card.id), Swap(c.card.id), EndStep] and tRepeats(t1) == [false, true, false, false]),
    }
  }

  // [bs] UNIT は id で区別する: 同じ種類の 2 体の、どちらにコアが乗っているかだけが違う局面は、別の局面
  run repeatEachUnitTest = {
    val a1 = tUnit(0, K_ROP, 0, 1, false, false)
    val a2 = tUnit(0, K_ROP, 1, 1, false, false)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [a1, a2], coreReserve: 2 }, tBoard(1))
    val s1 = nextState(s0, MoveUp(a1.card.id))        // 2 個と 1 個
    val s2 = nextState(s1, MoveUp(a2.card.id))        // 2 個と 2 個
    val s3 = nextState(s2, MoveDown(a1.card.id))      // 1 個と 2 個 (s1 とは、コアの多い UNIT が違う)
    // ソウルコアだけの 1 体と、コアだけの 1 体。交換すると、乗っているものが入れ替わる
    val z1 = tUnit(0, K_ROP, 0, 0, true, false)
    val z0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [z1, a2] }, tBoard(1))
    val z2 = nextState(z0, Swap(a2.card.id))
    all {
      // a1 を降ろす: 初めての局面 / a2 を降ろす: 1 つ前の局面 / 終える
      assert(choices(s2) == [MoveDown(a1.card.id), MoveDown(a2.card.id), MoveOver({ src: a1.card.id, dst: a2.card.id }), MoveOver({ src: a2.card.id, dst: a1.card.id }), EndStep]),
      assert(tRepeats(s2) == [false, true, false, false, false]),
      assert(not(repeated(s3)) and s3.board[0].field == [a1, { ...a2, cores: 2 }] and s3.trail.length() == 4),
      assert(choices(z0) == [MoveDownSoul(z1.card.id), MoveDown(a2.card.id), MoveOverSoul({ src: z1.card.id, dst: a2.card.id }), MoveOver({ src: a2.card.id, dst: z1.card.id }), Swap(a2.card.id), EndStep]),
      assert(tRepeats(z0) == [false, false, false, false, false, false] and not(repeated(z2))),
      // 交換をもう 1 度すると、最初の局面に戻る
      assert(z2.board[0].field == [{ ...z1, cores: 1, soul: false }, { ...a2, cores: 0, soul: true }]),
      assert(choices(z2) == [MoveDown(z1.card.id), MoveDownSoul(a2.card.id), MoveOver({ src: z1.card.id, dst: a2.card.id }), MoveOverSoul({ src: a2.card.id, dst: z1.card.id }), Swap(z1.card.id), EndStep]),
      assert(tRepeats(z2) == [false, false, false, false, true, false]),
    }
  }

  // カードからカードへ直接移せるので、降ろした途中の局面がすでに現れていても、印の無い選択肢で初めての局面へ進める
  run repeatOverTest = {
    val a = tUnit(0, K_ROP, 0, 1, false, false)
    val b = tUnit(0, K_SCUD, 0, 1, false, false)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [a, b], coreReserve: 1 }, tBoard(1))
    val s1 = nextState(s0, MoveUp(a.card.id))                   // 2 個と 1 個
    val s2 = nextState(s1, MoveOver({ src: a.card.id, dst: b.card.id }))   // 1 個と 2 個
    // ソウルコアを移す
    val c = tUnit(0, K_ROP, 0, 1, true, false)
    val c1 = nextState(tGame(STEP_MAIN1, { ...tBoard(0), field: [c, b] }, tBoard(1)), MoveOverSoul({ src: c.card.id, dst: b.card.id }))
    all {
      assert(not(repeated(c1)) and repeated(nextState(c1, MoveOverSoul({ src: b.card.id, dst: c.card.id })))),
      // 降ろすと最初の局面に戻る (印) が、直接移した局面は初めて
      assert(repeated(nextState(s1, MoveDown(a.card.id))) and not(repeated(s2)) and s2.trail.length() == 3),
      assert(s2.board[0].field == [a, { ...b, cores: 2 }] and s2.board[0].coreReserve == 0),
      // もう 1 度移し戻すと、1 つ前の局面。降ろすと、最初の局面
      assert(repeated(nextState(s2, MoveOver({ src: b.card.id, dst: a.card.id }))) and repeated(nextState(s2, MoveDown(b.card.id)))),
    }
  }

  // 席 1 (P2) のメインステップでも同じ
  run repeatSeatTest = {
    val u = tUnit(1, K_ROP, 0, 1, false, false)
    val s0 = { ...tGame(STEP_MAIN1, tBoard(0), { ...tBoard(1), field: [u], coreReserve: 1 }), player: 1, turn: 4 }
    val s1 = nextState(s0, MoveUp(u.card.id))
    all {
      assert(choices(s0) == [MoveDown(u.card.id), MoveUp(u.card.id), EndStep] and tRepeats(s0) == [false, false, false]),
      assert(choices(s1) == [MoveDown(u.card.id), EndStep] and tRepeats(s1) == [true, false]),
    }
  }

  // 控えは、カードを使うか、メインステップを終えると空に戻る (その前の局面と同じにはならないため)
  run repeatResetTest = {
    val u = tUnit(0, K_ROP, 0, 1, false, true)        // 疲労している (アタックできない)
    val o = tUnit(1, K_ROP, 0, 1, false, false)
    val m = tCard(0, K_ARROW, 0)                      // [メイン] は、ネクサスが無いので何も起きない
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [u], hand: [m], coreReserve: 3 }, { ...tBoard(1), field: [o] })
    val s1 = nextState(s0, MoveUp(u.card.id))
    // カードを使う: コスト 3 - 赤のシンボル 1 つ = 2 をリザーブから
    val k1 = nextState(nextState(s1, tUse(m.id, 0)), CoreReserve(2))
    // メインステップを終える。アタックできるスピリットがいないので、2 回目のメインステップへ
    val e1 = nextState(s1, EndStep)
    val e2 = nextState(e1, MoveDown(u.card.id))
    val e3 = nextState(e2, EndStep)                   // 席 1 のターン 4 へ
    // 召喚する: コスト 0、乗せるコアはリザーブの 1 個
    val n = tCard(0, K_RARAIA, 0)
    val p1 = nextState(tGame(STEP_MAIN1, { ...tBoard(0), field: [u], hand: [n], coreReserve: 2 }, tBoard(1)), MoveUp(u.card.id))
    val p2 = nextState(p1, Play(n.id))
    // リザーブのコアとソウルコアの交換の後も、控えは続く
    val c = tUnit(0, K_ROP, 0, 1, true, false)
    val x1 = nextState(tGame(STEP_MAIN1, { ...tBoard(0), field: [c], coreReserve: 2 }, tBoard(1)), Swap(-1))
    all {
      assert(p1.trail.length() == 2 and p2.steps == STEP_PLACE and p2.trail == []),
      assert(x1.trail.length() == 2 and not(repeated(x1)) and repeated(nextState(x1, Swap(c.card.id)))),
      assert(s1.trail.length() == 2 and tRepeats(s1).slice(2, 5) == [true, false, false] and choices(s1).slice(2, 5) == [MoveDown(u.card.id), MoveUp(u.card.id), EndStep]),
      assert(k1.steps == STEP_MAIN1 and k1.trail == [] and k1.board[0].field == [{ ...u, cores: 2 }] and k1.board[0].coreReserve == 0),
      assert(choices(k1) == [MoveDown(u.card.id), EndStep] and tRepeats(k1) == [false, false]),
      assert(e1.steps == STEP_MAIN2 and e1.trail == [] and repeated(e2) == false and e2.trail.length() == 2),
      // 2 回目のメインステップの中では、同じように印が付く
      assert(choices(e2).select(c => c == MoveUp(u.card.id)).length() == 1 and repeated(nextState(e2, MoveUp(u.card.id)))),
      assert(e3.player == 1 and e3.turn == 4 and e3.steps == STEP_MAIN1 and e3.trail == [] and not(repeated(e3))),
    }
  }

  // ---- [U2] PC が、評価値が今の局面より上がる時だけ選ぶ選択肢: コアの移動・交換だけ。上がるかどうかと、PC が選ばないことは、サーバーの側で確かめる
  //      (server.exe selftest、scripts の input-check.cjs と search-check.cjs)。人は選べるので、選択肢には出す ----
  run gainTest = {
    val a = tUnit(0, K_SCUD, 0, 2, false, false)
    val b = tUnit(0, K_SCUD, 1, 1, true, false)
    val m = tCard(0, K_BLAZE, 0)
    val r = tCard(0, K_RARAIA, 0)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m, r], field: [a, b], coreReserve: 4 }, tBoard(1))
    val at = nextState(s0, EndStep)
    // 引いた直後の局面 (手札 2 枚が伏せてある) と、選ぶ席が見終えた形
    val d = nextState(nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 4 }, tBoard(1)), tUse(m.id, 0)), CoreReserve(4))
    all {
      assert(choices(s0).select(c => not(needsGain(c))) == [tUse(m.id, 0), tUse(m.id, 1), Play(r.id), EndStep]),
      assert(choices(s0).select(c => needsGain(c)) == [
        MoveDown(a.card.id), MoveDown(b.card.id), MoveDownSoul(b.card.id), MoveUp(a.card.id), MoveUp(b.card.id),
        MoveOver({ src: a.card.id, dst: b.card.id }), MoveOver({ src: b.card.id, dst: a.card.id }), MoveOverSoul({ src: b.card.id, dst: a.card.id }),
        Swap(a.card.id), Swap(-1)]),
      assert(at.steps == STEP_ATTACK and choices(at).length() == 3 and choices(at).select(c => needsGain(c)) == []),
      // 比べる「今の局面」は、引いたカードを見た後の形。盤面は変わらない
      assert(d.board[0].fresh == 2 and seen(d).board[0].fresh == 0 and seen(d).board[0].hand == d.board[0].hand),
      assert(tKinds(encode(d, 0), 0) == [0, 0] and tKinds(encode(seen(d), 0), 0) == [K_RARAIA, K_RARAIA]),
      assert(seen(d) == { ...d, notes: [], board: d.board.replaceAt(0, { ...d.board[0], fresh: 0 }) }),
    }
  }

  // ---- [bs] 支払いコストはフィールドからも移動できる。最低の Lv コストより少なくなったカードは消滅 [S 3-2-5-4、5-11-1] ----
  run payFromFieldTest = {
    val u = tUnit(0, K_RARAIA, 0, 1, false, false)
    val m = tCard(0, K_CLAW, 0)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [u], coreReserve: 1 }, tBoard(1))
    val s1 = nextState(s0, tUse(m.id, 0))
    val s2 = nextState(s1, CoreCard({ id: u.card.id, n: 1 }))
    all {
      // コスト 3、赤のシンボル 1 つで 2 に軽減。コアはリザーブ 1 + フィールド 1
      assert(choices(s0) == [tUse(m.id, 0), tUse(m.id, 1), MoveDown(u.card.id), MoveUp(u.card.id), EndStep]),
      assert(s1.steps == STEP_PAY and s1.payLeft == 2 and s1.useEff == 0 and s1.back == STEP_MAIN1),
      assert(choices(s1) == [CoreReserve(1), CoreCard({ id: u.card.id, n: 1 })]),
      // ラライアが消滅してトラッシュへ。残りの 1 はリザーブから (選ばずに進む)。
      // [メイン] の効果: ネクサスが無く、疲労状態の赤のスピリットもいない (消滅したラライアは回復状態だった) ので何も起きない。
      // マジックは使った後トラッシュへ [SM page06]
      assert(s2.steps == STEP_MAIN1 and s2.board[0].field == [] and s2.board[0].trush == [u.card, m]),
      assert(s2.board[0].coreTrash == 2 and s2.board[0].coreReserve == 0 and s2.pending == [] and s2.user == -1 and s2.useEff == -1),
    }
  }

  // 消滅したカードに残っていたコアはリザーブへ [S 10-2-2-5]。ソウルコアを取り除いた場合
  run vanishRestTest = {
    val u = tUnit(0, K_SCUD, 0, 0, true, false)
    val p = takeFromCard({ ...tBoard(0), field: [u, tUnit(0, K_RARAIA, 0, 3, false, false)] }, u.card.id, 0, true)
    val q = takeFromCard({ ...tBoard(0), field: [tUnit(0, K_RARAIA, 0, 3, false, false)] }, tCard(0, K_RARAIA, 0).id, 2, false)
    all {
      assert(p.field == [tUnit(0, K_RARAIA, 0, 3, false, false)] and p.trush == [u.card] and p.coreReserve == 0 and not(p.coreReserveSoul)),
      // Lv1 コスト以上が残れば消滅しない
      assert(q.field == [tUnit(0, K_RARAIA, 0, 1, false, false)] and q.trush == []),
    }
  }

  // ---- Lv と BP。《真界放》はソウルコア 1 個で Lv2 [S 12-2-1-1-2] ----
  run levelTest = {
    val z = tGame(STEP_MAIN1, tBoard(0), tBoard(1))
    val r = tUnit(0, K_ROP, 0, 1, false, false)
    val up = tGame(STEP_MAIN1, { ...tBoard(0), field: [r], effects: [tLasting(tCard(0, K_CLAW, 0), r, 3000)] }, tBoard(1))
    all {
      assert(unitLevel(tUnit(0, K_RARAIA, 0, 1, false, false)) == 1 and unitBp(z, tUnit(0, K_RARAIA, 0, 1, false, false)) == 1000),
      assert(unitLevel(tUnit(0, K_RARAIA, 0, 3, false, false)) == 2 and unitBp(z, tUnit(0, K_RARAIA, 0, 3, false, false)) == 2000),
      assert(unitLevel(tUnit(0, K_RARAIA, 0, 0, true, false)) == 2 and unitBp(z, tUnit(0, K_RARAIA, 0, 0, true, false)) == 2000),
      // 《真界放》を持たないカードでは、ソウルコアはコア 1 個ぶん
      assert(unitLevel(tUnit(0, K_SCUD, 0, 0, true, false)) == 1 and unitBp(z, tUnit(0, K_SCUD, 0, 0, true, false)) == 4000),
      assert(unitLevel(tUnit(0, K_SCUD, 0, 1, true, false)) == 2 and unitBp(z, tUnit(0, K_SCUD, 0, 1, true, false)) == 6000),
      assert(unitBp(z, tUnit(0, K_ROP, 0, 1, false, false)) == 2000),
      // 「このターン中 BP+N」は BP に足す。評価値の入力の「現在の BP」と画面の BP にも出る
      assert(unitBp(up, r) == 5000 and unitToken(up, 1, r).nums[NUM_COUNT - 3] == 5000),
      assert(unitItem(up, r) == { id: r.card.id, face: true, label: { text: "ロップ＝ヤーラ", nums: [] },
                                  detail: { text: "#{5} / コスト {0} / コア {1} / Lv{2} / BP {3} (うち {4} はこのターン中)", nums: [2, 1, 1, 5000, 3000, r.card.id] }, tags: [] }),
      assert(unitItem(z, r).detail == { text: "#{5} / コスト {0} / コア {1} / Lv{2} / BP {3}", nums: [2, 1, 1, 2000, 0, r.card.id] }),
    }
  }

  // ---- [bs] ATTACK 宣言 → フラッシュ → [ブロックしない場合] ライフ減少 ----
  run attackUnblockedTest = {
    val a = tUnit(0, K_SCUD, 0, 1, false, false)
    val s0 = tGame(STEP_ATTACK, { ...tBoard(0), field: [a] }, tBoard(1))
    val s1 = nextState(s0, Attack(a.card.id))
    all {
      assert(choices(s0) == [Attack(a.card.id), EndStep]),
      assert(describe(s0, Attack(a.card.id)) == { label: { text: "アタック: {card} #{1} (BP {0})", nums: [4000, a.card.id] }, item: a.card.id }),
      // フラッシュはどちらもパスしかなく、ブロックできるスピリットもいないので、選ばずに解決まで進む。
      // シンボル 1 つぶんライフが減り [S 8-1-5-1]、減ったコアはリザーブへ [SM page08]。アタックしたスピリットは疲労 [S 8-1-1-1]
      assert(s1.board[1].life == 4 and s1.board[1].coreReserve == 1 and s1.board[1].lifeLost and not(s1.board[0].lifeLost)),
      assert(s1.board[0].field == [{ ...a, tired: true }]),
      // もうアタックできるスピリットがいないので、アタックステップは選ばずに終わり、2 回目のメインステップ
      assert(s1.steps == STEP_MAIN2 and s1.attacker == -1 and s1.blocker == -1 and s1.winner == -1),
      // 疲労状態のスピリットはアタックできない
      assert(choices(tGame(STEP_ATTACK, { ...tBoard(0), field: [{ ...a, tired: true }] }, tBoard(1))) == [EndStep]),
      // 1 手の中の出来事は、起きた順に残る。画面の note はその最後
      assert(s1.notes == [{ text: "P{0}: #{2} でアタック (BP {1})", nums: [1, 4000, a.card.id] }, { text: "P{0} のライフ: {1} → {2}", nums: [2, 5, 4] }]),
      assert(view(s1, 0).notes == s1.notes and view(s1, 0).note == { text: "P{0} のライフ: {1} → {2}", nums: [2, 5, 4] }),
      assert(view(s0, 0).notes == [] and view(s0, 0).note == { text: "", nums: [] }),
    }
  }

  // アタックは続けて行える [S 8-1-7-3]。同じ内容のスピリットでも、選択肢は 1 体ずつ出る [bs: UNIT の id]
  run attackAgainTest = {
    val a1 = tUnit(0, K_ROP, 0, 1, false, false)
    val a2 = tUnit(0, K_SCUD, 0, 1, false, false)
    val a3 = tUnit(0, K_ROP, 1, 1, false, false)
    val s0 = tGame(STEP_ATTACK, { ...tBoard(0), field: [a1, a2] }, tBoard(1))
    val s1 = nextState(s0, Attack(a1.card.id))
    val s2 = nextState(s1, Attack(a2.card.id))
    all {
      assert(choices(s0) == [Attack(a1.card.id), Attack(a2.card.id), EndStep]),
      assert(s1.steps == STEP_ATTACK and s1.board[1].life == 4 and choices(s1) == [Attack(a2.card.id), EndStep]),
      assert(s2.steps == STEP_MAIN2 and s2.board[1].life == 3 and s2.board[1].coreReserve == 2),
      assert(choices(tGame(STEP_ATTACK, { ...tBoard(0), field: [a1, a3] }, tBoard(1))) == [Attack(a1.card.id), Attack(a3.card.id), EndStep]),
    }
  }

  // ---- [bs] 相手のライフのコアが 0 個になれば勝利 ([S 1-3-2-1] も同じ) ----
  run lifeZeroTest = {
    val a = tUnit(0, K_SCUD, 0, 1, false, false)
    val s1 = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [a] }, { ...tBoard(1), life: 1 }), Attack(a.card.id))
    all {
      assert(s1.steps == STEP_OVER and s1.winner == 0 and s1.board[1].life == 0 and s1.board[1].coreReserve == 1),
      assert(actor(s1) == -1 and choices(s1) == [] and s1.attacker == -1),
    }
  }

  // ---- [bs] [ブロックする場合] BLOCK 宣言。BP を比べ、低い方を破壊。同じなら両方 [S 8-1-6-1] ----
  run blockLowerTest = {
    val a = tUnit(0, K_ROP, 0, 1, false, false)      // BP 2000
    val b = tUnit(1, K_SCUD, 0, 1, false, false)     // BP 4000
    val s0 = tGame(STEP_ATTACK, { ...tBoard(0), field: [a] }, { ...tBoard(1), field: [b] })
    val s1 = nextState(s0, Attack(a.card.id))
    val s2 = nextState(s1, BlockWith(b.card.id))
    val t2 = nextState(s1, TakeLife)
    all {
      assert(s1.steps == STEP_BLOCK and actor(s1) == 1 and choices(s1) == [BlockWith(b.card.id), TakeLife]),
      assert(describe(s1, BlockWith(b.card.id)) == { label: { text: "ブロック: {card} #{1} (BP {0})", nums: [4000, b.card.id] }, item: b.card.id }),
      // アタックした側を破壊: カードはトラッシュ、コアはリザーブ [S 5-10-1、10-2-2-5]。ブロックした側は疲労 [S 8-1-3-1]。ライフは減らない
      assert(s2.board[0].field == [] and s2.board[0].trush == [a.card] and s2.board[0].coreReserve == 1),
      assert(s2.board[1].field == [{ ...b, tired: true }] and s2.board[1].life == 5 and s2.steps == STEP_MAIN2),
      // ブロックしない場合はライフ減少。ブロックしなかったスピリットは回復状態のまま
      assert(t2.board[1].life == 4 and t2.board[1].field == [b] and t2.board[0].field == [{ ...a, tired: true }]),
    }
  }

  run blockEqualTest = {
    val a = tUnit(0, K_ROP, 0, 1, false, false)      // BP 2000
    val b = tUnit(1, K_RARAIA, 0, 0, true, false)    // ソウルコア 1 個で Lv2 BP 2000
    val s2 = nextState(nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [a] }, { ...tBoard(1), field: [b] }),
                                 Attack(a.card.id)), BlockWith(b.card.id))
    all {
      assert(s2.board[0].field == [] and s2.board[0].trush == [a.card] and s2.board[0].coreReserve == 1),
      assert(s2.board[1].field == [] and s2.board[1].trush == [b.card] and s2.board[1].coreReserve == 0 and s2.board[1].coreReserveSoul),
      assert(s2.board[1].life == 5 and s2.steps == STEP_MAIN2),
    }
  }

  run blockHigherTest = {
    val a = tUnit(0, K_SCUD, 0, 1, false, false)     // BP 4000
    val b = tUnit(1, K_ROP, 0, 1, false, false)      // BP 2000
    val tiredB = { ...b, tired: true }
    val s2 = nextState(nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [a] }, { ...tBoard(1), field: [b] }),
                                 Attack(a.card.id)), BlockWith(b.card.id))
    val t1 = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [a] }, { ...tBoard(1), field: [tiredB] }), Attack(a.card.id))
    all {
      assert(s2.board[0].field == [{ ...a, tired: true }] and s2.board[0].trush == []),
      assert(s2.board[1].field == [] and s2.board[1].trush == [b.card] and s2.board[1].coreReserve == 1 and s2.board[1].life == 5),
      // 疲労状態のスピリットはブロックできない (ブロックしないしか無いので、選ばずにライフ減少まで進む)
      assert(t1.board[1].life == 4 and t1.board[1].field == [tiredB]),
    }
  }

  // ---- [bs] ATTACK_FLASH タイミング: 相手 (アタックされている側) → 自分 の順、2 回続けてパスするまで ----
  run flashTest = {
    val a = tUnit(0, K_ROP, 0, 1, false, false)
    val m0 = tCard(0, K_CLAW, 0)
    val m1 = tCard(1, K_CLAW, 0)
    val s0 = tGame(STEP_ATTACK, { ...tBoard(0), field: [a], hand: [m0], coreReserve: 3 }, { ...tBoard(1), hand: [m1], coreReserve: 3 })
    val s1 = nextState(s0, Attack(a.card.id))
    val s2 = nextState(s1, PassFlash)
    val s3 = nextState(s2, PassFlash)
    val t3 = nextState(s2, tUse(m0.id, 1))
    val t4 = nextState(t3, CoreReserve(2))
    val t5 = nextState(t4, PassFlash)
    val u2 = nextState(s1, tUse(m1.id, 1))
    val u3 = nextState(u2, CoreReserve(3))
    all {
      // まずアタックされている側 (席 1) [S 8-1-2-1]。フラッシュタイミングで使えるのは [フラッシュ] の効果だけ
      assert(s1.steps == STEP_ATTACK_FLASH and s1.flashSeat == 1 and actor(s1) == 1 and s1.passes == 0),
      assert(choices(s1) == [tUse(m1.id, 1), PassFlash]),
      // パス → もう一方 (席 0)
      assert(s2.steps == STEP_ATTACK_FLASH and s2.flashSeat == 0 and actor(s2) == 0 and s2.passes == 1),
      assert(choices(s2) == [tUse(m0.id, 1), PassFlash]),
      // パスが 2 度続いた → フラッシュタイミングを終える → ブロックできるスピリットがいない → ライフ減少
      assert(s3.board[1].life == 4 and s3.steps == STEP_MAIN2),
      // 席 0 が使う: コスト 3、赤のシンボル 1 つで 2
      assert(t3.steps == STEP_PAY and t3.user == 0 and actor(t3) == 0 and t3.payLeft == 2 and t3.back == STEP_ATTACK_FLASH and t3.useEff == 1),
      assert(choices(t3) == [CoreReserve(1), CoreReserve(2), CoreCard({ id: a.card.id, n: 1 })]),
      // 効果「自分のスピリット1体を指定する。このターン中、それをBP+3000する。」: 1 体だけなので選ばずに進む。
      // マジックはトラッシュへ、権利は席 1 に移り、パスの数は 0 に戻る
      assert(t4.steps == STEP_ATTACK_FLASH and t4.flashSeat == 1 and t4.passes == 0 and t4.user == -1),
      assert(t4.board[0].field == [{ ...a, tired: true }] and t4.board[0].effects == [tLasting(m0, a, 3000)] and unitBp(t4, a) == 5000),
      assert(t4.board[0].trush == [m0] and t4.board[0].coreTrash == 2 and t4.board[0].coreReserve == 1),
      assert(choices(t4) == [tUse(m1.id, 1), PassFlash]),
      // 席 1 がパス → 席 0 は手札が無くパスしかない (選ばずに進む) → 2 度続いた → ライフ減少。BP+ はターンの間続く
      assert(t5.board[1].life == 4 and t5.steps == STEP_MAIN2 and t5.board[0].field == [{ ...a, tired: true }] and t5.board[0].effects == [tLasting(m0, a, 3000)]),
      // 席 1 が先に使う場合: コスト 3 (フィールドにシンボルなし)。自分のスピリットがいないので効果は何もしない。使った後、権利は席 0 に移る
      assert(u2.steps == STEP_PAY and u2.user == 1 and actor(u2) == 1 and u2.payLeft == 3),
      assert(u3.steps == STEP_ATTACK_FLASH and u3.flashSeat == 0 and u3.passes == 0 and u3.board[1].trush == [m1]),
      assert(u3.board[0].field == [{ ...a, tired: true }]),
    }
  }

  // ATTACK_FLASH は「2 回続けてパスするまで」: 相手が使う → 自分がパス → 相手がパス で終わる (自分にもう 1 度は回らない)
  run attackFlashEndTest = {
    val a = tUnit(0, K_SCUD, 0, 1, false, false)
    val b = tUnit(1, K_ROP, 0, 1, false, false)
    val m0 = tCard(0, K_CLAW, 0)
    val m1 = tCard(1, K_CLAW, 0)
    val s0 = tGame(STEP_ATTACK, { ...tBoard(0), field: [a], hand: [m0], coreReserve: 2 }, { ...tBoard(1), field: [b], hand: [m1], coreReserve: 2 })
    val s1 = nextState(s0, Attack(a.card.id))
    val s2 = nextState(nextState(s1, tUse(m1.id, 1)), CoreReserve(2))
    val s3 = nextState(s2, PassFlash)
    all {
      assert(s1.steps == STEP_ATTACK_FLASH and s1.flashSeat == 1),
      // 席 1 が使った (ロップ＝ヤーラ を BP+3000) → 席 0 の番
      assert(s2.steps == STEP_ATTACK_FLASH and s2.flashSeat == 0 and s2.passes == 0 and choices(s2) == [tUse(m0.id, 1), PassFlash]),
      // 席 0 がパス → 席 1 は手札が無くパスしかない → 2 回続いたので BLOCK 宣言へ
      assert(s3.steps == STEP_BLOCK and choices(s3) == [BlockWith(b.card.id), TakeLife] and s3.board[0].hand == [m0] and s3.passes == 0),
    }
  }

  // ---- [bs] BLOCK_FLASH タイミング: 相手 (アタックされている側) → 自分 の順、2 回続けてパスするまで [S 8-1-4-1] ----
  run blockFlashTest = {
    val a = tUnit(0, K_SCUD, 0, 1, false, false)     // BP 4000
    val b = tUnit(1, K_ROP, 0, 1, false, false)      // BP 2000
    val m0 = tCard(0, K_CLAW, 0)
    val m1 = tCard(1, K_CLAW, 0)
    // どちらもコスト 3 - 赤のシンボル 1 つ = 2
    val s0 = tGame(STEP_ATTACK, { ...tBoard(0), field: [a], hand: [m0], coreReserve: 2 }, { ...tBoard(1), field: [b], hand: [m1], coreReserve: 2 })
    val s1 = nextState(nextState(nextState(s0, Attack(a.card.id)), PassFlash), PassFlash)
    val s2 = nextState(s1, BlockWith(b.card.id))
    // 相手 (席 1) がパス → 自分 (席 0) もパス
    val p1 = nextState(s2, PassFlash)
    val p2 = nextState(p1, PassFlash)
    // 相手がパス → 自分が使う → 相手がパス
    val q2 = nextState(nextState(p1, tUse(m0.id, 1)), CoreReserve(2))
    val q3 = nextState(q2, PassFlash)
    // 相手が使う → 自分がパス
    val u1 = nextState(nextState(s2, tUse(m1.id, 1)), CoreReserve(2))
    val u2 = nextState(u1, PassFlash)
    // 相手が使う → 自分も使う
    val v2 = nextState(nextState(u1, tUse(m0.id, 1)), CoreReserve(2))
    all {
      assert(s1.steps == STEP_BLOCK and choices(s1) == [BlockWith(b.card.id), TakeLife]),
      // BLOCK 宣言の後、アタックされている側 (席 1) から [S 8-1-4-1]
      assert(s2.steps == STEP_BLOCK_FLASH and s2.flashSeat == 1 and s2.passes == 0 and s2.blocker == b.card.id),
      assert(choices(s2) == [tUse(m1.id, 1), PassFlash]),
      // 相手がパス → 自分の番。自分もパス → 2 回続いたので終わり、BP 4000 対 2000: ブロックした側を破壊
      assert(p1.steps == STEP_BLOCK_FLASH and p1.flashSeat == 0 and p1.passes == 1 and choices(p1) == [tUse(m0.id, 1), PassFlash]),
      assert(p2.steps == STEP_MAIN2 and p2.board[1].field == [] and p2.board[1].life == 5 and p2.board[0].field == [{ ...a, tired: true }]),
      // 自分が使うと (スカッドビースト を BP+3000 → 7000)、続けてパスした数は 0 に戻り、もう 1 度相手の番が来る
      assert(q2.steps == STEP_BLOCK_FLASH and q2.flashSeat == 1 and q2.passes == 0 and choices(q2) == [tUse(m1.id, 1), PassFlash]),
      // 相手がパス → 自分は手札が無くパスしかない → 2 回続いたので終わり。BP 7000 対 2000: ブロックした側を破壊
      assert(q3.steps == STEP_MAIN2 and q3.board[1].field == [] and q3.board[1].hand == [m1] and q3.board[0].field == [{ ...a, tired: true }]),
      // 相手が使った (ロップ＝ヤーラ を BP+3000 → 5000) → 自分の番
      assert(u1.steps == STEP_BLOCK_FLASH and u1.flashSeat == 0 and u1.passes == 0 and choices(u1) == [tUse(m0.id, 1), PassFlash]),
      // 自分がパス → 相手は手札が無くパスしかない → 2 回続いたので終わり (使えるマジックがあっても、自分にもう 1 度は回らない)。
      // BP 4000 対 5000: アタックした側を破壊
      assert(u2.steps == STEP_MAIN2 and u2.board[0].field == [] and u2.board[0].hand == [m0]),
      assert(u2.board[1].field == [{ ...b, tired: true }] and u2.board[1].effects == [tLasting(m1, b, 3000)]),
      // 相手が使い、自分も使う (スカッドビースト を BP+3000 → 7000) → どちらもパスしかない → BP 7000 対 5000: ブロックした側を破壊
      assert(v2.steps == STEP_MAIN2 and v2.board[1].field == [] and v2.board[0].field == [{ ...a, tired: true }]),
      // 破壊されたスピリットが受けていた効果は無くなり [S 4-1-4]、残ったスピリットの効果は続く
      assert(v2.board[1].effects == [] and v2.board[0].effects == [tLasting(m0, a, 3000)]),
    }
  }

  // 使った後にもう一方がパスしても、続けてパスした数は 1 なので終わらず、使った席にもう 1 度権利が来る (ATTACK_FLASH と BLOCK_FLASH の両方)
  run flashAgainTest = {
    val a = tUnit(0, K_SCUD, 0, 1, false, false)
    val b = tUnit(1, K_ROP, 0, 1, false, false)
    val m0 = tCard(0, K_CLAW, 0)
    val n0 = tCard(0, K_CLAW, 1)
    val m1 = tCard(1, K_CLAW, 0)
    val n1 = tCard(1, K_CLAW, 1)
    val s0 = tGame(STEP_ATTACK, { ...tBoard(0), field: [a], hand: [m0, n0], coreReserve: 4 }, { ...tBoard(1), field: [b], hand: [m1, n1], coreReserve: 4 })
    val s1 = nextState(s0, Attack(a.card.id))
    // ブロック前: 席 1 が使う → 席 0 がパス → 席 1 にもう 1 度 → 席 1 がパス
    val x1 = nextState(nextState(s1, tUse(m1.id, 1)), CoreReserve(2))
    val x2 = nextState(x1, PassFlash)
    val x3 = nextState(x2, PassFlash)
    // ブロック後: 同じ
    val f0 = nextState(nextState(nextState(s1, PassFlash), PassFlash), BlockWith(b.card.id))
    val y1 = nextState(nextState(f0, tUse(m1.id, 1)), CoreReserve(2))
    val y2 = nextState(y1, PassFlash)
    val y3 = nextState(y2, PassFlash)
    // ブロック後: 席 1 がパス → 席 0 が使う → 席 1 がパス → 席 0 にもう 1 度 → 席 0 がパス
    val z1 = nextState(nextState(nextState(f0, PassFlash), tUse(m0.id, 1)), CoreReserve(2))
    val z2 = nextState(z1, PassFlash)
    val z3 = nextState(z2, PassFlash)
    all {
      assert(x1.steps == STEP_ATTACK_FLASH and x1.flashSeat == 0 and x1.passes == 0),
      assert(x2.steps == STEP_ATTACK_FLASH and x2.flashSeat == 1 and x2.passes == 1 and choices(x2) == [tUse(n1.id, 1), PassFlash]),
      assert(x3.steps == STEP_BLOCK),
      assert(y1.steps == STEP_BLOCK_FLASH and y1.flashSeat == 0 and y1.passes == 0),
      assert(y2.steps == STEP_BLOCK_FLASH and y2.flashSeat == 1 and y2.passes == 1 and choices(y2) == [tUse(n1.id, 1), PassFlash]),
      assert(y3.steps == STEP_MAIN2),
      assert(z1.steps == STEP_BLOCK_FLASH and z1.flashSeat == 1 and z1.passes == 0),
      assert(z2.steps == STEP_BLOCK_FLASH and z2.flashSeat == 0 and z2.passes == 1 and choices(z2) == [tUse(n0.id, 1), PassFlash]),
      assert(z3.steps == STEP_MAIN2),
    }
  }

  // 席 1 (P2) がアタックする時は、席 0 から始まる
  run flashSeatTest = {
    val a = tUnit(1, K_SCUD, 0, 1, false, false)
    val b = tUnit(0, K_ROP, 0, 1, false, false)
    val m = tCard(0, K_CLAW, 0)
    val k = tCard(1, K_CLAW, 0)
    val s0 = { ...tGame(STEP_ATTACK, { ...tBoard(0), field: [b], hand: [m], coreReserve: 2 }, { ...tBoard(1), field: [a], hand: [k], coreReserve: 2 }), player: 1, turn: 4 }
    val s1 = nextState(s0, Attack(a.card.id))
    val s2 = nextState(s1, PassFlash)
    val s3 = nextState(s2, PassFlash)
    val s4 = nextState(s3, BlockWith(b.card.id))
    all {
      assert(s1.steps == STEP_ATTACK_FLASH and s1.flashSeat == 0 and actor(s1) == 0 and choices(s1) == [tUse(m.id, 1), PassFlash]),
      assert(s2.steps == STEP_ATTACK_FLASH and s2.flashSeat == 1 and actor(s2) == 1 and choices(s2) == [tUse(k.id, 1), PassFlash]),
      assert(s3.steps == STEP_BLOCK and actor(s3) == 0),
      assert(s4.steps == STEP_BLOCK_FLASH and s4.flashSeat == 0 and actor(s4) == 0 and choices(s4) == [tUse(m.id, 1), PassFlash]),
    }
  }

  // アタックしているスピリットがフィールドからいなくなっていたら、ライフは減らない (rules/rule.qnt の「AI が決めた点」)
  run attackerGoneTest = {
    val a = tUnit(0, K_ROP, 0, 1, false, false)
    val m0 = tCard(0, K_CLAW, 0)
    val s0 = tGame(STEP_ATTACK, { ...tBoard(0), field: [a], hand: [m0], coreReserve: 1 }, tBoard(1))
    val s1 = nextState(s0, Attack(a.card.id))
    val s2 = nextState(s1, tUse(m0.id, 1))
    val s3 = nextState(s2, CoreCard({ id: a.card.id, n: 1 }))
    all {
      // 席 1 はパスしかない (選ばずに進む) → 席 0 の番
      assert(s1.steps == STEP_ATTACK_FLASH and s1.flashSeat == 0 and s1.passes == 1 and choices(s1) == [tUse(m0.id, 1), PassFlash]),
      assert(s2.steps == STEP_PAY and s2.payLeft == 2 and choices(s2) == [CoreReserve(1), CoreCard({ id: a.card.id, n: 1 })]),
      // アタックしているスピリットのコアで支払う → 消滅 → 解決の時にフィールドにいない
      assert(s3.board[0].field == [] and s3.board[1].life == 5 and s3.steps == STEP_MAIN2 and s3.winner == -1),
      assert(s3.board[0].trush == [a.card, m0] and not(s3.board[1].lifeLost)),
    }
  }

  // ブロックしたスピリットがいなくなっていた場合は、何もしない [S 8-1-5-2-1]
  run blockerGoneTest = {
    val a = tUnit(0, K_ROP, 0, 1, false, false)      // BP 2000
    val b = tUnit(1, K_SCUD, 0, 1, false, false)     // BP 4000
    val m1 = tCard(1, K_CLAW, 0)
    val s0 = tGame(STEP_ATTACK, { ...tBoard(0), field: [a] }, { ...tBoard(1), field: [b], hand: [m1], coreReserve: 1 })
    val s3 = nextState(nextState(nextState(s0, Attack(a.card.id)), PassFlash), BlockWith(b.card.id))
    val s4 = nextState(s3, tUse(m1.id, 1))
    val s5 = nextState(s4, CoreCard({ id: b.card.id, n: 1 }))
    all {
      assert(s3.steps == STEP_BLOCK_FLASH and s3.flashSeat == 1 and choices(s3) == [tUse(m1.id, 1), PassFlash]),
      assert(s4.steps == STEP_PAY and s4.payLeft == 2),
      // ブロックしたスピリットのコアで支払う → 消滅。BP は比べず、アタックした側は残る。ライフも減らない
      assert(s5.board[1].field == [] and s5.board[0].field == [{ ...a, tired: true }] and s5.board[1].life == 5),
      assert(s5.steps == STEP_MAIN2),
    }
  }

  // ================= カードの効果 =================

  // ---- ラライア: 「（ソウルコア）が置かれていないこのスピリットはアタックできない。」 ----
  run raraiaTest = {
    val noSoul = tUnit(0, K_RARAIA, 0, 3, false, false)
    val withSoul = tUnit(0, K_RARAIA, 1, 0, true, false)
    val a = tUnit(0, K_SCUD, 0, 1, false, false)
    val blocker = tUnit(1, K_RARAIA, 0, 1, false, false)
    all {
      assert(choices(tGame(STEP_ATTACK, { ...tBoard(0), field: [noSoul] }, tBoard(1))) == [EndStep]),
      assert(choices(tGame(STEP_ATTACK, { ...tBoard(0), field: [noSoul, withSoul] }, tBoard(1))) == [Attack(withSoul.card.id), EndStep]),
      // ブロックはできる
      assert(choices(nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [a] }, { ...tBoard(1), field: [blocker] }), Attack(a.card.id)))
        == [BlockWith(blocker.card.id), TakeLife]),
    }
  }

  // ---- ファルテックス: 『アタック中』BP+2000 / [Lv2]《真界放》『アタック時』「自分の手札が5枚以下なら、1枚ドローする。」 ----
  run faltexTest = {
    val f1 = tUnit(0, K_FAL, 0, 1, false, false)      // Lv1 BP 3000
    val f2 = tUnit(0, K_FAL, 1, 0, true, false)       // ソウルコア 1 個で Lv2 BP 4000
    val b = tUnit(1, K_SCUD, 0, 1, false, false)      // BP 4000
    val z = tGame(STEP_ATTACK, { ...tBoard(0), field: [f1] }, { ...tBoard(1), field: [b] })
    val s1 = nextState(z, Attack(f1.card.id))
    val s2 = nextState(s1, BlockWith(b.card.id))
    val h5 = [tCard(0, K_ROP, 0), tCard(0, K_ROP, 1), tCard(0, K_ROP, 2), tCard(0, K_SCUD, 0), tCard(0, K_SCUD, 1)]
    val h6 = h5.append(tCard(0, K_SCUD, 2))
    val y1 = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [f2], hand: h5 }, tBoard(1)), Attack(f2.card.id))
    val n1 = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [f2], hand: h6 }, tBoard(1)), Attack(f2.card.id))
    val l1 = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [f1], hand: h5 }, tBoard(1)), Attack(f1.card.id))
    all {
      // アタックしている間だけ BP+2000。選択肢の表示もアタック中の BP
      assert(unitBp(z, f1) == 3000 and s1.steps == STEP_BLOCK and unitBp(s1, s1.board[0].field[0]) == 5000),
      assert(describe(z, Attack(f1.card.id)) == { label: { text: "アタック: {card} #{1} (BP {0})", nums: [5000, f1.card.id] }, item: f1.card.id }),
      // BP 5000 対 4000: ブロックした側を破壊。バトルが終わると元の BP
      assert(s2.board[1].field == [] and s2.board[0].field == [{ ...f1, tired: true }]),
      assert(unitBp(s2, s2.board[0].field[0]) == 3000),
      // Lv2: 手札 5 枚 → 1 枚ドロー (デッキの一番上)。引いたカードは、その選択の評価値の入力では伏せる
      assert(y1.board[0].hand == h5.append(deckCards(0)[0]) and y1.board[0].deck.length() == DECK_SIZE - 1 and y1.board[0].fresh == 1),
      assert(tKinds(encode(y1, 0), 0) == [K_ROP, K_ROP, K_ROP, K_SCUD, K_SCUD, 0]),
      assert(y1.board[1].life == 4),
      // 手札 6 枚: ドローしない
      assert(n1.board[0].hand == h6 and n1.board[0].fresh == 0 and n1.board[1].life == 4),
      // Lv1 では発揮しない
      assert(l1.board[0].hand == h5),
    }
  }

  // ---- 《継召》と 真紅の刀華リテニア の『召喚時』 ----
  run riteniaSummonTest = {
    val c = tCard(0, K_RITE, 0)
    val r1 = tCard(0, K_ROP, 0)
    val r2 = tCard(0, K_ROP, 1)
    val cl = tCard(0, K_CLAW, 0)
    val rp = tCard(0, K_RIPPER, 0)
    val o1 = tUnit(1, K_SCUD, 0, 2, false, false)    // Lv2 BP 6000
    val o2 = tUnit(1, K_ZEKU, 0, 1, false, false)    // Lv1 BP 8000
    val p0 = { ...tBoard(0), hand: [c], trush: [r1, rp, r2, cl], coreReserve: 8 }
    val p1 = { ...tBoard(1), field: [o1, o2] }
    val s0 = tGame(STEP_MAIN1, p0, p1)
    val s1 = nextState(s0, Play(c.id))
    val placed = { card: c, cores: 1, soul: false, tired: false }
    // 除外しない: コスト 6。指定する BP は 4000 以下 → 相手にいない
    val a1 = nextState(s1, PickDone)
    val a4 = nextState(nextState(nextState(a1, CoreReserve(6)), CoreReserve(1)), PutDone)
    // 系統「紅雲」の ロップ＝ヤーラ を 2 枚除外: コスト 6 - 2 = 4。指定する BP は 4000 + 2000 × 2 = 8000 以下
    val b1 = nextState(s1, Pick(r1.id))
    val b2 = nextState(b1, Pick(r2.id))
    val b3 = nextState(b2, CoreReserve(4))
    val b4 = nextState(b3, CoreReserve(1))
    val b5 = nextState(b4, PutDone)
    val b6 = nextState(b5, Pick(o2.card.id))
    // 系統「風牙」の ブレイククロー を除外: 軽減はされるが、指定する BP は増えない
    val c1 = nextState(s1, Pick(cl.id))
    val c2 = nextState(c1, PickDone)
    val c5 = nextState(nextState(nextState(c2, CoreReserve(5)), CoreReserve(1)), PutDone)
    // コア 6 個: コスト 6 + 最低の Lv コスト 1 に足りない間は、除外を終えられない
    val poor = tGame(STEP_MAIN1, { ...p0, coreReserve: 6 }, p1)
    val poor1 = nextState(poor, Play(c.id))
    all {
      assert(choices(s0) == [Play(c.id), EndStep]),
      assert(describe(s0, Play(c.id)) == { label: { text: "召喚: {card} (継召の前のコスト {0})", nums: [6] }, item: c.id }),
      // 除外できるのは、赤の軽減シンボルに色が合う EX シンボルのカード (緑の ラピッドリッパー は選べない)。同じ種類は 1 つにまとめる
      assert(s1.steps == STEP_ASK and s1.ask == A_KEISHO and actor(s1) == 0 and s1.user == 0 and s1.pending == [c]),
      assert(choices(s1) == [Pick(r1.id), Pick(cl.id), PickDone]),
      assert(describe(s1, Pick(r1.id)) == { label: { text: "継召: トラッシュの {card} を除外", nums: [] }, item: r1.id }),
      assert(describe(s1, PickDone) == { label: { text: "継召: 除外はここまで (支払うコスト {0})", nums: [6] }, item: -1 }),
      assert(a1.steps == STEP_PAY and a1.payLeft == 6 and a1.board[0].removed == [] and a1.board[0].trush == [r1, rp, r2, cl]),
      assert(a4.steps == STEP_MAIN1 and a4.board[1].field == [o1, o2] and a4.board[0].field == [placed]),
      assert(a4.board[0].coreReserve == 1 and a4.board[0].coreTrash == 6),
      // 除外したカードはトラッシュを出て、除外の置き場へ
      assert(b1.steps == STEP_ASK and b1.exList == [r1] and b1.board[0].removed == [r1] and b1.board[0].trush == [rp, r2, cl]),
      assert(choices(b1) == [Pick(r2.id), Pick(cl.id), PickDone]),
      assert(describe(b1, PickDone) == { label: { text: "継召: 除外はここまで (支払うコスト {0})", nums: [5] }, item: -1 }),
      // 2 枚目: 軽減シンボルの数 (2) に届いたので、これ以上は除外できない [S 12-2-1-3-2-1] → 選ばずに支払いへ
      assert(b2.steps == STEP_PAY and b2.payLeft == 4 and b2.exList == [r1, r2] and b2.board[0].trush == [rp, cl]),
      assert(b3.steps == STEP_PLACE and choices(b3) == [CoreReserve(1), CoreReserve(2), CoreReserve(3), CoreReserve(4)]),
      assert(choices(b4) == [CoreReserve(1), CoreReserve(2), CoreReserve(3), PutDone]),
      assert(b5.steps == STEP_ASK and b5.ask == A_DESTROY and b5.askN == 8000 and actor(b5) == 0),
      assert(choices(b5) == [Pick(o1.card.id), Pick(o2.card.id)]),
      assert(describe(b5, Pick(o2.card.id)) == { label: { text: "指定: {card} #{1} (BP {0}) を破壊", nums: [8000, o2.card.id] }, item: o2.card.id }),
      // 破壊: カードは持ち主のトラッシュ、コアは持ち主のリザーブ
      assert(b6.steps == STEP_MAIN1 and b6.board[1].field == [o1] and b6.board[1].trush == [o2.card] and b6.board[1].coreReserve == 1),
      assert(b6.user == -1 and b6.exList == [] and b6.ask == A_NONE and b6.askUnit == -1 and b6.board[0].removed == [r1, r2]),
      assert(b6.board[0].field == [placed] and b6.board[0].coreReserve == 3 and b6.board[0].coreTrash == 4),
      assert(choices(c1) == [Pick(r1.id), PickDone]),
      assert(c2.steps == STEP_PAY and c2.payLeft == 5 and c2.exList == [cl]),
      assert(c5.steps == STEP_MAIN1 and c5.board[1].field == [o1, o2] and c5.board[0].removed == [cl]),
      assert(choices(poor) == [Play(c.id), EndStep] and choices(poor1) == [Pick(r1.id), Pick(cl.id)]),
      assert(choices(nextState(poor1, Pick(r1.id))) == [Pick(r2.id), Pick(cl.id), PickDone]),
      // 除外しても足りない時は召喚できない (コア 4 個: コスト 4 + 1 に足りない)
      assert(choices(tGame(STEP_MAIN1, { ...p0, coreReserve: 4 }, p1)) == [EndStep]),
      // トラッシュに除外できるカードが無ければ、選ぶ所は出ない
      assert(nextState(tGame(STEP_MAIN1, { ...p0, trush: [rp] }, p1), Play(c.id)).steps == STEP_PAY),
      // 画面: 除外の置き場 (5 番目) に出る
      assert(view(b6, 1).sides[0].zones[4].name == "除外" and view(b6, 1).sides[0].zones[4].items.length() == 2),
    }
  }

  // ---- 真紅の刀華リテニア [Lv2]《真界放》『自分のエンドステップ』「自分のトラッシュの（ソウルコア）以外のコア1個をこのスピリットに置ける。」 ----
  run riteniaEndTest = {
    val r = tUnit(0, K_RITE, 0, 3, false, false)     // コア 3 個で Lv2
    val r2 = tUnit(0, K_RITE, 1, 0, true, false)     // ソウルコア 1 個で Lv2
    val lv1 = tUnit(0, K_RITE, 0, 2, false, false)   // Lv1
    val s1 = nextState(tGame(STEP_MAIN2, { ...tBoard(0), field: [r], coreTrash: 2 }, tBoard(1)), EndStep)
    val y = nextState(s1, Yes)
    val n = nextState(s1, No)
    val two = nextState(tGame(STEP_MAIN2, { ...tBoard(0), field: [r, r2], coreTrash: 1 }, tBoard(1)), EndStep)
    val two1 = nextState(two, No)
    val two2 = nextState(two1, Yes)
    val opp = tUnit(1, K_RITE, 0, 3, false, false)
    all {
      assert(s1.steps == STEP_ASK and s1.ask == A_RITENIA and actor(s1) == 0 and s1.askUnit == r.card.id and s1.player == 0),
      assert(choices(s1) == [Yes, No]),
      assert(describe(s1, Yes) == { label: { text: "トラッシュのコア 1 個を {card} #{0} に置く", nums: [r.card.id] }, item: r.card.id }),
      assert(describe(s1, No) == { label: { text: "コアを置かない", nums: [] }, item: -1 }),
      // 置く: トラッシュのコア 1 個がスピリットの上へ。その後、相手のターン
      assert(y.player == 1 and y.steps == STEP_MAIN1 and y.board[0].field == [{ ...r, cores: 4 }] and y.board[0].coreTrash == 1),
      assert(n.player == 1 and n.steps == STEP_MAIN1 and n.board[0].field == [r] and n.board[0].coreTrash == 2),
      // Lv1 では発揮しない。トラッシュにコアが無い時、ソウルコアしか無い時も選ぶ所は出ない
      assert(nextState(tGame(STEP_MAIN2, { ...tBoard(0), field: [lv1], coreTrash: 2 }, tBoard(1)), EndStep).player == 1),
      assert(nextState(tGame(STEP_MAIN2, { ...tBoard(0), field: [r], coreTrashSoul: true }, tBoard(1)), EndStep).player == 1),
      // 相手のエンドステップには発揮しない (『自分のエンドステップ』)
      assert(nextState(tGame(STEP_MAIN2, { ...tBoard(0), coreTrash: 2 }, { ...tBoard(1), field: [opp], coreTrash: 2 }), EndStep).player == 1),
      // 2 体いる時は、フィールドに置いた順に 1 体ずつ選ぶ。1 体目で置かなければ、2 体目に置ける
      assert(two.askUnit == r.card.id and two1.steps == STEP_ASK and two1.askUnit == r2.card.id and two1.player == 0),
      assert(two2.player == 1 and two2.board[0].field == [r, { ...r2, cores: 1 }] and two2.board[0].coreTrash == 0),
      // 1 体目で置いてトラッシュのコアが無くなれば、2 体目は選ばない
      assert(nextState(two, Yes).player == 1 and nextState(two, Yes).board[0].field == [{ ...r, cores: 4 }, r2]),
    }
  }

  // ---- 轟風ヴァルディガイヤー: 【激突】/ [Lv2]「BP5000以下の相手のスピリットにブロックされた時、このスピリットを回復させる。」 ----
  run valdiTest = {
    val v1 = tUnit(0, K_VAL, 0, 1, false, false)       // Lv1 BP 7000
    val v2 = tUnit(0, K_VAL, 1, 4, false, false)       // Lv2 BP 10000
    val b = tUnit(1, K_ROP, 0, 1, false, false)        // BP 2000
    val big = tUnit(1, K_SCUD, 0, 2, false, false)     // Lv2 BP 6000
    val tiredB = { ...b, tired: true }
    val s1 = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [v1] }, { ...tBoard(1), field: [b, big] }), Attack(v1.card.id))
    val s2 = nextState(s1, BlockWith(b.card.id))
    val one = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [v1] }, { ...tBoard(1), field: [b] }), Attack(v1.card.id))
    val t1 = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [v1] }, { ...tBoard(1), field: [tiredB] }), Attack(v1.card.id))
    val u1 = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [v2] }, { ...tBoard(1), field: [b, big] }), Attack(v2.card.id))
    val u2 = nextState(u1, BlockWith(b.card.id))
    val u3 = nextState(u1, BlockWith(big.card.id))
    all {
      // 【激突】「相手のスピリットすべては、可能ならブロックする。」: ブロックできるスピリットがいれば「ブロックしない」は選べない
      assert(s1.steps == STEP_BLOCK and choices(s1) == [BlockWith(b.card.id), BlockWith(big.card.id)]),
      // 1 体だけなら、選ばずにブロックへ進む (BP 7000 対 2000)
      assert(one.board[1].field == [] and one.board[1].life == 5 and one.board[0].field == [{ ...v1, tired: true }]),
      // ブロックできるスピリットがいなければ、ライフが減る
      assert(t1.board[1].life == 4 and t1.board[1].field == [tiredB]),
      // Lv1: BP 5000 以下にブロックされても回復しない
      assert(s2.board[0].field == [{ ...v1, tired: true }] and s2.board[1].field == [big] and s2.steps == STEP_MAIN2),
      // Lv2: BP 5000 以下にブロックされた時に回復 → バトルの後、続けてアタックできる
      assert(u1.steps == STEP_BLOCK and choices(u1) == [BlockWith(b.card.id), BlockWith(big.card.id)]),
      assert(u2.board[0].field == [v2] and u2.board[1].field == [big] and u2.steps == STEP_ATTACK),
      assert(choices(u2) == [Attack(v2.card.id), EndStep]),
      // Lv2 でも、BP 5000 を超えるスピリットにブロックされた時は回復しない
      assert(u3.board[0].field == [{ ...v2, tired: true }] and u3.board[1].field == [b] and u3.steps == STEP_MAIN2),
    }
  }

  // ---- 煉凰ゼクーガ: 【ソウル覚醒】『アタック時』/ [Lv2]「バトル終了時、相手のライフのコア1個をリザーブに置く。」 ----
  run zekuTest = {
    val z1 = tUnit(0, K_ZEKU, 0, 1, false, false)      // Lv1 BP 8000
    val zs = tUnit(0, K_ZEKU, 0, 0, true, false)       // ソウルコア 1 個で Lv2 BP 11000
    val ra = tUnit(0, K_RARAIA, 0, 0, true, false)
    // ソウルコアがトラッシュにある
    val s1 = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [z1], coreTrashSoul: true }, tBoard(1)), Attack(z1.card.id))
    val y = nextState(s1, Yes)
    val y2 = nextState(y, Attack(z1.card.id))
    val n = nextState(s1, No)
    // ソウルコアがほかのスピリットの上にある
    val f0 = tGame(STEP_ATTACK, { ...tBoard(0), field: [ra, z1] }, tBoard(1))
    val f2 = nextState(nextState(f0, Attack(z1.card.id)), Yes)
    // ソウルコアがリザーブにある / このスピリットの上にある
    val g1 = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [z1], coreReserveSoul: true }, tBoard(1)), Attack(z1.card.id))
    val h1 = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [zs] }, tBoard(1)), Attack(zs.card.id))
    val k1 = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [zs] }, { ...tBoard(1), life: 2 }), Attack(zs.card.id))
    // このターンに【ソウル覚醒】を使った後 (ソウルコアはまたトラッシュにある)
    val aw = nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [z1], coreTrashSoul: true, awake: true }, tBoard(1)), Attack(z1.card.id))
    // ブロックされた時
    val ob = tUnit(1, K_ZEKU, 0, 5, false, false)      // Lv2 BP 11000
    val weak = tUnit(1, K_ROP, 0, 1, false, false)     // BP 2000
    val q2 = nextState(nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [zs] }, { ...tBoard(1), field: [ob] }), Attack(zs.card.id)),
                       BlockWith(ob.card.id))
    val w2 = nextState(nextState(tGame(STEP_ATTACK, { ...tBoard(0), field: [zs] }, { ...tBoard(1), field: [weak] }), Attack(zs.card.id)),
                       BlockWith(weak.card.id))
    all {
      // 「置ける」: 使うかを選ぶ
      assert(s1.steps == STEP_ASK and s1.ask == A_AWAKE and actor(s1) == 0 and s1.attacker == z1.card.id and choices(s1) == [Yes, No]),
      assert(describe(s1, Yes) == { label: { text: "【ソウル覚醒】: ソウルコアを {card} #{0} に置いて回復させる", nums: [z1.card.id] }, item: z1.card.id }),
      assert(describe(s1, No) == { label: { text: "【ソウル覚醒】を使わない", nums: [] }, item: -1 }),
      // 使う: ソウルコアがトラッシュからこのスピリットへ → Lv2 (真界放)、回復。
      // ブロックされずライフ 5 → 4、バトル終了時の効果で 4 → 3 (減ったコアは相手のリザーブへ)。回復しているので続けてアタックできる
      assert(y.steps == STEP_ATTACK and y.board[0].field == [{ ...z1, soul: true }] and not(y.board[0].coreTrashSoul)),
      assert(y.board[0].awake and y.board[0].zeku and y.board[1].life == 3 and y.board[1].coreReserve == 2 and y.board[1].lifeLost),
      assert(choices(y) == [Attack(z1.card.id), EndStep]),
      // 2 回目のアタック: 【ソウル覚醒】は選ばない (ターンに 1 回。ソウルコアもこのスピリットの上)。バトル終了時の効果もターンに 1 回
      assert(y2.steps == STEP_MAIN2 and y2.board[1].life == 2 and y2.board[0].field == [{ ...z1, soul: true, tired: true }]),
      // 使わない: 疲労のまま Lv1。バトル終了時の効果 (Lv2) も発揮しない。使っていないので awake は付かない
      assert(n.steps == STEP_MAIN2 and n.board[0].field == [{ ...z1, tired: true }] and n.board[0].coreTrashSoul),
      assert(not(n.board[0].awake) and not(n.board[0].zeku) and n.board[1].life == 4),
      // ほかのスピリットの上のソウルコアを置く: 取られた ラライア はコアが最低の Lv コストより少なくなり消滅
      assert(choices(f0) == [Attack(ra.card.id), Attack(z1.card.id), EndStep]),
      assert(f2.board[0].field == [{ ...z1, soul: true }] and f2.board[0].trush == [ra.card] and f2.board[1].life == 3),
      // リザーブのソウルコアは置けない (フィールド/トラッシュ): 選ぶ所は出ない
      assert(g1.steps == STEP_MAIN2 and g1.board[1].life == 4 and g1.board[0].coreReserveSoul),
      // このスピリットの上にある時も出ない。Lv2 なのでバトル終了時の効果は発揮する
      assert(h1.steps == STEP_MAIN2 and h1.board[1].life == 3 and h1.board[0].zeku and not(h1.board[0].awake)),
      // バトル終了時の効果でライフが 0 → 勝ち
      assert(k1.steps == STEP_OVER and k1.winner == 0 and k1.board[1].life == 0 and k1.attacker == -1),
      // 【ソウル覚醒】はターンに 1 回: 使った後は、ソウルコアがトラッシュにあっても選ぶ所は出ない
      assert(aw.steps == STEP_MAIN2 and aw.board[0].coreTrashSoul and aw.board[1].life == 4 and aw.board[0].field == [{ ...z1, tired: true }]),
      // ブロックされ、BP が同じで両方破壊: フィールドにいないので、バトル終了時の効果は発揮しない
      assert(q2.board[0].field == [] and q2.board[1].field == [] and q2.board[1].life == 5 and not(q2.board[0].zeku)),
      // ブロックされても、フィールドに残っていれば発揮する
      assert(w2.board[1].field == [] and w2.board[1].life == 4 and w2.board[0].zeku),
    }
  }

  // ---- 獅龍王レオン・ハウル: 『召喚時』「BP4000以下の自分と相手のスピリット合計5体を指定する。それらを破壊する。
  //      破壊したスピリット1体につき、1枚ドローする。」/ [Lv2]『アタック中』BP+4000 ----
  run leonTest = {
    val c = tCard(0, K_LEON, 0)
    val own1 = tUnit(0, K_ROP, 0, 1, false, false)       // BP 2000
    val own2 = tUnit(0, K_RARAIA, 0, 1, false, false)    // BP 1000
    val own3 = tUnit(0, K_ROP, 1, 1, false, false)       // own1 と同じ内容
    val o1 = tUnit(1, K_ROP, 0, 1, false, false)         // BP 2000
    val o2 = tUnit(1, K_SCUD, 0, 1, false, false)        // BP 4000
    val o3 = tUnit(1, K_SCUD, 1, 2, false, false)        // Lv2 BP 6000
    val o4 = tUnit(1, K_RARAIA, 0, 1, false, false)      // BP 1000
    val leon = { card: c, cores: 1, soul: false, tired: false }
    // 4 体 (自分 2 + 相手 2): 5 体以下なので全部を指定する (自分のスピリットも [L Q31889])
    // コスト 8 - 赤のシンボル 2 つ = 6
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [c], field: [own1, own2], coreReserve: 12 }, { ...tBoard(1), field: [o1, o2, o3] })
    val s3 = nextState(nextState(nextState(nextState(s0, Play(c.id)), CoreReserve(6)), CoreReserve(1)), PutDone)
    // 6 体 (自分 3 + 相手 3): 5 体を選ぶ。コスト 8 - 3 = 5
    val t0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [c], field: [own1, own3, own2], coreReserve: 12 }, { ...tBoard(1), field: [o1, o2, o4] })
    val t3 = nextState(nextState(nextState(nextState(t0, Play(c.id)), CoreReserve(5)), CoreReserve(1)), PutDone)
    val t4 = nextState(t3, Pick(own1.card.id))
    val t7 = nextState(nextState(nextState(t4, Pick(own3.card.id)), Pick(o1.card.id)), Pick(o2.card.id))
    val t8 = nextState(t7, Pick(o4.card.id))
    val lv2 = tUnit(0, K_LEON, 0, 5, false, false)
    val z = tGame(STEP_ATTACK, { ...tBoard(0), field: [lv2, leon] }, tBoard(1))
    all {
      assert(s3.steps == STEP_MAIN1 and s3.board[0].field == [leon] and s3.board[0].trush == [own1.card, own2.card]),
      assert(s3.board[1].field == [o3] and s3.board[1].trush == [o1.card, o2.card] and s3.board[1].coreReserve == 2),
      // 破壊した 4 体ぶん、4 枚ドロー。引いたカードは、その選択の評価値の入力では伏せる
      assert(s3.board[0].hand == deckCards(0).slice(0, 4) and s3.board[0].deck.length() == DECK_SIZE - 4 and s3.board[0].fresh == 4),
      assert(tKinds(encode(s3, 0), 0) == [0, 0, 0, 0]),
      // コア: 12 - 支払い 6 - 乗せた 1 + 破壊された 2 体の上の 2 個
      assert(s3.board[0].coreReserve == 7 and s3.board[0].coreTrash == 6),
      // 6 体いる時: 自分のスピリットと相手のスピリットから、1 体ずつ 5 回選ぶ
      assert(t3.steps == STEP_ASK and t3.ask == A_LEON and t3.askN == 4000 and actor(t3) == 0),
      assert(choices(t3) == [Pick(own1.card.id), Pick(own3.card.id), Pick(own2.card.id), Pick(o1.card.id), Pick(o2.card.id), Pick(o4.card.id)]),
      assert(t4.picked == [own1.card.id]),
      assert(choices(t4) == [Pick(own3.card.id), Pick(own2.card.id), Pick(o1.card.id), Pick(o2.card.id), Pick(o4.card.id)]),
      assert(t7.picked.length() == 4 and choices(t7) == [Pick(own2.card.id), Pick(o4.card.id)]),
      // 5 体目を選ぶと、まとめて破壊し、5 枚ドロー
      assert(t8.steps == STEP_MAIN1 and t8.board[0].field == [own2, leon] and t8.board[1].field == []),
      assert(t8.board[0].hand.length() == 5 and t8.board[0].fresh == 5 and t8.picked == [] and t8.ask == A_NONE),
      assert(t8.board[1].trush == [o1.card, o2.card, o4.card] and t8.board[0].trush == [own1.card, own3.card]),
      // [Lv2]『アタック中』BP+4000 (Lv1 は増えない)
      assert(unitBp(z, lv2) == 10000 and unitBp({ ...z, attacker: lv2.card.id }, lv2) == 14000),
      assert(unitBp({ ...z, attacker: leon.card.id }, leon) == 7000),
    }
  }

  // ---- ラピッドリッパー [フラッシュ]「回復状態の相手のスピリット1体を、相手が指定する。それを疲労させる。」 ----
  run ripperTest = {
    val m = tCard(0, K_RIPPER, 0)
    val o1 = tUnit(1, K_ROP, 0, 1, false, false)
    val o2 = tUnit(1, K_SCUD, 0, 1, false, false)
    val o3 = tUnit(1, K_SCUD, 1, 1, false, true)     // 疲労状態
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 3, coreReserveSoul: true }, { ...tBoard(1), field: [o1, o2, o3] })
    val s2 = nextState(nextState(s0, tUse(m.id, 1)), CoreReserve(3))
    val s3 = nextState(s2, Pick(o2.card.id))
    val none = nextState(nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 3 }, { ...tBoard(1), field: [o3] }), tUse(m.id, 1)),
                         CoreReserve(3))
    all {
      // 軽減シンボルは緑 (フィールドの赤のシンボルでは減らない)。《ソウルマジック：緑》は、緑のシンボルがフィールドに無いので使えない
      assert(choices(s0) == [tUse(m.id, 1), EndStep]),
      // 指定するのは相手 (席 1)。回復状態のスピリットだけ
      assert(s2.steps == STEP_ASK and s2.ask == A_TIRE and actor(s2) == 1 and s2.user == 0),
      assert(choices(s2) == [Pick(o1.card.id), Pick(o2.card.id)]),
      assert(describe(s2, Pick(o2.card.id)) == { label: { text: "指定: {card} #{0} を疲労させる", nums: [o2.card.id] }, item: o2.card.id }),
      assert(s3.steps == STEP_MAIN1 and actor(s3) == 0 and s3.board[1].field == [o1, { ...o2, tired: true }, o3]),
      assert(s3.board[0].trush == [m] and s3.board[0].coreTrash == 3),
      // 回復状態のスピリットがいなければ、何も起きない
      assert(none.steps == STEP_MAIN1 and none.board[1].field == [o3] and none.board[0].trush == [m]),
    }
  }

  // ---- 《ソウルマジック》と フレイムハリケーン [フラッシュ]「BP7000以下の相手のスピリット1体を指定する。それを破壊する。
  //      このターンに自分のライフが減っていたなら、かわりに指定するBPを10000以下にする。」 ----
  run soulMagicTest = {
    val m = tCard(0, K_HURR, 0)
    val r = tUnit(0, K_ROP, 0, 1, false, false)
    val rs = tUnit(0, K_ROP, 0, 0, true, false)      // ソウルコアだけが乗っている
    val o1 = tUnit(1, K_VAL, 0, 1, false, false)     // BP 7000
    val o2 = tUnit(1, K_ZEKU, 0, 1, false, false)    // BP 8000
    val p1 = { ...tBoard(1), field: [o1, o2] }
    // コアは ロップ＝ヤーラ の上の 1 個とリザーブのソウルコアだけ: コスト 6 - 1 = 5 は支払えないが、《ソウルマジック》では使える
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [r], coreReserveSoul: true }, p1)
    val s1 = nextState(s0, tSoul(m.id, 1))
    val q0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [rs] }, p1)
    val q1 = nextState(q0, tSoul(m.id, 1))
    val l1 = nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [r], coreReserveSoul: true, lifeLost: true }, p1), tSoul(m.id, 1))
    all {
      assert(choices(s0) == [tSoul(m.id, 1), MoveDown(r.card.id), MoveUpSoul(r.card.id), Swap(r.card.id), EndStep]),
      assert(describe(s0, tSoul(m.id, 1))
        == { label: { text: "使用 [フラッシュ]: {card} (ソウルマジック。ソウルコア 1 個)", nums: [5] }, item: m.id }),
      // ソウルコア 1 個がトラッシュへ。BP 7000 以下は 1 体だけなので選ばずに破壊。マジックはトラッシュへ
      assert(s1.steps == STEP_MAIN1 and s1.board[1].field == [o2] and s1.board[1].trush == [o1.card] and s1.board[1].coreReserve == 1),
      assert(s1.board[0].coreTrashSoul and not(s1.board[0].coreReserveSoul) and s1.board[0].coreTrash == 0 and s1.board[0].trush == [m]),
      assert(s1.board[0].field == [r] and s1.user == -1),
      // コアでも支払えるなら、両方の使い方が選べる
      assert(choices(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [r], coreReserveSoul: true, coreReserve: 4 }, p1))
        == [tUse(m.id, 1), tSoul(m.id, 1), MoveDown(r.card.id), MoveUp(r.card.id), MoveUpSoul(r.card.id), Swap(r.card.id), EndStep]),
      // 赤のシンボルがフィールドに無ければ使えない。ソウルコアがトラッシュにある時も使えない
      assert(choices(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserveSoul: true }, p1)) == [EndStep]),
      assert(choices(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [r], coreTrashSoul: true }, p1)) == [MoveDown(r.card.id), EndStep]),
      // ソウルコアが、赤のシンボルを持つただ 1 体の上にある: 使える。支払いでそのスピリットは消滅する [SM page11 コスト Q4]
      assert(choices(q0) == [tSoul(m.id, 1), MoveDownSoul(rs.card.id), EndStep]),
      assert(q1.board[0].field == [] and q1.board[0].trush == [rs.card, m] and q1.board[0].coreTrashSoul and q1.board[1].field == [o2]),
      // このターンに自分のライフが減っていたなら BP 10000 以下: 2 体から選ぶ
      assert(l1.steps == STEP_ASK and l1.ask == A_DESTROY and l1.askN == 10000 and choices(l1) == [Pick(o1.card.id), Pick(o2.card.id)]),
    }
  }

  // ---- フレイムストーム [フラッシュ]「BP合計7000まで相手のスピリット3体までを指定する。それらを破壊する。
  //      このターンに自分のライフが減っていたなら、かわりに指定するBPを合計10000までにする。」 ----
  run stormTest = {
    val m = tCard(0, K_STORM, 0)
    val o1 = tUnit(1, K_ROP, 0, 1, false, false)      // BP 2000
    val o2 = tUnit(1, K_ROP, 1, 1, false, false)      // BP 2000 (o1 と同じ内容)
    val o3 = tUnit(1, K_SCUD, 0, 1, false, false)     // BP 4000
    val o4 = tUnit(1, K_ZEKU, 0, 1, false, false)     // BP 8000
    val o5 = tUnit(1, K_RARAIA, 0, 1, false, false)   // BP 1000
    val o6 = tUnit(1, K_RARAIA, 1, 1, false, false)   // BP 1000 (o5 と同じ内容)
    val p1 = { ...tBoard(1), field: [o1, o2, o3, o4] }
    val s1 = nextState(nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 6 }, p1), tUse(m.id, 1)), CoreReserve(6))
    val s2 = nextState(s1, Pick(o3.card.id))
    val s3 = nextState(s2, Pick(o1.card.id))
    val z1 = nextState(s1, PickDone)
    val l1 = nextState(nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 6, lifeLost: true }, p1), tUse(m.id, 1)),
                       CoreReserve(6))
    // 3 体まで: 2000 + 2000 + 1000 を選ぶと、合計は 7000 に届かないが 4 体目は選べない
    val three = nextState(nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 6 }, { ...tBoard(1), field: [o1, o2, o5, o6] }),
                                    tUse(m.id, 1)), CoreReserve(6))
    val three2 = nextState(nextState(three, Pick(o1.card.id)), Pick(o2.card.id))
    val three3 = nextState(three2, Pick(o5.card.id))
    all {
      // BP 8000 のスピリットは合計 7000 に入らない。同じ内容の 2 体も、1 体ずつ選択肢に出る
      assert(s1.steps == STEP_ASK and s1.ask == A_STORM and s1.askN == 7000 and actor(s1) == 0),
      assert(choices(s1) == [Pick(o1.card.id), Pick(o2.card.id), Pick(o3.card.id), PickDone]),
      assert(describe(s1, PickDone) == { label: { text: "指定はここまで ({0} 体を破壊)", nums: [0] }, item: -1 }),
      // 4000 を選んだ残りは 3000
      assert(s2.picked == [o3.card.id] and choices(s2) == [Pick(o1.card.id), Pick(o2.card.id), PickDone]),
      // 2000 を選んだ残りは 1000。もう 1 体の 2000 は入らないので、選ばずに進んで 2 体を破壊
      assert(s3.steps == STEP_MAIN1 and s3.board[1].field == [o2, o4] and s3.board[1].trush == [o3.card, o1.card]),
      assert(s3.board[1].coreReserve == 2 and s3.board[0].trush == [m] and s3.picked == []),
      // 「まで」なので 0 体でもよい [S 9-3-2-1]
      assert(z1.steps == STEP_MAIN1 and z1.board[1].field == [o1, o2, o3, o4] and z1.board[0].trush == [m]),
      // このターンに自分のライフが減っていたなら合計 10000 まで
      assert(l1.askN == 10000 and choices(l1) == [Pick(o1.card.id), Pick(o2.card.id), Pick(o3.card.id), Pick(o4.card.id), PickDone]),
      assert(choices(three) == [Pick(o1.card.id), Pick(o2.card.id), Pick(o5.card.id), Pick(o6.card.id), PickDone]),
      assert(three2.picked == [o1.card.id, o2.card.id] and choices(three2) == [Pick(o5.card.id), Pick(o6.card.id), PickDone]),
      assert(three3.steps == STEP_MAIN1 and three3.board[1].field == [o6] and three3.board[1].trush == [o1.card, o2.card, o5.card]),
    }
  }

  // ---- ブレイククロー [メイン]「…その後、疲労状態の自分の赤のスピリットがいるなら、
  //      自分のトラッシュの（ソウルコア）以外のコア1個をリザーブに置く。」 ----
  run clawMainTest = {
    val m = tCard(0, K_CLAW, 0)
    val tiredScud = tUnit(0, K_SCUD, 0, 1, false, true)
    val freshScud = tUnit(0, K_SCUD, 0, 1, false, false)
    val tiredRa = tUnit(0, K_RARAIA, 0, 1, false, true)
    // コスト 3 - 赤のシンボル 1 つ = 2
    val s2 = nextState(nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [tiredScud], coreReserve: 3 }, tBoard(1)), tUse(m.id, 0)),
                       CoreReserve(2))
    val n2 = nextState(nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [freshScud], coreReserve: 3 }, tBoard(1)), tUse(m.id, 0)),
                       CoreReserve(2))
    val v2 = nextState(nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [tiredRa], coreReserve: 1 }, tBoard(1)), tUse(m.id, 0)),
                       CoreCard({ id: tiredRa.card.id, n: 1 }))
    val soulOnly = nextState(nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m],
                                                         field: [tUnit(0, K_SCUD, 0, 1, false, true), tUnit(0, K_SCUD, 1, 1, false, true)],
                                                         coreReserveSoul: true }, tBoard(1)), tUse(m.id, 0)), SoulReserve)
    all {
      // ネクサスは無いので前半は何もしない。「その後」の後ろは解決する [S 5-19-1]:
      // 支払った 2 個のうち 1 個がトラッシュからリザーブへ
      assert(s2.steps == STEP_MAIN1 and s2.board[0].coreTrash == 1 and s2.board[0].coreReserve == 2 and s2.board[0].trush == [m]),
      // 疲労状態の赤のスピリットがいなければ、コアは動かない
      assert(n2.steps == STEP_MAIN1 and n2.board[0].coreTrash == 2 and n2.board[0].coreReserve == 1),
      // 支払いで消滅した疲労状態の赤のスピリットも参照できる [L Q31547]
      assert(v2.steps == STEP_MAIN1 and v2.board[0].field == [] and v2.board[0].trush == [tiredRa.card, m]),
      assert(v2.board[0].coreTrash == 1 and v2.board[0].coreReserve == 1 and not(v2.vanRed)),
      // トラッシュにソウルコアしか無ければ、コアは動かない (コスト 3 - 2 = 1 をリザーブのソウルコアで支払った)
      assert(soulOnly.steps == STEP_MAIN1 and soulOnly.board[0].coreTrashSoul and soulOnly.board[0].coreTrash == 0),
      assert(soulOnly.board[0].coreReserve == 0 and soulOnly.board[0].field.length() == 2 and soulOnly.board[0].trush == [m]),
    }
  }

  // ---- ハートアロー [メイン]: 【レッドステラ】を持つスピリットがいないので、何も起きない (コストは支払う)。ネクサスがある時は nexus_test.qnt ----
  run arrowMainTest = {
    val m = tCard(0, K_ARROW, 0)
    val t = tUnit(0, K_SCUD, 0, 1, false, true)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [t], coreReserve: 2 }, tBoard(1))
    val s1 = nextState(nextState(s0, tUse(m.id, 0)), CoreReserve(2))
    all {
      assert(choices(s0) == [tUse(m.id, 0), tUse(m.id, 1), MoveDown(t.card.id), MoveUp(t.card.id), EndStep]),
      assert(s1.steps == STEP_MAIN1 and s1.board[0].trush == [m] and s1.board[0].coreTrash == 2 and s1.board[0].coreReserve == 0),
      assert(s1.board[0].field == [t]),
    }
  }

  // ---- ブレイズドロー [メイン]「2枚ドローする。」と《継召》 ----
  run blazeTest = {
    val m = tCard(0, K_BLAZE, 0)
    val ex = tCard(0, K_SCUD, 0)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 4 }, tBoard(1))
    val s1 = nextState(nextState(s0, tUse(m.id, 0)), CoreReserve(4))
    val one1 = nextState(nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 4, deck: [ex] }, tBoard(1)), tUse(m.id, 0)),
                         CoreReserve(4))
    val k0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 4, trush: [ex] }, tBoard(1))
    val k1 = nextState(k0, tUse(m.id, 0))
    val k2 = nextState(k1, Pick(ex.id))
    // [フラッシュ]「自分のスピリット1体を指定する。このターン中、それをBP+2000する。」: 2 体から選ぶ
    val u1 = tUnit(0, K_ROP, 0, 1, false, false)
    val u2 = tUnit(0, K_SCUD, 0, 1, false, false)
    val b0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [u1, u2], coreReserve: 2 }, tBoard(1))
    val b1 = nextState(nextState(b0, tUse(m.id, 1)), CoreReserve(2))
    val b2 = nextState(b1, Pick(u2.card.id))
    all {
      assert(choices(s0) == [tUse(m.id, 0), tUse(m.id, 1), EndStep]),
      assert(s1.steps == STEP_MAIN1 and s1.board[0].hand == [deckCards(0)[0], deckCards(0)[1]] and s1.board[0].deck.length() == DECK_SIZE - 2),
      assert(s1.board[0].trush == [m] and s1.board[0].coreTrash == 4),
      // 引いた 2 枚は、その選択の評価値の入力では伏せる。次に自分が選ぶ時には見えている
      assert(s1.board[0].fresh == 2 and tKinds(encode(s1, 0), 0) == [0, 0] and encode(s1, 0).globals[GLOBALS - 7] == 2),
      assert(nextState(s1, EndStep).board[0].fresh == 0 and tKinds(encode(nextState(s1, EndStep), 0), 0).select(k => k == 0) == []),
      // デッキが 1 枚しか無ければ、ある分だけ [S 1-4-2]
      assert(one1.board[0].hand == [ex] and one1.board[0].deck == [] and one1.board[0].fresh == 1),
      // 《継召》: トラッシュの赤の EX シンボルのカードを除外して軽減
      assert(describe(k0, tUse(m.id, 0)) == { label: { text: "使用 [メイン]: {card} (継召の前のコスト {0})", nums: [4] }, item: m.id }),
      assert(k1.steps == STEP_ASK and k1.ask == A_KEISHO and k1.useEff == 0 and choices(k1) == [Pick(ex.id), PickDone]),
      assert(k2.steps == STEP_PAY and k2.payLeft == 3 and k2.board[0].removed == [ex] and k2.board[0].trush == []),
      // [フラッシュ] の BP+2000
      assert(b1.steps == STEP_ASK and b1.ask == A_BPUP and b1.askN == 2000 and choices(b1) == [Pick(u1.card.id), Pick(u2.card.id)]),
      assert(describe(b1, Pick(u2.card.id)) == { label: { text: "指定: {card} #{1} を BP+{0}", nums: [2000, u2.card.id] }, item: u2.card.id }),
      assert(b2.steps == STEP_MAIN1 and b2.board[0].field == [u1, u2] and b2.board[0].effects == [tLasting(m, u2, 2000)]
             and unitBp(b2, u2) == 6000),
    }
  }

  // ---- ゲートオープン、界放 [メイン]「自分のデッキの上から4枚をオープンする。
  //      その中の継召を持つスピリットカード2枚までを手札に加える。残りは好きな順でデッキの下に戻す。」 ----
  run gateTest = {
    val m = tCard(0, K_GATE, 0)
    val t1 = tCard(0, K_RITE, 0)     // 継召を持つスピリット
    val t2 = tCard(0, K_ROP, 0)
    val t3 = tCard(0, K_ZEKU, 0)     // 継召を持つスピリット
    val t4 = tCard(0, K_BLAZE, 0)    // 継召を持つが、マジック
    val rest = tCard(0, K_SCUD, 0)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 4, deck: [t1, t2, t3, t4, rest] }, tBoard(1))
    val s1 = nextState(nextState(s0, tUse(m.id, 0)), CoreReserve(4))
    val s2 = nextState(s1, Pick(t1.id))
    val s3 = nextState(s2, Pick(t3.id))
    val s4 = nextState(s3, Pick(t4.id))
    val n2 = nextState(s1, PickDone)
    val few = nextState(nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 4, deck: [t2, t4] }, tBoard(1)), tUse(m.id, 0)),
                        CoreReserve(4))
    all {
      assert(s1.steps == STEP_ASK and s1.ask == A_GATE_PICK and actor(s1) == 0 and s1.opened == [t1, t2, t3, t4]),
      assert(s1.board[0].deck == [rest]),
      assert(choices(s1) == [Pick(t1.id), Pick(t3.id), PickDone]),
      assert(describe(s1, Pick(t1.id)) == { label: { text: "手札に加える: {card}", nums: [] }, item: t1.id }),
      // オープンした直後 (その選択の評価値の入力) では伏せる。選ぶ時には見えている
      assert(s1.openFresh and tKinds(encode(s1, 0), 4) == [0, 0, 0, 0]),
      assert(not(seen(s1).openFresh) and tKinds(encode(seen(s1), 0), 4) == [K_RITE, K_ROP, K_ZEKU, K_BLAZE]),
      // 画面には、どちらの席から見てもオープンしたカードが出る (置き場の 6 番目)
      assert(view(s1, 1).sides[0].zones[5].name == "オープン" and view(s1, 1).sides[0].zones[5].items.length() == 4),
      assert(view(s1, 1).sides[0].zones[5].items.foldl(true, (ok, x) => ok and x.face)),
      // 1 枚目を手札へ
      assert(s2.board[0].hand == [t1] and s2.opened == [t2, t3, t4] and s2.board[0].fresh == 0),
      assert(choices(s2) == [Pick(t3.id), PickDone]),
      // 2 枚目 → 残りをデッキの下に戻す順を選ぶ
      assert(s3.steps == STEP_ASK and s3.ask == A_GATE_BOTTOM and s3.board[0].hand == [t1, t3] and s3.picked == []),
      assert(choices(s3) == [Pick(t2.id), Pick(t4.id)]),
      assert(describe(s3, Pick(t4.id)) == { label: { text: "デッキの下に戻す: {card}", nums: [] }, item: t4.id }),
      // 先に選んだカードが先に下へ。残り 1 枚は選ばずに進む
      assert(s4.steps == STEP_MAIN1 and s4.opened == [] and s4.board[0].deck == [rest, t4, t2] and s4.board[0].trush == [m]),
      assert(s4.user == -1 and s4.ask == A_NONE),
      // 手札に加えない (「まで」): 4 枚とも下に戻す
      assert(n2.ask == A_GATE_BOTTOM and n2.board[0].hand == [] and choices(n2) == [Pick(t1.id), Pick(t2.id), Pick(t3.id), Pick(t4.id)]),
      // デッキが 4 枚より少ない時は、ある分だけオープン。継召を持つスピリットが無ければ、戻す順だけを選ぶ
      assert(few.steps == STEP_ASK and few.ask == A_GATE_BOTTOM and few.opened == [t2, t4] and few.board[0].deck == []),
    }
  }

  // ---- [bs] Game: 局面を示す。この情報だけで状況を判断できるようにする。過去の履歴は不要とする ----
  // [bs] Board[Player]: FIELD 公開 / DECK 非公開 / HAND 自分のみ公開 / TRUSH 公開。除外エリアも公開 [S 4-9-2]。枚数はどの置き場も公開 [S 4-1-2]
  run gameInputTest = {
    val h0 = tCard(0, K_GATE, 0)
    val u0 = tUnit(0, K_RARAIA, 0, 1, false, false)
    val h1 = tCard(1, K_LEON, 0)
    val u1 = tUnit(1, K_ROP, 0, 1, false, false)
    val s0 = tGame(STEP_MAIN1,
      { ...tBoard(0), hand: [h0], field: [u0], trush: [tCard(0, K_SCUD, 0), tCard(0, K_CLAW, 0)], removed: [tCard(0, K_ROP, 0)], coreReserve: 2 },
      { ...tBoard(1), hand: [h1], field: [u1], trush: [tCard(1, K_STORM, 0)], removed: [tCard(1, K_FAL, 0)] })
    val noted = { ...s0, notes: [{ text: "出来事", nums: [] }] }
    // 相手の手札とデッキの並びを替えた局面
    val other = { ...s0, board: s0.board.replaceAt(1, { ...s0.board[1], hand: [tCard(1, K_HURR, 0)],
                                                            deck: s0.board[1].deck.slice(1, 40).concat(s0.board[1].deck.slice(0, 1)) }) }
    all {
      // 置き場の順: 自分の手札 / 自分のフィールド / 相手のフィールド / 使っている途中 / オープン /
      //            自分のトラッシュ / 相手のトラッシュ / 自分の除外エリア / 相手の除外エリア / アタック中 / ブロック中 /
      //            自分に続いている効果 / 相手に続いている効果
      assert(tZones(encode(s0, 0)) == [[K_GATE], [K_RARAIA], [K_ROP], [], [], [K_SCUD, K_CLAW], [K_STORM], [K_ROP], [K_FAL], [], [], [], []]),
      assert(tZones(encode(s0, 1)) == [[K_LEON], [K_ROP], [K_RARAIA], [], [], [K_STORM], [K_SCUD, K_CLAW], [K_FAL], [K_ROP], [], [], [], []]),
      // 相手の手札の内容と、デッキの並びは入らない
      assert(encode(other, 0) == encode(s0, 0)),
      // 直前の出来事 (履歴) は、選択肢・次の局面・評価値の入力に影響しない
      assert(choices(noted) == choices(s0) and encode(noted, 0) == encode(s0, 0) and encode(noted, 1) == encode(s0, 1)),
      assert(nextState(noted, MoveUp(u0.card.id)) == nextState(s0, MoveUp(u0.card.id)) and nextState(noted, EndStep) == nextState(s0, EndStep)),
    }
  }

  // バトル中: どのスピリットがアタック・ブロックしているかが入力に出る (同じ種類の疲労したスピリットが並んでいても分かる)
  run battleInputTest = {
    val a1 = tUnit(0, K_FAL, 0, 1, false, true)
    val a2 = tUnit(0, K_SCUD, 0, 2, false, true)
    val b = tUnit(1, K_ROP, 0, 2, false, true)
    val s0 = { ...tGame(STEP_BLOCK_FLASH, { ...tBoard(0), field: [a1, a2] }, { ...tBoard(1), field: [b] }), attacker: a2.card.id, blocker: b.card.id, flashSeat: 1 }
    val e0 = encode(s0, 0)
    val e1 = encode(s0, 1)
    val f0 = encode({ ...s0, steps: STEP_BLOCK, blocker: -1 }, 0)
    all {
      assert(tZones(e0) == [[], [K_FAL, K_SCUD], [K_ROP], [], [], [], [], [], [], [K_SCUD], [K_ROP], [], []]),
      assert(tZones(e1) == [[], [K_ROP], [K_FAL, K_SCUD], [], [], [], [], [], [], [K_SCUD], [K_ROP], [], []]),
      assert(tZones(f0) == [[], [K_FAL, K_SCUD], [K_ROP], [], [], [], [], [], [], [K_SCUD], [], [], []]),
      // 内容はフィールドの Token と同じ
      assert(e0.tokens.select(k => k.zone == 9) == [unitToken(s0, 9, a2)] and e0.tokens.select(k => k.zone == 10) == [unitToken(s0, 10, b)]),
    }
  }

  // 複数を指定する効果の途中: どれを指定したかが入力に出る (指定したスピリットを破壊した後の形)。局面のフィールドにはまだ残っていて、画面には印が付く
  run pickInputTest = {
    val m = tCard(0, K_STORM, 0)
    val o1 = tUnit(1, K_ROP, 0, 1, false, false)      // BP 2000
    val o2 = tUnit(1, K_SCUD, 0, 1, true, false)      // コア 1 個 + ソウルコア、Lv2 BP 6000
    val o3 = tUnit(1, K_RARAIA, 0, 1, false, false)   // BP 1000
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 6 }, { ...tBoard(1), field: [o1, o2, o3] })
    val s1 = nextState(nextState(s0, tUse(m.id, 1)), CoreReserve(6))
    val p1 = nextState(s1, Pick(o1.card.id))
    val p2 = nextState(s1, Pick(o2.card.id))
    // 獅龍王レオン・ハウル (自分と相手のスピリットを指定する) の途中
    val w1 = tUnit(0, K_ROP, 0, 1, false, false)
    val w2 = tUnit(0, K_RARAIA, 0, 1, false, false)
    val l0 = { ...tGame(STEP_ASK, { ...tBoard(0), field: [w1, w2] }, { ...tBoard(1), field: [o1, o3] }),
               ask: A_LEON, askSeat: 0, askN: 4000, picked: [w1.card.id, o3.card.id], user: 0, back: STEP_MAIN1 }
    all {
      assert(s1.ask == A_STORM and p1.ask == A_STORM and p2.ask == A_STORM),
      assert(p1.board[1].field == [o1, o2, o3] and p2.board[1].field == [o1, o2, o3]),
      assert(tKinds(encode(p1, 0), 2) == [K_SCUD, K_RARAIA] and tKinds(encode(p1, 0), 6) == [K_ROP]),
      assert(tKinds(encode(p2, 0), 2) == [K_ROP, K_RARAIA] and tKinds(encode(p2, 0), 6) == [K_SCUD]),
      // 上のコアは持ち主のリザーブへ (globals の 8 番目 = 相手のリザーブのコア、10 番目 = 相手のリザーブのソウルコア)
      assert(encode(s1, 0).globals[7] == 0 and encode(p1, 0).globals[7] == 1 and encode(p1, 0).globals[9] == 0),
      assert(encode(p2, 0).globals[7] == 1 and encode(p2, 0).globals[9] == 1),
      assert(tTags(view(p1, 0), 1, "フィールド") == [["指定済み"], ["ソウルコア"], []]),
      assert(tTags(view(s1, 0), 1, "フィールド") == [[], ["ソウルコア"], []]),
      assert(tKinds(encode(l0, 0), 1) == [K_RARAIA] and tKinds(encode(l0, 0), 2) == [K_ROP]),
      assert(tKinds(encode(l0, 0), 5) == [K_ROP] and tKinds(encode(l0, 0), 6) == [K_RARAIA]),
      assert(tTags(view(l0, 0), 0, "フィールド") == [["指定済み"], []] and tTags(view(l0, 0), 1, "フィールド") == [[], ["指定済み"]]),
    }
  }

  // カードを使っている途中: 除外したカード、使ったステップ、支払いで消滅した疲労状態の赤のスピリットが入力に出る。
  // globals の末尾 5 個: 1 回目のメインステップで使ったか / 2 回目か / 赤のスピリットが消滅したか / 【レッドステラ】を持つスピリットが消滅したか /
  //   紅雲・煉翼の EX シンボルの数
  run useInputTest = {
    val c = tCard(0, K_RITE, 0)
    val rop = tCard(0, K_ROP, 0)      // 紅雲/煉翼、EX (赤)
    val claw = tCard(0, K_CLAW, 0)    // 紅雲/煉翼を持たない、EX (赤)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [c], trush: [rop, claw], coreReserve: 7 }, tBoard(1))
    val s1 = nextState(s0, Play(c.id))
    val x1 = encode(nextState(s1, Pick(rop.id)), 0)
    val x2 = encode(nextState(s1, Pick(claw.id)), 0)
    val y1 = encode(nextState(nextState({ ...s0, steps: STEP_MAIN2 }, Play(c.id)), Pick(rop.id)), 0)
    pure def last5(e: Encoding): List[int] = e.globals.slice(GLOBALS - 5, GLOBALS)
    // ブレイククロー [メイン] を、疲労状態の赤のスピリットの上のコアで支払う (コスト 3 - 1 = 2)
    val tiredRed = tUnit(0, K_SCUD, 0, 1, false, true)
    val v0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [claw], field: [tiredRed], coreReserve: 2, coreReserveSoul: true }, tBoard(1))
    val v1 = nextState(nextState(v0, tUse(claw.id, 0)), CoreCard({ id: tiredRed.card.id, n: 1 }))
    val v2 = nextState(nextState(v0, tUse(claw.id, 0)), CoreReserve(1))
    all {
      assert(s1.ask == A_KEISHO and last5(encode(s1, 0)) == [1, 0, 0, 0, 0]),
      // 除外するカードによって、トラッシュと除外エリアの中身と、最後の数が変わる
      assert(tKinds(x1, 5) == [K_CLAW] and tKinds(x1, 7) == [K_ROP] and last5(x1) == [1, 0, 0, 0, 1]),
      assert(tKinds(x2, 5) == [K_ROP] and tKinds(x2, 7) == [K_CLAW] and last5(x2) == [1, 0, 0, 0, 0]),
      assert(last5(y1) == [0, 1, 0, 0, 1]),
      // 支払いの途中 (残り 1): スピリットの上のコアで支払った時だけ、消滅の記録が付く
      assert(v1.steps == STEP_PAY and v1.payLeft == 1 and v1.board[0].field == [] and last5(encode(v1, 0)) == [1, 0, 1, 0, 0]),
      assert(v2.steps == STEP_PAY and v2.payLeft == 1 and v2.board[0].field == [tiredRed] and last5(encode(v2, 0)) == [1, 0, 0, 0, 0]),
      // 画面: 使っているカードの印 (使ったステップと、マジックの使う効果)
      assert(tTags(view(s1, 0), 0, "使っているカード") == [["メイン"]] and tTags(view(v2, 0), 0, "使っているカード") == [["メイン", "[メイン]"]]),
      assert(tTags(view(nextState({ ...v0, steps: STEP_MAIN2 }, tUse(claw.id, 1)), 0), 0, "使っているカード") == [["メイン 2 回目", "[フラッシュ]"]]),
    }
  }

  // 画面: 経過を見なくても、盤面の数値で状況が分かる (トラッシュのソウルコアと、ターンごとの記録は、ある時だけ出す)
  run boardViewTest = {
    val u = tUnit(0, K_ROP, 0, 1, false, false)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [u], coreReserve: 2, coreReserveSoul: true, coreTrash: 3 }, { ...tBoard(1), coreTrashSoul: true })
    val v0 = view(s0, 0)
    val r0 = view(tGame(STEP_MAIN1, { ...tBoard(0), lifeLost: true }, { ...tBoard(1), awake: true, zeku: true }), 1)
    all {
      assert(tCounter(v0, 0, "トラッシュのコア") == [3] and tCounter(v0, 0, "トラッシュのソウルコア") == [0]),
      assert(tCounter(v0, 1, "トラッシュのコア") == [0] and tCounter(v0, 1, "トラッシュのソウルコア") == [1]),
      assert(v0.sides[0].counters.length() == 7 and v0.sides[1].counters.length() == 7),
      assert(tCounter(r0, 0, "このターンにライフ減少") == [1] and r0.sides[0].counters.length() == 8),
      assert(tCounter(r0, 1, "【ソウル覚醒】使用済み") == [1] and tCounter(r0, 1, "煉凰ゼクーガの終了時の効果 使用済み") == [1]),
      assert(r0.sides[1].counters.length() == 9),
    }
  }

  // ---- [bs] Board[Player] の EFFECTS: 期間中発揮し続ける効果 (「自分のスピリット1体を指定する。このターン中、それをBP+Nする。」) ----
  run effectsTest = {
    val u1 = tUnit(0, K_SCUD, 0, 1, false, false)     // BP 4000
    val u2 = tUnit(0, K_SCUD, 1, 1, false, false)     // u1 と同じ内容
    val m1 = tCard(0, K_CLAW, 0)                      // [フラッシュ] BP+3000。EX シンボル (赤)
    val m2 = tCard(0, K_BLAZE, 0)                     // [フラッシュ] BP+2000。継召
    val e1 = tLasting(m1, u1, 3000)
    val e2 = tLasting(m2, u1, 2000)
    val e3 = tLasting(m2, u2, 2000)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m1, m2], field: [u1, u2], coreReserve: 5 }, tBoard(1))
    // コスト 3 - 赤のシンボル 2 つ = 1。同じ内容の 2 体でも、どちらにするかを選ぶ
    val s01 = nextState(nextState(s0, tUse(m1.id, 1)), CoreReserve(1))
    val s1 = nextState(s01, Pick(u1.card.id))
    // 続けて 2 枚目: 《継召》で、効果を発揮したカード (トラッシュのブレイククロー) を除外する。
    // コスト 4 - 2 = 2 (軽減シンボルは 2 つ)
    val s2 = nextState(nextState(nextState(s1, tUse(m2.id, 1)), Pick(m1.id)), CoreReserve(2))
    val s3 = nextState(s2, Pick(u1.card.id))
    val s4 = nextState(s2, Pick(u2.card.id))
    // エンドステップ: 真紅の刀華リテニア (Lv2) の効果で選ぶ時には、「このターン中」の効果は終わっている [S 7-9-1-1]
    val rite = tUnit(0, K_RITE, 0, 0, true, false)
    val w = nextState(tGame(STEP_MAIN2, { ...tBoard(0), field: [rite], coreTrash: 1, trush: [m1], effects: [tLasting(m1, rite, 3000)] }, tBoard(1)), EndStep)
    all {
      assert(s01.ask == A_BPUP and choices(s01) == [Pick(u1.card.id), Pick(u2.card.id)]),
      assert(s1.steps == STEP_MAIN1 and s1.board[0].effects == [e1] and s1.board[0].trush == [m1]),
      assert(unitBp(s1, u1) == 7000 and unitBp(s1, u2) == 4000 and s1.board[1].effects == []),
      // 発揮したカードがトラッシュから除外エリアへ移っても、効果は続く [S 9-3-1-4-1]
      assert(s2.ask == A_BPUP and choices(s2) == [Pick(u1.card.id), Pick(u2.card.id)] and s2.board[0].effects == [e1] and s2.board[0].removed == [m1]),
      // 同じスピリットに 2 つ: 足し合わせる
      assert(s3.board[0].effects == [e1, e2] and unitBp(s3, u1) == 9000 and unitBp(s3, u2) == 4000),
      assert(s4.board[0].effects == [e1, e3] and unitBp(s4, u1) == 7000 and unitBp(s4, u2) == 6000),
      // 指定したスピリットがフィールドを離れたら無くなる [S 4-1-4]。ほかのスピリットの効果は続く
      assert(nextState(s4, MoveDown(u1.card.id)).board[0].effects == [e3] and nextState(s4, MoveDown(u2.card.id)).board[0].effects == [e1]),
      assert(destroyUnit(s4.board[0], u1.card.id).effects == [e3] and destroyMany(s4.board[0], [u1.card.id, u2.card.id]).effects == []),
      assert(w.ask == A_RITENIA and w.board[0].effects == [] and w.board[0].field == [rite]),
      // 評価値の入力: 指定したスピリットの Token の「現在の BP」の所が、増える BP。席を替えると、相手の側に入る
      assert(encode(s4, 0).tokens.select(k => k.zone == 11) == [
        { ...unitToken(s4, 11, u1), nums: unitToken(s4, 11, u1).nums.replaceAt(NUM_COUNT - 3, 3000) },
        { ...unitToken(s4, 11, u2), nums: unitToken(s4, 11, u2).nums.replaceAt(NUM_COUNT - 3, 2000) }]),
      assert(tKinds(encode(s4, 0), 12) == [] and tKinds(encode(s4, 1), 11) == [] and tKinds(encode(s4, 1), 12) == [K_SCUD, K_SCUD]),
      // 画面: 置き場「続いている効果」。どちらの席から見ても同じ
      assert(view(s4, 0).sides[0].zones[6] == { name: "続いている効果", items: [
        { id: -1, face: true, label: { text: "ブレイククロー", nums: [] }, detail: { text: "#{1} に BP+{0}", nums: [3000, u1.card.id] },
          tags: ["このターン中", "指定したスピリット:", "スカッドビースト"] },
        { id: -1, face: true, label: { text: "ブレイズドロー", nums: [] }, detail: { text: "#{1} に BP+{0}", nums: [2000, u2.card.id] },
          tags: ["このターン中", "指定したスピリット:", "スカッドビースト"] }] }),
      assert(view(s4, 1).sides[0].zones[6] == view(s4, 0).sides[0].zones[6] and view(s4, 0).sides[1].zones[6] == { name: "続いている効果", items: [] }),
    }
  }

  // エンドステップに 真紅の刀華リテニア (Lv2) が 2 体: どちらについて選んでいるかが、評価値の入力に出る (使っている途中のカードの所)
  run askUnitInputTest = {
    val r1 = tUnit(0, K_RITE, 0, 0, true, false)
    val r2 = tUnit(0, K_RITE, 1, 4, false, false)
    val s0 = nextState(tGame(STEP_MAIN2, { ...tBoard(0), field: [r1, r2], coreTrash: 1 }, tBoard(1)), EndStep)
    val s1 = nextState(s0, No)
    all {
      assert(s0.ask == A_RITENIA and s0.askUnit == r1.card.id and s1.ask == A_RITENIA and s1.askUnit == r2.card.id),
      assert(s0.board == s1.board),
      assert(encode(s0, 0).tokens.select(k => k.zone == 3) == [unitToken(s0, 3, r1)]),
      assert(encode(s1, 0).tokens.select(k => k.zone == 3) == [unitToken(s1, 3, r2)] and encode(s1, 1).tokens.select(k => k.zone == 3) == [unitToken(s1, 3, r2)]),
    }
  }

  // [bs] Game の Turn (最初は 1、ターンごとに +1) と Player (P1、P2): 席 0 が P1、席 1 が P2
  run playerNameTest = {
    val s0 = tGame(STEP_MAIN1, tBoard(0), tBoard(1))
    val s1 = { ...s0, first: 1, player: 1, turn: 4 }
    all {
      assert(messageOf(s0) == { text: "ターン {0} (P{1}): メインステップ", nums: [3, 1] }),
      assert(messageOf(s1) == { text: "ターン {0} (P{1}): メインステップ", nums: [4, 2] }),
      assert([view(s0, 0).sides[0].name, view(s0, 0).sides[1].name] == ["P1 (先攻)", "P2 (後攻)"]),
      assert([view(s1, 0).sides[0].name, view(s1, 0).sides[1].name] == ["P1 (後攻)", "P2 (先攻)"]),
      assert(messageOf({ ...s0, steps: STEP_OVER, winner: 1 }) == { text: "P{0} の勝ち (ターン {1})", nums: [2, 3] }),
    }
  }

  // ---- 同じ内容のスピリットでも、破壊する 1 体は id で選ぶ (バトルの中でも外でも) ----
  run destroyEachUnitTest = {
    val a1 = tUnit(0, K_ROP, 0, 1, false, true)
    val a2 = tUnit(0, K_ROP, 1, 1, false, true)
    val m = tCard(1, K_HURR, 0)
    val base = tGame(STEP_ATTACK_FLASH, { ...tBoard(0), field: [a1, a2] }, { ...tBoard(1), hand: [m], coreReserve: 6 })
    val s0 = { ...base, attacker: a1.card.id, flashSeat: 1, passes: 0 }
    val s1 = nextState(nextState(s0, tUse(m.id, 1)), CoreReserve(6))
    // バトルの外 (メインステップ)
    val b1 = tUnit(1, K_ROP, 0, 1, false, true)
    val b2 = tUnit(1, K_ROP, 1, 1, false, true)
    val t0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [tCard(0, K_HURR, 0)], coreReserve: 6 }, { ...tBoard(1), field: [b1, b2] })
    val t1 = nextState(nextState(t0, tUse(tCard(0, K_HURR, 0).id, 1)), CoreReserve(6))
    all {
      assert(choices(s0) == [tUse(m.id, 1), PassFlash]),
      assert(s1.steps == STEP_ASK and s1.ask == A_DESTROY and actor(s1) == 1 and choices(s1) == [Pick(a1.card.id), Pick(a2.card.id)]),
      assert(t1.steps == STEP_ASK and t1.ask == A_DESTROY and choices(t1) == [Pick(b1.card.id), Pick(b2.card.id)]),
      assert(nextState(t1, Pick(b2.card.id)).board[1].field == [b1]),
    }
  }

  // 選択肢 c の表示名の数 / c を選んだ直後の出来事の数 (選ばずに進む所は、まだ進めていない)
  pure def tLabelNums(s: Game, c: Choice): List[int] = describe(s, c).label.nums
  pure def tNoteNums(s: Game, c: Choice): List[List[int]] = applyChoice(s, c).notes.foldl([], (acc, t) => acc.append(t.nums))

  // [bs] UNIT は id で区別する: 同じ種類・同じ内容の 2 体がいる時、どの場面の選択肢も 1 体ずつ出る
  run eachUnitChoicesTest = {
    val a1 = tUnit(0, K_ROP, 0, 1, false, false)
    val a2 = tUnit(0, K_ROP, 1, 1, false, false)
    val b1 = tUnit(1, K_ROP, 0, 1, false, false)
    val b2 = tUnit(1, K_ROP, 1, 1, false, false)
    val s = tGame(STEP_MAIN1, { ...tBoard(0), field: [a1, a2], coreReserveSoul: true }, { ...tBoard(1), field: [b1, b2] })
    val ask = { ...s, steps: STEP_ASK, user: 0, askSeat: 0, askN: 4000 }
    all {
      assert([MoveDown(a1.card.id), MoveDown(a2.card.id), MoveUpSoul(a1.card.id), MoveUpSoul(a2.card.id), Swap(a1.card.id), Swap(a2.card.id),
              MoveOver({ src: a1.card.id, dst: a2.card.id }), MoveOver({ src: a2.card.id, dst: a1.card.id })]
               .foldl(true, (ok, c) => ok and choices(s).select(x => x == c).length() == 1)),
      assert(choices({ ...s, steps: STEP_ATTACK }) == [Attack(a1.card.id), Attack(a2.card.id), EndStep]),
      assert(choices({ ...s, steps: STEP_BLOCK, attacker: a1.card.id }) == [BlockWith(b1.card.id), BlockWith(b2.card.id), TakeLife]),
      assert(choices({ ...s, steps: STEP_PAY, user: 0, payLeft: 1 })
             == [SoulReserve, CoreCard({ id: a1.card.id, n: 1 }), CoreCard({ id: a2.card.id, n: 1 })]),
      assert(choices({ ...ask, ask: A_BPUP }) == [Pick(a1.card.id), Pick(a2.card.id)]),
      assert(choices({ ...ask, ask: A_DESTROY }) == [Pick(b1.card.id), Pick(b2.card.id)]),
      assert(choices({ ...ask, ask: A_STORM }) == [Pick(b1.card.id), Pick(b2.card.id), PickDone]),
      assert(choices({ ...ask, ask: A_LEON }) == [Pick(a1.card.id), Pick(a2.card.id), Pick(b1.card.id), Pick(b2.card.id)]),
      assert(choices({ ...ask, ask: A_TIRE }) == [Pick(a1.card.id), Pick(a2.card.id)]),
    }
  }

  // [bs] UNIT は id で区別する: 表示名と出来事の #番号 は、選んだ UNIT の id。フィールドの先頭ではない UNIT で確かめる
  run unitNumberTest = {
    val a1 = tUnit(0, K_ROP, 0, 1, false, false)
    val a2 = tUnit(0, K_ROP, 1, 1, false, false)      // BP 2000
    val a3 = tUnit(0, K_SCUD, 0, 1, true, false)      // コア 1 個 + ソウルコア
    val b1 = tUnit(1, K_ROP, 0, 1, false, false)
    val b2 = tUnit(1, K_ROP, 1, 1, false, false)
    val c = tCard(0, K_RARAIA, 0)
    val m = tCard(0, K_CLAW, 0)
    val s = tGame(STEP_MAIN1, { ...tBoard(0), field: [a1, a2, a3], coreReserve: 1, coreTrash: 1 }, { ...tBoard(1), field: [b1, b2] })
    val r = tGame(STEP_MAIN1, { ...tBoard(0), field: [a1, a2], coreReserveSoul: true }, tBoard(1))
    val atk = { ...s, steps: STEP_ATTACK }
    val blk = { ...s, steps: STEP_BLOCK, attacker: a1.card.id }
    val pay = { ...s, steps: STEP_PAY, user: 0, payLeft: 2 }
    val place = { ...s, steps: STEP_PLACE, user: 0, pending: [c], placed: 1 }
    val ask = { ...s, steps: STEP_ASK, user: 0, askSeat: 0, askN: 4000, askUnit: a2.card.id, pending: [m] }
    val tire = { ...ask, ask: A_TIRE, askSeat: 1 }
    val awake = { ...ask, ask: A_AWAKE, attacker: a2.card.id }
    val no1 = a1.card.id
    val no2 = a2.card.id
    val no3 = a3.card.id
    val nb2 = b2.card.id
    all {
      // 表示名
      assert(tLabelNums(s, MoveDown(no2)) == [no2] and tLabelNums(s, MoveDownSoul(no3)) == [no3]),
      assert(tLabelNums(s, MoveUp(no2)) == [no2] and tLabelNums(r, MoveUpSoul(no2)) == [no2]),
      assert(tLabelNums(s, MoveOver({ src: no2, dst: no3 })) == [no2, no3] and tLabelNums(s, MoveOverSoul({ src: no3, dst: no2 })) == [no3, no2]),
      assert(tLabelNums(s, Swap(no2)) == [no2] and tLabelNums(s, Swap(-1)) == [no3]),
      assert(tLabelNums(atk, Attack(no2)) == [2000, no2] and tLabelNums(blk, BlockWith(nb2)) == [2000, nb2]),
      assert(tLabelNums(pay, CoreCard({ id: no2, n: 1 })) == [1, no2] and tLabelNums(pay, SoulCard(no3)) == [no3]),
      assert(tLabelNums({ ...ask, ask: A_BPUP }, Pick(no2)) == [4000, no2] and tLabelNums(tire, Pick(nb2)) == [nb2]),
      assert(tLabelNums({ ...ask, ask: A_DESTROY }, Pick(nb2)) == [2000, nb2]),
      assert(tLabelNums(awake, Yes) == [no2] and tLabelNums({ ...ask, ask: A_RITENIA }, Yes) == [no2]),
      // 出来事
      assert(tNoteNums(s, MoveDown(no2)) == [[1, no2], [1, no2]] and tNoteNums(s, MoveDownSoul(no3)) == [[1, no3]]),
      assert(tNoteNums(s, MoveUp(no2)) == [[1, 2, 2, 3000, no2]] and tNoteNums(r, MoveUpSoul(no2)) == [[1, 2, 2, 3000, no2]]),
      assert(tNoteNums(s, MoveOver({ src: no2, dst: no3 })) == [[1, 3, 2, 6000, no2, no3], [1, no2]]),
      assert(tNoteNums(s, MoveOverSoul({ src: no3, dst: no2 })) == [[1, 2, 2, 3000, no3, no2]]),
      assert(tNoteNums(s, Swap(no2)) == [[1, no2]] and tNoteNums(s, Swap(-1)) == [[1, no3]]),
      assert(tNoteNums(atk, Attack(no2)) == [[1, 2000, no2]] and tNoteNums(blk, BlockWith(nb2)) == [[2, 2000, nb2]]),
      assert(tNoteNums(pay, CoreCard({ id: no2, n: 1 })) == [[1, no2]]),
      assert(tNoteNums(place, PutDone) == [[1, 1, 1, 1000, c.id]]),
      assert(tNoteNums({ ...ask, ask: A_BPUP }, Pick(no2)) == [[1, 4000, no2]] and tNoteNums(tire, Pick(nb2)) == [[2, nb2]]),
      assert(tNoteNums({ ...ask, ask: A_DESTROY }, Pick(nb2)) == [[1, nb2]]),
      assert(tNoteNums(awake, Yes) == [[1, no2]] and tNoteNums({ ...ask, ask: A_RITENIA }, Yes) == [[1, no2]]),
      // フィールドのカードの表示
      assert(view(s, 0).sides[0].zones.select(z => z.name == "フィールド")[0].items[1].detail.nums == [2, 1, 1, 2000, 0, no2] and no1 != no2),
    }
  }
}
