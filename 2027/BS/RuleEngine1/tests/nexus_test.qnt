// 🤖 AI 生成: 進行 (rules/rule.qnt) の、ネクサスと【レッドステラ】の場面ごとの確認。確認用のデッキ (nexus_deck.qnt) を使う。
// ブレイククロー・ハートアロー の [メイン] で相手のネクサスを指定して破壊する所と、ネクサスの配置・コアの移動
// 期待の値の出典の印 ([bs] [S] [SM] [L]) は rule_test.qnt と同じ。手で作る局面の作り方も同じ
// 実行: mise run bscheck (build\nexus に rules と tests の写しを作り、bs/deck.qnt を nexus_deck.qnt に置き換えて流す)
module nexusTest {
  import bscard.* from "../rules/bs/card"
  import deckstats.* from "../rules/bs/deckstats"
  import deck.* from "../rules/bs/deck"
  import rule.* from "../rules/rule"

  // ---- 局面を作る部品 (rule_test.qnt と同じもの) ----
  pure def tKind(name: str): int =
    range(0, entries.length()).foldl(0, (a, k) => if (entries[k].card.face.name == name) k + 1 else a)

  pure val K_RARAIA = tKind("ラライア")                          // スピリット 赤 コスト 0
  pure val K_ROP = tKind("ロップ＝ヤーラ")                       // スピリット 赤 コスト 2 軽減 赤 1  Lv1 コア 1 BP2000
  pure val K_SCUD = tKind("スカッドビースト")                    // スピリット 赤 コスト 3 軽減 赤 2  Lv1 コア 1 BP4000
  pure val K_CLAW = tKind("ブレイククロー")                      // マジック 赤 コスト 3 軽減 赤 2
  pure val K_ARROW = tKind("ハートアロー")                       // マジック 赤 コスト 3 軽減 赤 2
  pure val K_STORM = tKind("フレイムストーム")                   // マジック 赤 コスト 6 軽減 赤 2
  pure val K_PLAIN = tKind("確認用ネクサス 甲")                  // コスト 4  Lv2 コア 2  《真界放》なし  赤
  pure val K_SHIN = tKind("確認用ネクサス 乙")                   // コスト 3  Lv2 コア 3  《真界放》あり  赤
  pure val K_COSTLY = tKind("確認用ネクサス 丙")                 // コスト 5  Lv2 コア 1  《真界放》なし  青
  pure val K_STELLA = tKind("確認用スピリット 赤 レッドステラ")  // 赤【チーム：レッドステラ】 Lv1 コア 1
  pure val K_BLUE = tKind("確認用スピリット 青 レッドステラ")    // 青【チーム：レッドステラ】
  pure val K_OTHER = tKind("確認用スピリット 赤 別のチーム")     // 赤【チーム：別のチーム】

  pure def tCard(seat: int, kind: int, i: int): DeckCard = deckCards(seat).select(c => c.kind == kind)[i]
  pure def tUnit(seat: int, kind: int, i: int, cores: int, soul: bool, tired: bool): Unit =
    { card: tCard(seat, kind, i), cores: cores, soul: soul, tired: tired }
  pure def tBoard(seat: int): Board = {
    deck: deckCards(seat), hand: [], field: [], trush: [], removed: [],
    life: LIFE, coreReserve: 0, coreReserveSoul: false, coreTrash: 0, coreTrashSoul: false, effects: [], fromVoid: 0,
    fresh: 0, lifeLost: false, awake: false, zeku: false
  }
  pure def tGame(steps: int, p0: Board, p1: Board): Game = {
    ...initial(1), board: [p0, p1], first: 0, player: 0, turn: 3, steps: steps, ask: A_NONE, askSeat: -1, notes: []
  }
  pure def tMain(id: int): Choice = Use({ id: id, eff: 0, soul: false })
  // 局面 s でマジック c の [メイン] を使い、支払い pay を順に選んだ局面 (選べるものが 1 つだけの支払いは自動で進むので、pay に書かない)。
  // 選べない支払いを書いた時は、位置を -99 にして、下の確認が通らないようにする
  pure def tCast(s: Game, c: DeckCard, pay: List[Choice]): Game =
    pay.foldl(nextState(s, tMain(c.id)), (a, x) => if (choices(a).select(y => y == x).length() == 1) nextState(a, x) else { ...a, steps: -99 })
  // 局面 s の直前の 1 手の出来事の中に、文 t があるか
  pure def tHas(s: Game, t: Text): bool = s.notes.select(x => x == t).length() > 0

  // ---- 確認用のデッキの値 (下のテストの前提) ----
  run nexusFactsTest = {
    val a = info(tCard(0, K_PLAIN, 0))
    val b = info(tCard(0, K_SHIN, 0))
    val c = info(tCard(0, K_COSTLY, 0))
    all {
      assert([K_RARAIA, K_ROP, K_SCUD, K_CLAW, K_ARROW, K_STORM, K_PLAIN, K_SHIN, K_COSTLY, K_STELLA, K_BLUE, K_OTHER] == [1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13]),
      assert(DECK_SIZE == 40),
      assert(a.nexus and b.nexus and c.nexus and not(a.spirit or a.magic) and a.lv1 == 0 and b.lv1 == 0 and c.lv1 == 0),
      assert(a.cost == 4 and b.cost == 3 and c.cost == 5),
      // 【レッドステラ】を持つのは、キーワード効果【チーム：レッドステラ】を持つカード
      assert(range(1, entries.length() + 1).select(k => cardInfos[k - 1].stella) == [K_ARROW, K_STELLA, K_BLUE]),
      assert(info(tCard(0, K_STELLA, 0)).red and not(info(tCard(0, K_BLUE, 0)).red) and info(tCard(0, K_OTHER, 0)).red),
      // 真界放状態 = 《真界放》を持つネクサスが Lv2 の時。必要な数のコアか、ソウルコアが置かれていれば Lv2 [S 3-3-3-4]
      assert(not(released(tUnit(0, K_SHIN, 0, 0, false, false))) and not(released(tUnit(0, K_SHIN, 0, 2, false, false)))),
      assert(released(tUnit(0, K_SHIN, 0, 3, false, false)) and released(tUnit(0, K_SHIN, 0, 0, true, false))),
      // 《真界放》を持たないカードは、Lv2 でも真界放していない [L Q31534、ブレイククロー Q31548]
      assert(unitLevel(tUnit(0, K_PLAIN, 0, 2, false, false)) == 2 and not(released(tUnit(0, K_PLAIN, 0, 2, false, false)))),
    }
  }

  // ---- ブレイククロー [メイン]「真界放していない相手のネクサス1つを指定する。それを破壊する。その後、疲労状態の自分の赤のスピリットがいるなら、
  //      自分のトラッシュの（ソウルコア）以外のコア1個をリザーブに置く。」 ----
  run clawTargetTest = {
    val m = tCard(0, K_CLAW, 0)
    val own = tUnit(0, K_PLAIN, 0, 0, false, false)         // 自分のネクサス (指定できない)。赤のシンボル 1 つ
    val lv2 = tUnit(1, K_PLAIN, 0, 2, false, false)         // 《真界放》なし Lv2
    val shin1 = tUnit(1, K_SHIN, 0, 2, false, false)        // 《真界放》あり Lv1
    val shin2 = tUnit(1, K_SHIN, 1, 3, false, false)        // 真界放状態 (コア 3 個)
    val shinS = tUnit(1, K_SHIN, 2, 0, true, false)         // 真界放状態 (ソウルコア)
    val costly = tUnit(1, K_COSTLY, 0, 0, false, false)     // コスト 5 (ブレイククローにコストの条件は無い)
    val sp = tUnit(1, K_ROP, 0, 1, false, false)            // スピリットは指定できない
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [own], coreReserve: 3 }, { ...tBoard(1), field: [lv2, sp, shin1, shin2, shinS, costly] })
    val s1 = tCast(s0, m, [CoreReserve(2)])                 // コスト 3 - 赤のシンボル 1 つ = 2
    val a = nextState(s1, Pick(lv2.card.id))
    val c = nextState(s1, Pick(costly.card.id))
    all {
      assert(s1.steps == STEP_ASK and s1.ask == A_NEXUS and s1.askSeat == 0 and actor(s1) == 0 and s1.user == 0 and s1.pending == [m]),
      assert(choices(s1) == [Pick(lv2.card.id), Pick(shin1.card.id), Pick(costly.card.id)]),
      assert(describe(s1, Pick(lv2.card.id)) == { label: { text: "指定: {card} #{0} を破壊", nums: [lv2.card.id] }, item: lv2.card.id }),
      assert(view(s1, 0).message == { text: "ターン {0}: P{1} が、破壊する相手のネクサスを指定する", nums: [3, 1] }),
      // 破壊されたネクサスは持ち主のトラッシュへ、上のコアは持ち主のリザーブへ [S 4-5-4、5-10-1、10-2-2-5]
      assert(a.board[1].field == [sp, shin1, shin2, shinS, costly] and a.board[1].trush == [lv2.card] and a.board[1].coreReserve == 2),
      assert(not(a.board[1].coreReserveSoul) and a.board[1].life == LIFE and a.board[1].coreTrash == 0),
      assert(tHas(a, { text: "P{0}: 相手のネクサス #{1} を破壊", nums: [1, lv2.card.id] })),
      // 使い終えたら 1 回目のメインステップに戻る。疲労状態の自分の赤のスピリットがいないので、トラッシュのコアは動かない
      assert(a.steps == STEP_MAIN1 and a.ask == A_NONE and a.askSeat == -1 and a.user == -1 and a.board[0].trush == [m]),
      assert(a.board[0].field == [own] and a.board[0].coreTrash == 2 and a.board[0].coreReserve == 1),
      assert(c.board[1].field == [lv2, sp, shin1, shin2, shinS] and c.board[1].trush == [costly.card] and c.board[1].coreReserve == 0),
    }
  }

  // 指定できるものが 1 つだけの時は、選ばずに進む。指定できるものが無くても「その後」の後ろは解決する [S 5-19-1]
  run clawRestTest = {
    val m = tCard(0, K_CLAW, 0)
    val red = tUnit(0, K_SCUD, 0, 1, false, true)           // 疲労状態の赤のスピリット
    val n1 = tUnit(1, K_PLAIN, 0, 1, true, false)           // コア 1 個 + ソウルコア
    val n2 = tUnit(1, K_SHIN, 0, 0, true, false)            // 真界放状態
    // 席 0 のフィールドが f、リザーブのコアが r 個の時に使い、pay で支払った局面
    pure def cast(f: List[Unit], r: int, pay: List[Choice], op: List[Unit]): Game =
      tCast(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: f, coreReserve: r }, { ...tBoard(1), field: op }), m, pay)
    val one = cast([red], 2, [CoreReserve(2)], [n1, n2])
    val none = cast([red], 2, [CoreReserve(2)], [n2])
    val fresh = cast([{ ...red, tired: false }], 2, [CoreReserve(2)], [n1])
    val blue = cast([tUnit(0, K_BLUE, 0, 1, false, true)], 3, [CoreReserve(3)], [n1])
    val nexus = cast([tUnit(0, K_PLAIN, 0, 0, false, true)], 2, [CoreReserve(2)], [n1])
    // 疲労状態の赤のスピリットの、ただ 1 つのコアで支払う (消滅する)。残りの 1 個は、リザーブのコアで自動で支払う
    val gone = cast([red], 1, [CoreCard({ id: red.card.id, n: 1 })], [n1, tUnit(1, K_COSTLY, 0, 0, false, false)])
    val gone2 = nextState(gone, Pick(n1.card.id))
    all {
      assert(one.steps == STEP_MAIN1 and one.board[1].field == [n2] and one.board[1].trush == [n1.card]),
      // ネクサスの上のソウルコアも、持ち主のリザーブへ
      assert(one.board[1].coreReserve == 1 and one.board[1].coreReserveSoul),
      assert(one.board[0].coreTrash == 1 and one.board[0].coreReserve == 1 and one.board[0].trush == [m]),
      assert(tHas(one, { text: "P{0}: トラッシュのコア 1 個をリザーブに置いた", nums: [1] })),
      assert(none.steps == STEP_MAIN1 and none.board[1].field == [n2] and none.board[1].trush == []),
      assert(none.board[0].coreTrash == 1 and none.board[0].coreReserve == 1),
      // 回復状態の赤のスピリット、疲労状態の青のスピリット、疲労状態の赤のネクサスは数えない。ネクサスの破壊は行う
      assert(fresh.board[1].trush == [n1.card] and fresh.board[0].coreTrash == 2 and fresh.board[0].coreReserve == 0),
      assert(blue.board[1].trush == [n1.card] and blue.board[0].coreTrash == 3 and blue.board[0].coreReserve == 0),
      assert(nexus.board[1].trush == [n1.card] and nexus.board[0].coreTrash == 2 and nexus.board[0].coreReserve == 0),
      // 支払いで消滅した疲労状態の赤のスピリットを参照できる [L ブレイククロー Q31547]。選んでいる間も、その記録は残る
      assert(gone.ask == A_NEXUS and gone.vanRed and not(gone.vanStella) and gone.board[0].field == []),
      assert(gone2.board[1].trush == [n1.card] and gone2.board[0].coreTrash == 1 and gone2.board[0].coreReserve == 1 and not(gone2.vanRed)),
    }
  }

  // ---- ハートアロー [メイン]「疲労状態の【レッドステラ】を持つ自分のスピリットがいるなら、コスト4以下の相手のネクサス1つを指定する。それを破壊する。」 ----
  run arrowTargetTest = {
    val m = tCard(0, K_ARROW, 0)
    val st = tUnit(0, K_STELLA, 0, 1, false, true)
    val n4 = tUnit(1, K_PLAIN, 0, 1, false, false)          // コスト 4
    val n3 = tUnit(1, K_SHIN, 0, 0, true, false)            // コスト 3。真界放状態でも指定できる (条件はコストだけ)
    val n5 = tUnit(1, K_COSTLY, 0, 0, false, false)         // コスト 5
    val op = { ...tBoard(1), field: [n5, n4, tUnit(1, K_ROP, 0, 1, false, false), n3] }
    val s1 = tCast(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [st], coreReserve: 2 }, op), m, [CoreReserve(2)])
    val a = nextState(s1, Pick(n3.card.id))
    val b = nextState(s1, Pick(n4.card.id))
    // 青でも【レッドステラ】を持てばよい。指定できるのが 1 つだけなら、選ばずに進む
    val blue = tCast(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [tUnit(0, K_BLUE, 0, 1, false, true)], coreReserve: 3 }, { ...op, field: [n5, n4] }),
                     m, [CoreReserve(3)])
    val only5 = tCast(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [st], coreReserve: 2 }, { ...op, field: [n5] }), m, [CoreReserve(2)])
    all {
      assert(s1.steps == STEP_ASK and s1.ask == A_NEXUS and s1.askSeat == 0 and choices(s1) == [Pick(n4.card.id), Pick(n3.card.id)]),
      assert(a.steps == STEP_MAIN1 and a.board[1].field == [n5, n4, tUnit(1, K_ROP, 0, 1, false, false)] and a.board[1].trush == [n3.card]),
      assert(a.board[1].coreReserveSoul and a.board[1].coreReserve == 0),
      // ブレイククローと違い、トラッシュのコアは動かない (st は疲労状態の赤のスピリット)
      assert(a.board[0].coreTrash == 2 and a.board[0].coreReserve == 0 and a.board[0].trush == [m]),
      assert(b.board[1].trush == [n4.card] and b.board[1].coreReserve == 1 and not(b.board[1].coreReserveSoul)),
      assert(blue.steps == STEP_MAIN1 and blue.board[1].field == [n5] and blue.board[1].trush == [n4.card]),
      assert(only5.steps == STEP_MAIN1 and only5.board[1].field == [n5] and only5.board[1].trush == [] and only5.board[0].trush == [m]),
      assert(tHas(only5, { text: "P{0}: 指定できるネクサスが無い", nums: [1] })),
    }
  }

  // 条件「疲労状態の【レッドステラ】を持つ自分のスピリットがいるなら」。満たさなければ、コストは支払うが何も起きない
  run arrowConditionTest = {
    val m = tCard(0, K_ARROW, 0)
    val n4 = tUnit(1, K_PLAIN, 0, 0, false, false)
    val no = { text: "P{0}: 疲労状態の【レッドステラ】を持つ自分のスピリットがいない", nums: [1] }
    pure def cast(f: List[Unit], r: int, pay: List[Choice], op: List[Unit]): Game =
      tCast(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: f, coreReserve: r }, { ...tBoard(1), field: op }), m, pay)
    val fresh = cast([tUnit(0, K_STELLA, 0, 1, false, false)], 2, [CoreReserve(2)], [n4])
    val other = cast([tUnit(0, K_OTHER, 0, 1, false, true)], 2, [CoreReserve(2)], [n4])
    val theirs = cast([], 3, [CoreReserve(3)], [n4, tUnit(1, K_STELLA, 0, 1, false, true)])
    // 支払いで消滅した、疲労状態の【レッドステラ】を持つスピリットも参照できる (rule.qnt の先頭の注記の「AI が決めた点」)
    val st = tUnit(0, K_STELLA, 0, 1, false, true)
    val gone = cast([st], 1, [CoreCard({ id: st.card.id, n: 1 })], [n4, tUnit(1, K_SHIN, 0, 0, false, false)])
    val gone2 = nextState(gone, Pick(n4.card.id))
    // 青の【レッドステラ】が消滅: 赤ではないので vanRed は付かない
    val bl = tUnit(0, K_BLUE, 0, 1, false, true)
    val gone3 = cast([bl], 2, [CoreCard({ id: bl.card.id, n: 1 }), CoreReserve(2)], [n4, tUnit(1, K_SHIN, 0, 0, false, false)])
    // 回復状態のものと、別のチームのものが消滅しても、条件は満たさない
    val f1 = tUnit(0, K_STELLA, 0, 1, false, false)
    val goneFresh = cast([f1], 1, [CoreCard({ id: f1.card.id, n: 1 })], [n4])
    val o1 = tUnit(0, K_OTHER, 0, 1, false, true)
    val goneOther = cast([o1], 1, [CoreCard({ id: o1.card.id, n: 1 })], [n4])
    all {
      assert(fresh.steps == STEP_MAIN1 and fresh.board[1].field == [n4] and fresh.board[0].coreTrash == 2 and tHas(fresh, no)),
      assert(other.steps == STEP_MAIN1 and other.board[1].field == [n4] and tHas(other, no)),
      assert(theirs.steps == STEP_MAIN1 and theirs.board[1].field.length() == 2 and tHas(theirs, no)),
      assert(gone.ask == A_NEXUS and gone.vanStella and gone.vanRed and gone.board[0].field == [] and gone.board[0].trush == [st.card]),
      assert(gone2.board[1].trush == [n4.card] and gone2.board[0].trush == [st.card, m] and gone2.board[0].coreTrash == 2),
      assert(not(gone2.vanStella) and not(gone2.vanRed)),
      assert(gone3.ask == A_NEXUS and gone3.vanStella and not(gone3.vanRed)),
      assert(goneFresh.board[1].field == [n4] and goneFresh.board[0].field == [] and tHas(goneFresh, no) and not(goneFresh.vanStella)),
      assert(goneOther.board[1].field == [n4] and goneOther.board[0].field == [] and tHas(goneOther, no)),
    }
  }

  // 評価値の入力: 選んでいる内容が A_NEXUS か (globals の 53 番目) と、【レッドステラ】の消滅の記録 (末尾から 2 番目)
  run nexusInputTest = {
    val m = tCard(0, K_ARROW, 0)
    val st = tUnit(0, K_STELLA, 0, 1, false, true)
    val f = [tUnit(1, K_PLAIN, 0, 0, false, false), tUnit(1, K_SHIN, 0, 0, false, false)]
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], field: [st], coreReserve: 2 }, { ...tBoard(1), field: f })
    val a = encode(tCast(s0, m, [CoreCard({ id: st.card.id, n: 1 }), CoreReserve(1)]), 0).globals
    val b = encode(tCast(s0, m, [CoreReserve(2)]), 0).globals
    all {
      assert(a[52] == 1 and b[52] == 1 and encode(s0, 0).globals[52] == 0),
      assert(a.slice(GLOBALS - 3, GLOBALS) == [1, 1, 0] and b.slice(GLOBALS - 3, GLOBALS) == [0, 0, 0]),
    }
  }

  // ---- ネクサスの配置と、フィールドのネクサス ----
  // [bs] カードはフィールドに置き、Lv1 維持コア数以上を乗せる。ネクサスは最低の Lv コストが 0 なので、コア 0 個でも置ける [S 3-3-3-3]
  run nexusPlaceTest = {
    val n = tCard(0, K_PLAIN, 0)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), hand: [n], coreReserve: 6 }, tBoard(1))
    val s1 = nextState(nextState(s0, Play(n.id)), CoreReserve(4))
    val e = nextState(s1, PutDone)
    val t = nextState(s1, CoreReserve(2))                   // 残りは PutDone だけなので、選ばずに進む
    // コア 0 個のネクサスの赤のシンボルで軽減する: コスト 2 - 1 = 1。残りの 1 個を乗せる (どれも選べるものが 1 つだけなので、選ばずに進む)
    val r = tCard(0, K_ROP, 0)
    val c1 = nextState({ ...e, board: e.board.replaceAt(0, { ...e.board[0], hand: [r] }) }, Play(r.id))
    all {
      assert(choices(s0) == [Play(n.id), EndStep]),
      assert(describe(s0, Play(n.id)) == { label: { text: "配置: {card} (支払うコスト {0})", nums: [4] }, item: n.id }),
      assert(s1.steps == STEP_PLACE and choices(s1) == [CoreReserve(1), CoreReserve(2), PutDone]),
      assert(e.steps == STEP_MAIN1 and e.board[0].field == [{ card: n, cores: 0, soul: false, tired: false }] and e.board[0].coreReserve == 2),
      assert(tHas(e, { text: "P{0}: フィールドに #{4} を置いた (コア {1} 個、Lv{2})", nums: [1, 0, 1, 0, n.id] })),
      assert(t.steps == STEP_MAIN1 and unitLevel(t.board[0].field[0]) == 2 and t.board[0].coreReserve == 0),
      assert(c1.steps == STEP_MAIN1 and c1.board[0].coreTrash == 4 + 1 and c1.board[0].coreReserve == 0 and unitCores(c1.board[0].field[1]) == 1),
      // 画面: ネクサスが持つのは Lv で、BP は出さない [S 3-3-3]
      assert(view(e, 0).sides[0].zones[0].items[0].detail == { text: "#{5} / コスト {0} / コア {1} / Lv{2}", nums: [4, 0, 1, 0, 0, n.id] }),
    }
  }

  // [bs] SPIRITS はアタック・ブロックできる / NEXUS はできない。コアの移動はネクサスにもできて、コアが無くなっても消滅しない [S 3-3-3-3、7-6-1-2-2]
  run nexusFieldTest = {
    val n = tUnit(0, K_PLAIN, 0, 1, false, false)
    val u = tUnit(0, K_ROP, 0, 1, false, false)
    val s0 = tGame(STEP_MAIN1, { ...tBoard(0), field: [n, u], coreReserve: 1 }, tBoard(1))
    val d = nextState(s0, MoveDown(n.card.id))
    val o = nextState(s0, MoveOver({ src: n.card.id, dst: u.card.id }))
    val i = nextState(s0, MoveOver({ src: u.card.id, dst: n.card.id }))
    val up = nextState(s0, MoveUp(n.card.id))
    val at = nextState(s0, EndStep)
    // アタックされた側にネクサスしかいなければ、ブロックは選べない (パスしかできない所は進み、ライフが減る)
    val b0 = tGame(STEP_ATTACK, { ...tBoard(0), field: [u] }, { ...tBoard(1), field: [tUnit(1, K_PLAIN, 0, 0, false, false)] })
    val b1 = nextState(b0, Attack(u.card.id))
    // フレイムストーム「相手のスピリット3体まで」は、ネクサスを指定できない
    val m = tCard(0, K_STORM, 0)
    val w = [tUnit(1, K_PLAIN, 0, 0, false, false), tUnit(1, K_ROP, 0, 1, false, false)]
    val q = nextState(nextState(tGame(STEP_MAIN1, { ...tBoard(0), hand: [m], coreReserve: 6 }, { ...tBoard(1), field: w }), Use({ id: m.id, eff: 1, soul: false })),
                      CoreReserve(6))
    all {
      assert(d.board[0].field == [{ ...n, cores: 0 }, u] and d.board[0].coreReserve == 2 and d.board[0].trush == []),
      assert(o.board[0].field == [{ ...n, cores: 0 }, { ...u, cores: 2 }] and o.board[0].trush == []),
      assert(i.board[0].field == [{ ...n, cores: 2 }] and i.board[0].trush == [u.card]),
      assert(tHas(i, { text: "P{0}: コアの移動 フィールドの #{4} の上のコア 1 個を #{5} に置いた (コア {1} 個、Lv{2})",
                       nums: [1, 2, 2, 0, u.card.id, n.card.id] })),
      assert(tHas(up, { text: "P{0}: コアの移動 リザーブのコア 1 個をフィールドの #{4} に置いた (コア {1} 個、Lv{2})", nums: [1, 2, 2, 0, n.card.id] })),
      assert(at.steps == STEP_ATTACK and choices(at) == [Attack(u.card.id), EndStep]),
      assert(b1.board[1].life == LIFE - 1 and b1.board[1].field.length() == 1 and b1.attacker == -1),
      assert(q.ask == A_STORM and choices(q) == [Pick(w[1].card.id), PickDone]),
    }
  }
}
