// 🤖 AI 生成: 進行 (rules/rule.qnt) の確認が、進行の誤りを検出できるかの確認。
// 進行の 1 か所をわざと誤った内容に変え、場面ごとのテスト (tests/rule_test.qnt) か不変条件 (inv) が失敗することを確かめる
// 使い方 (プロジェクトの場所で):
//   node .agents\skills\bs-ruleengine1\scripts\rule-mutants.cjs <プロジェクトの場所> <作業用の場所> [<名前の一部>] [--nexus] [--shard=<組>/<組の数>] [--all] [--check]
//   作業用の場所は build\mutants など (中身は作り直す)。プロジェクトの rules/ と tests/ は書き換えない。写しは始めに 1 度だけ取る
//   3 つ目の引数を付けると、名前にそれを含むものだけを実行する。コンマで区切って並べると、その名前のものだけを実行する (例 reserve4,life-four)
//   --shard=1/2 と --shard=2/2 のように組に分けると、作業用の場所を別にして同時に動かせる (1 組は 1 プロセス)
//   --all を付けると、by だけでなく全部のテストを流し、失敗したテストをすべて出す
//   --nexus を付けると、kind が 'nexus' のものだけを、確認用のデッキ (tests/nexus_deck.qnt) に置き換えた写しと tests/nexus_test.qnt で確かめる。
//     付けなければ、それ以外のものを確かめる (この 2 回で全部。--check も 2 回に分かれる)
//   --check を付けると、変える所が 1 か所ずつあるかと、名前の重なり、by の名前だけを確かめて終える (1 秒ほど)。進行かテストを直したら、先にこれを行う
// 出力: 1 件ごとに「検出」(失敗したテストの名前、または inv の違反) か「見逃し」。最初に、変えていない進行が通ることを確かめる
// 終了コード: 見逃し・変える所が見つからない・読み込みか型検査で失敗 (誤りの入れ方が不正) が 1 件でもあれば 1
// 進め方: 1 件ごとに写しを作って quint を起動すると、読み込みと型検査をそのたびにやり直す (1 件 1〜4 分)。そこで
//   1. 変えた定義を「元の名前__m番号」という別の定義として、進行の写しに並べて足す
//   2. 読み込みと型検査をまとめて 1 度だけ行う (quint のコマンドと同じ関数。型検査は、変えないテストのファイルを除く)。
//      型の注釈が無い定義は、推論された型が元の定義と違えば、誤りの入れ方が不正とする
//   3. 1 件ごとに、元の定義を参照している所の参照先を変えた定義に差し替えて、テストか無作為の対戦を実行し、元に戻す
//      (quint test / quint run の --backend typescript と同じ関数。評価器は 1 回ごとに新しく作られるので、前の件の結果は残らない)
//   先に by のテストだけを流し、それで見つからない時に全部のテストを流す (検出かどうかの判定は、全部を流すのと同じ)
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const params = process.argv.slice(2).filter(x => !x.startsWith('--'));
if (params.length < 2) {
  console.log('usage: node rule-mutants.cjs <プロジェクトの場所> <作業用の場所> [<名前の一部>] [--nexus] [--shard=<組>/<組の数>] [--all] [--check]');
  process.exit(2);
}
const project = path.resolve(params[0]);
const work = path.resolve(params[1]);
if ((project + path.sep).startsWith(work + path.sep)) { console.log('作業用の場所は中身を作り直すので、プロジェクトを含む場所は使えない: ' + work); process.exit(2); }
const only = params[2] || '';
const [shard, shards] = ((process.argv.find(x => x.startsWith('--shard=')) || '--shard=1/1').slice(8)).split('/').map(Number);
const all = process.argv.includes('--all');
const nexus = process.argv.includes('--nexus');
const testFile = nexus ? 'tests/nexus_test.qnt' : 'tests/rule_test.qnt', testMain = nexus ? 'nexusTest' : 'ruleTest';

// kind: 'test' = 場面ごとのテストが失敗するはず / 'inv' = 不変条件が破れるはず / 'nexus' = 確認用のデッキの場面ごとのテストが失敗するはず (--nexus)
// from は rules/rule.qnt の中に 1 か所だけある文字列 (1 つの定義の中に収まること)。by は先に流すテスト (その誤りを見つけるはずのもの)
const mutants = [
  // ---- 初期状態・マリガン・ターンの進行 ([bs]) ----
  { name: 'reserve4', what: '最初のリザーブのコアが 4 個 + ソウルコア', kind: 'test', by: 'initialTest,mulliganTest',
    from: 'pure val RESERVE_CORES = 3', to: 'pure val RESERVE_CORES = 4' },
  { name: 'life-four', what: '最初のライフのコアが 4 個', kind: 'test', by: 'initialTest,firstTurnTest',
    from: 'pure val LIFE = 5', to: 'pure val LIFE = 4' },
  { name: 'hand-three', what: '最初の手札が 3 枚', kind: 'test', by: 'initialTest,mulliganTest',
    from: 'deck: cards.slice(OPENING_HAND, cards.length()), hand: cards.slice(0, OPENING_HAND), field: [], trush: [], removed: [],',
    to: 'deck: cards.slice(3, cards.length()), hand: cards.slice(0, 3), field: [], trush: [], removed: [],' },
  { name: 'no-shuffle', what: '最初にデッキをシャッフルしない', kind: 'test', by: 'initialTest',
    from: 'val d0 = shuffle(deckCards(0), normSeed(seed))', to: 'val d0 = { out: deckCards(0), rng: normSeed(seed) }' },
  { name: 'first-fixed', what: '先攻がいつも席 0', kind: 'test', by: 'initialTest',
    from: 'val first = rngBelow(r, 2)', to: 'val first = 0' },
  { name: 'mulligan-second-first', what: 'マリガンを後攻から選ぶ', kind: 'test', by: 'initialTest,mulliganTest',
    from: 'ask: A_MULLIGAN, askSeat: first, askN: 0,', to: 'ask: A_MULLIGAN, askSeat: 1 - first, askN: 0,' },
  { name: 'mulligan-first-only', what: 'マリガンを先攻しか選べない', kind: 'test', by: 'mulliganTest',
    from: 'if (s.askSeat == s.first) { ...s, askSeat: 1 - s.first }', to: 'if (false) { ...s, askSeat: 1 - s.first }' },
  { name: 'mulligan-forced', what: '引き直さないを選んでも引き直す', kind: 'test', by: 'mulliganTest',
    from: 'mulliganNext(if (yes) say(redraw(s, s.askSeat),', to: 'mulliganNext(if (true) say(redraw(s, s.askSeat),' },
  { name: 'mulligan-no-shuffle', what: '引き直しでデッキを並べ替えない', kind: 'test', by: 'mulliganTest',
    from: 'val d = shuffle(p.hand.concat(p.deck), s.rng)', to: 'val d = { out: p.hand.concat(p.deck), rng: s.rng }' },
  { name: 'core-on-turn1', what: '先攻の最初のターンにもコアステップがある', kind: 'test', by: 'mulliganTest,turnFlowTest',
    from: 'if (s.turn == 1) { ...s, steps: STEP_DRAW }', to: 'if (false) { ...s, steps: STEP_DRAW }' },
  { name: 'attack-on-turn1', what: '先攻の最初のターンにも ATTACK と 2 回目の MAIN がある', kind: 'test', by: 'turnFlowTest,firstTurnTest',
    from: 'if (s.steps == STEP_MAIN1) { ...s, steps: if (s.turn == 1) STEP_END else STEP_ATTACK }',
    to: 'if (s.steps == STEP_MAIN1) { ...s, steps: STEP_ATTACK }' },
  { name: 'main2-on-turn1', what: '先攻の最初のターンにも 2 回目の MAIN がある', kind: 'test', by: 'turnFlowTest,firstTurnTest',
    from: 'if (s.steps == STEP_MAIN1) { ...s, steps: if (s.turn == 1) STEP_END else STEP_ATTACK }',
    to: 'if (s.steps == STEP_MAIN1) { ...s, steps: if (s.turn == 1) STEP_MAIN2 else STEP_ATTACK }' },
  { name: 'no-main2', what: '2 回目のメインステップが無い', kind: 'test', by: 'turnFlowTest,toAttackStepTest',
    from: 'else if (s.steps == STEP_ATTACK) { ...s, steps: STEP_MAIN2 }', to: 'else if (s.steps == STEP_ATTACK) { ...s, steps: STEP_END }' },
  { name: 'no-draw', what: 'ドローステップで引かない', kind: 'test', by: 'mulliganTest,turnFlowTest',
    from: 'pure def drawStep(s: Game): Game = { ...withBoard(s, s.player, drawCards(s.board[s.player], 1)), steps: STEP_REFRESH }',
    to: 'pure def drawStep(s: Game): Game = { ...s, steps: STEP_REFRESH }' },
  { name: 'deck-out-ignored', what: 'デッキが 0 枚でも負けにならない', kind: 'test', by: 'deckOutTest',
    from: 'if (s.board[s.player].deck.length() == 0)', to: 'if (false)' },
  { name: 'refresh-no-cores', what: 'リフレッシュステップでトラッシュのコアが戻らない', kind: 'test', by: 'refreshTest',
    from: 'coreReserve: p.coreReserve + p.coreTrash, coreTrash: 0,', to: 'coreReserve: p.coreReserve, coreTrash: p.coreTrash,' },
  { name: 'refresh-no-untire', what: 'リフレッシュステップで回復しない', kind: 'test', by: 'refreshTest',
    from: 'field: p.field.foldl([], (acc, u) => acc.append({ ...u, tired: false })),', to: 'field: p.field,' },
  { name: 'bpup-stays', what: '「このターン中」の BP+ がエンドステップで終わらない', kind: 'test', by: 'refreshTest',
    from: '{ ...s, board: [{ ...s.board[0], effects: [] }, { ...s.board[1], effects: [] }], scan: 0, steps: STEP_END_FX }',
    to: '{ ...s, scan: 0, steps: STEP_END_FX }' },
  { name: 'turn-flags-stay', what: 'ライフが減った記録がターンの終わりに戻らない', kind: 'test', by: 'refreshTest',
    from: 'pure def resetTurn(p: Board): Board = { ...p, lifeLost: false, awake: false, zeku: false }',
    to: 'pure def resetTurn(p: Board): Board = { ...p, awake: false, zeku: false }' },
  // ---- コストと配置 ([bs]) ----
  { name: 'reduce-no-cap', what: '軽減に、軽減シンボルの数の上限が無い', kind: 'test', by: 'reductionTest,effectsTest',
    from: 'a + lesser(k.cutColors.select(x => x == col).length(), have.select(x => x == col).length()))',
    to: 'a + (if (k.cutColors.select(x => x == col).length() > 0) have.select(x => x == col).length() else 0))' },
  { name: 'reduce-any-color', what: '軽減が、シンボルの色を見ない', kind: 'test', by: 'reductionTest',
    from: 'a + lesser(k.cutColors.select(x => x == col).length(), have.select(x => x == col).length()))',
    to: 'a + lesser(k.cutColors.select(x => x == col).length(), have.length()))' },
  { name: 'play-without-lv1', what: 'スピリットを使えるかの判定に、最低の Lv コストぶんのコアを数えない', kind: 'test', by: 'playableTest,riteniaSummonTest',
    from: '(k.spirit or k.nexus) and totalCores(p) >= bestCost(p, c) + k.lv1', to: '(k.spirit or k.nexus) and totalCores(p) >= bestCost(p, c)' },
  { name: 'overpay', what: 'コストを過剰に支払える', kind: 'test', by: 'summonTest,flashTest',
    from: 'coreChoices(s.board[s.user], s.payLeft)', to: 'coreChoices(s.board[s.user], s.payLeft + 1)' },
  { name: 'pay-to-reserve', what: '支払ったコアがトラッシュに行かず、リザーブに戻る', kind: 'test', by: 'summonTest,autoPlaceTest',
    from: '...withBoard(s, s.user, { ...p, coreTrash: p.coreTrash + n, coreTrashSoul: p.coreTrashSoul or soul }),',
    to: '...withBoard(s, s.user, { ...p, coreReserve: p.coreReserve + n, coreReserveSoul: p.coreReserveSoul or soul }),' },
  { name: 'place-below-lv1', what: '最低の Lv コストに届かなくてもフィールドに置ける', kind: 'test', by: 'summonTest,autoPlaceTest',
    from: 'if (s.placed + bit(s.placedSoul) >= s.pending.foldl(0, (a, c) => info(c).lv1)) cs.append(PutDone) else cs', to: 'cs.append(PutDone)' },
  { name: 'summon-tired', what: '置いたスピリットが疲労状態', kind: 'test', by: 'summonTest,autoPlaceTest',
    from: 'acc.append({ card: c, cores: s.placed, soul: s.placedSoul, tired: false })',
    to: 'acc.append({ card: c, cores: s.placed, soul: s.placedSoul, tired: true })' },
  { name: 'no-vanish', what: 'コアが最低の Lv コストより少なくなっても消滅しない', kind: 'test', by: 'coreMoveDownTest,coreMoveSoulTest',
    from: 'if (unitCores(u2) < info(u.card).lv1)', to: 'if (false)' },
  { name: 'magic-not-trashed', what: '使ったマジックがトラッシュに行かず、手札に戻る', kind: 'test', by: 'payFromFieldTest,flashTest',
    from: '...withBoard(s, seat, { ...p, trush: p.trush.concat(s.pending) }),',
    to: '...withBoard(s, seat, { ...p, hand: p.hand.concat(s.pending) }),' },
  // ---- アタックとブロック ([bs] と [S 8-1]) ----
  { name: 'attack-tired', what: '疲労状態のスピリットでもアタックできる', kind: 'test', by: 'attackUnblockedTest,attackAgainTest',
    from: 'not(u.tired) and info(u.card).spirit and (info(u.card).fx != FX_RARAIA or u.soul))',
    to: 'info(u.card).spirit and (info(u.card).fx != FX_RARAIA or u.soul))' },
  { name: 'block-tired', what: '疲労状態のスピリットでもブロックできる', kind: 'test', by: 'blockHigherTest,valdiTest',
    from: 'val bl = s.board[1 - s.player].field.select(u => not(u.tired) and info(u.card).spirit)',
    to: 'val bl = s.board[1 - s.player].field.select(u => info(u.card).spirit)' },
  { name: 'attack-no-tire', what: 'アタックしても疲労しない', kind: 'test', by: 'attackUnblockedTest,attackAgainTest',
    from: '    val p = s.board[s.player]\n    val p2 = { ...p, field: p.field.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: true } else u)) }',
    to: '    val p = s.board[s.player]\n    val p2 = { ...p, field: p.field.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: false } else u)) }' },
  { name: 'block-no-tire', what: 'ブロックしても疲労しない', kind: 'test', by: 'blockLowerTest,blockFlashTest',
    from: '    val p = s.board[seat]\n    val p2 = { ...p, field: p.field.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: true } else u)) }',
    to: '    val p = s.board[seat]\n    val p2 = { ...p, field: p.field.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: false } else u)) }' },
  { name: 'flash-attacker-first', what: 'ATTACK_FLASH の権利が、アタックしている側から始まる', kind: 'test', by: 'flashTest,attackFlashEndTest',
    from: 'pure def toAttackFlash(s: Game): Game = { ...s, flashSeat: 1 - s.player, passes: 0, steps: STEP_ATTACK_FLASH }',
    to: 'pure def toAttackFlash(s: Game): Game = { ...s, flashSeat: s.player, passes: 0, steps: STEP_ATTACK_FLASH }' },
  { name: 'block-flash-attacker-first', what: 'BLOCK_FLASH の権利が、アタックしている側から始まる', kind: 'test', by: 'blockFlashTest',
    from: 'val s2 = { ...s, flashSeat: 1 - s.player, passes: 0, steps: STEP_BLOCK_FLASH }',
    to: 'val s2 = { ...s, flashSeat: s.player, passes: 0, steps: STEP_BLOCK_FLASH }' },
  { name: 'attack-flash-seat-fixed', what: 'ATTACK_FLASH の権利が、いつも席 1 から始まる (席 1 のアタックでも)', kind: 'test', by: 'flashSeatTest',
    from: 'pure def toAttackFlash(s: Game): Game = { ...s, flashSeat: 1 - s.player, passes: 0, steps: STEP_ATTACK_FLASH }',
    to: 'pure def toAttackFlash(s: Game): Game = { ...s, flashSeat: 1, passes: 0, steps: STEP_ATTACK_FLASH }' },
  { name: 'block-flash-seat-fixed', what: 'BLOCK_FLASH の権利が、いつも席 1 から始まる (席 1 のアタックでも)', kind: 'test', by: 'flashSeatTest',
    from: 'val s2 = { ...s, flashSeat: 1 - s.player, passes: 0, steps: STEP_BLOCK_FLASH }',
    to: 'val s2 = { ...s, flashSeat: 1, passes: 0, steps: STEP_BLOCK_FLASH }' },
  { name: 'flash-keep-right', what: 'フラッシュで使った後、権利がもう一方の席に移らない', kind: 'test', by: 'flashTest,attackFlashEndTest',
    from: '{ ...s2, flashSeat: 1 - seat, passes: 0 }', to: '{ ...s2, flashSeat: seat, passes: 0 }' },
  { name: 'attack-flash-one-pass', what: 'ATTACK_FLASH がパス 1 回で終わる', kind: 'test', by: 'flashTest',
    from: 'if (s.passes >= 1) { ...s, passes: 0, steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }',
    to: 'if (s.passes >= 1 or s.steps == STEP_ATTACK_FLASH) { ...s, passes: 0, steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }' },
  { name: 'block-flash-one-pass', what: 'BLOCK_FLASH がパス 1 回で終わる', kind: 'test', by: 'blockFlashTest',
    from: 'if (s.passes >= 1) { ...s, passes: 0, steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }',
    to: 'if (s.passes >= 1 or s.steps == STEP_BLOCK_FLASH) { ...s, passes: 0, steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }' },
  { name: 'flash-three-passes', what: 'フラッシュが、パスが 3 回続くまで終わらない', kind: 'test', by: 'flashTest,blockFlashTest',
    from: '        if (s.passes >= 1) { ...s, passes: 0, steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }\n        else { ...s, passes: 1, flashSeat: 1 - s.flashSeat }',
    to: '        if (s.passes >= 2) { ...s, passes: 0, steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }\n        else { ...s, passes: s.passes + 1, flashSeat: 1 - s.flashSeat }' },
  { name: 'flash-pass-keeps-right', what: 'フラッシュでパスしても、権利がもう一方の席に移らない', kind: 'test', by: 'flashTest,blockFlashTest',
    from: 'else { ...s, passes: 1, flashSeat: 1 - s.flashSeat }', to: 'else { ...s, passes: 1 }' },
  { name: 'flash-use-keeps-passes', what: 'フラッシュで使った後も、続けてパスした数が 0 に戻らない', kind: 'test', by: 'blockFlashTest,flashTest',
    from: '{ ...s2, flashSeat: 1 - seat, passes: 0 }', to: '{ ...s2, flashSeat: 1 - seat }' },
  { name: 'attack-flash-round', what: 'ATTACK_FLASH が、両方がパスした巡でだけ終わる (相手が使った巡では終わらない)', kind: 'test', by: 'attackFlashEndTest',
    from: '        if (s.passes >= 1) { ...s, passes: 0, steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }\n        else { ...s, passes: 1, flashSeat: 1 - s.flashSeat }',
    to: '        if (s.steps == STEP_ATTACK_FLASH) {\n          if (s.flashSeat != s.player) { ...s, passes: 1, flashSeat: s.player }\n          else if (s.passes >= 1) { ...s, passes: 0, steps: STEP_BLOCK }\n          else { ...s, passes: 0, flashSeat: 1 - s.player }\n        }\n        else if (s.passes >= 1) { ...s, passes: 0, steps: STEP_RESOLVE }\n        else { ...s, passes: 1, flashSeat: 1 - s.flashSeat }' },
  { name: 'block-flash-round', what: 'BLOCK_FLASH が、両方がパスした巡でだけ終わる (相手が使った巡では終わらない。2026-12-30 22:27 より前の bs.md の形)', kind: 'test', by: 'blockFlashTest',
    from: '        if (s.passes >= 1) { ...s, passes: 0, steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }\n        else { ...s, passes: 1, flashSeat: 1 - s.flashSeat }',
    to: '        if (s.steps == STEP_BLOCK_FLASH) {\n          if (s.flashSeat != s.player) { ...s, passes: 1, flashSeat: s.player }\n          else if (s.passes >= 1) { ...s, passes: 0, steps: STEP_RESOLVE }\n          else { ...s, passes: 0, flashSeat: 1 - s.player }\n        }\n        else if (s.passes >= 1) { ...s, passes: 0, steps: STEP_BLOCK }\n        else { ...s, passes: 1, flashSeat: 1 - s.flashSeat }' },
  { name: 'attack-flash-skips-block', what: 'ATTACK_FLASH の後、BLOCK 宣言に進まずにバトルを解決する', kind: 'test', by: 'attackFlashEndTest',
    from: 'steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }', to: 'steps: STEP_RESOLVE }' },
  { name: 'block-flash-back-to-block', what: 'BLOCK_FLASH の後、もう 1 度 BLOCK 宣言に戻る', kind: 'test', by: 'valdiTest',
    from: 'steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }', to: 'steps: STEP_BLOCK }' },
  { name: 'flash-attacker-pass-ends', what: 'フラッシュが、アタックしている側のパスで終わる (続けて 2 回目でなくても)', kind: 'test', by: 'flashAgainTest',
    from: 'if (s.passes >= 1) { ...s, passes: 0, steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }',
    to: 'if (s.passes >= 1 or s.flashSeat == s.player) { ...s, passes: 0, steps: if (s.steps == STEP_ATTACK_FLASH) STEP_BLOCK else STEP_RESOLVE }' },
  { name: 'flash-end-keeps-passes', what: 'フラッシュを終えた後に、続けてパスした数が局面に残る', kind: 'test', by: 'attackFlashEndTest',
    from: 'if (s.passes >= 1) { ...s, passes: 0, steps: if', to: 'if (s.passes >= 1) { ...s, steps: if' },
  { name: 'life-two', what: 'ライフの減る数がシンボルの数でない (常に 2)', kind: 'test', by: 'attackUnblockedTest,attackAgainTest',
    from: 'val hit = lesser(a.foldl(0, (x, u) => info(u.card).symbols), pd.life)', to: 'val hit = lesser(a.foldl(0, (x, u) => 2), pd.life)' },
  { name: 'life-core-lost', what: '減ったライフのコアがリザーブに行かない', kind: 'test', by: 'attackUnblockedTest,attackAgainTest',
    from: '{ ...pd, life: left, coreReserve: pd.coreReserve + hit, lifeLost: pd.lifeLost or hit > 0 }',
    to: '{ ...pd, life: left, lifeLost: pd.lifeLost or hit > 0 }' },
  { name: 'life-lost-not-set', what: 'ライフが減った記録が付かない', kind: 'test', by: 'attackUnblockedTest',
    from: '{ ...pd, life: left, coreReserve: pd.coreReserve + hit, lifeLost: pd.lifeLost or hit > 0 }',
    to: '{ ...pd, life: left, coreReserve: pd.coreReserve + hit, lifeLost: pd.lifeLost }' },
  { name: 'life-zero-ignored', what: 'ライフが 0 になっても終わらない', kind: 'test', by: 'lifeZeroTest',
    from: 'else if (left == 0)', to: 'else if (false)' },
  { name: 'bp-equal-one-side', what: 'BP が同じ時に、アタックした側だけ破壊', kind: 'test', by: 'blockEqualTest,zekuTest',
    from: 'if (bb <= ba) destroyUnit(pd, s.blocker) else pd', to: 'if (bb < ba) destroyUnit(pd, s.blocker) else pd' },
  { name: 'bp-reversed', what: 'BP の高い方を破壊', kind: 'test', by: 'blockLowerTest,blockHigherTest',
    from: 'if (ba <= bb) destroyUnit(pa, s.attacker) else pa', to: 'if (ba >= bb) destroyUnit(pa, s.attacker) else pa' },
  { name: 'gone-attacker-hits', what: 'アタックしたスピリットがいなくなっていても、ライフが 1 減る', kind: 'test', by: 'attackerGoneTest',
    from: 'val hit = lesser(a.foldl(0, (x, u) => info(u.card).symbols), pd.life)', to: 'val hit = lesser(1, pd.life)' },
  { name: 'destroy-cores-to-trash', what: '破壊されたスピリットの上のコアがリザーブに行かない', kind: 'test', by: 'blockLowerTest,blockEqualTest',
    from: '{ ...acc, trush: acc.trush.append(u.card), coreReserve: acc.coreReserve + u.cores, coreReserveSoul: acc.coreReserveSoul or u.soul,\n',
    to: '{ ...acc, trush: acc.trush.append(u.card), coreTrash: acc.coreTrash + u.cores, coreReserveSoul: acc.coreReserveSoul or u.soul,\n' },
  // ---- 《継召》《ソウルマジック》 ----
  { name: 'keisho-any-color', what: '《継召》で、軽減シンボルと色が合わない EX シンボルのカードも除外できる', kind: 'test', by: 'reductionTest,riteniaSummonTest',
    from: 'else p.trush.select(x => info(x).exColors.select(col => k.cutColors.select(y => y == col).length() > 0).length() > 0)',
    to: 'else p.trush.select(x => info(x).exColors.length() > 0)' },
  { name: 'keisho-no-limit', what: '《継召》で、軽減シンボルの数より多く除外できる', kind: 'test', by: 'riteniaSummonTest',
    from: 'if (ex.length() >= info(c).cutColors.length()) [] else firstOfKinds(keishoPool(p, c))', to: 'firstOfKinds(keishoPool(p, c))' },
  { name: 'keisho-stays-in-trash', what: '《継召》で除外したカードがトラッシュに残る', kind: 'test', by: 'riteniaSummonTest,blazeTest',
    from: '{ ...me, trush: me.trush.select(c => c.id != id), removed: me.removed.concat(x) }', to: '{ ...me, removed: me.removed.concat(x) }' },
  { name: 'keisho-no-reduction', what: '《継召》で除外しても軽減されない', kind: 'test', by: 'reductionTest,riteniaSummonTest',
    from: 'val have = fieldColors(p).concat(ex.foldl([], (acc, x) => acc.concat(info(x).exColors)))', to: 'val have = fieldColors(p)' },
  { name: 'soul-magic-no-symbol', what: '《ソウルマジック》が、指定されたシンボルがフィールドに無くても使える', kind: 'test', by: 'ripperTest,soulMagicTest',
    from: 'k.soulColors.foldl(true, (ok, col) => ok and have.select(x => x == col).length() > 0),', to: 'true,' },
  { name: 'soul-magic-trash-soul', what: '《ソウルマジック》が、ソウルコアがトラッシュにあっても使える', kind: 'test', by: 'soulMagicTest',
    from: 'p.coreReserveSoul or p.field.select(u => u.soul).length() > 0,', to: 'true,' },
  { name: 'soul-magic-keeps-soul', what: '《ソウルマジック》で支払ったソウルコアがリザーブに残る', kind: 'test', by: 'soulMagicTest',
    from: 'val p2 = if (p1.coreReserveSoul) { ...p1, coreReserveSoul: false }', to: 'val p2 = if (p1.coreReserveSoul) p1' },
  // ---- カードの効果 ([L]) ----
  { name: 'raraia-attacks', what: 'ラライア: ソウルコアが無くてもアタックできる', kind: 'test', by: 'raraiaTest',
    from: '(info(u.card).fx != FX_RARAIA or u.soul)', to: '(true)' },
  { name: 'faltex-no-bp', what: 'ファルテックス: アタック中に BP+2000 されない', kind: 'test', by: 'faltexTest',
    from: '+ (if (attacking and k.fx == FX_FALTEX) 2000 else 0)', to: '+ 0' },
  { name: 'faltex-draw-any-hand', what: 'ファルテックス: 手札が 6 枚以上でもドローする', kind: 'test', by: 'faltexTest',
    from: 'unitLevel(u)) == 2 and p.hand.length() <= 5 and p.deck.length() > 0)', to: 'unitLevel(u)) == 2 and p.deck.length() > 0)' },
  { name: 'faltex-draw-lv1', what: 'ファルテックス: Lv1 でもドローする', kind: 'test', by: 'faltexTest',
    from: 'if (fx == FX_FALTEX and a.foldl(0, (x, u) => unitLevel(u)) == 2 and p.hand.length() <= 5', to: 'if (fx == FX_FALTEX and p.hand.length() <= 5' },
  { name: 'ritenia-no-bonus', what: 'リテニア: 継召で除外しても指定する BP が増えない', kind: 'test', by: 'riteniaSummonTest',
    from: 'val limit = 4000 + 2000 * kumoRenEx(s.exList)', to: 'val limit = 4000' },
  { name: 'ritenia-any-family', what: 'リテニア: 系統が 紅雲/煉翼 でないカードの EX シンボルでも指定する BP が増える', kind: 'test', by: 'riteniaSummonTest',
    from: 'l.foldl(0, (a, x) => if (info(x).kumoRen) a + info(x).exColors.length() else a)',
    to: 'l.foldl(0, (a, x) => a + info(x).exColors.length())' },
  { name: 'ritenia-end-lv1', what: 'リテニア: Lv1 でもエンドステップの効果を発揮する', kind: 'test', by: 'riteniaEndTest',
    from: 'info(p.field[j].card).fx == FX_RITENIA and unitLevel(p.field[j]) == 2) j else found)',
    to: 'info(p.field[j].card).fx == FX_RITENIA) j else found)' },
  { name: 'ritenia-end-no-core', what: 'リテニア: トラッシュにコアが無くても選ぶ所が出る', kind: 'test', by: 'riteniaEndTest',
    from: 'if (i < 0 or p.coreTrash == 0) { ...s, steps: STEP_TURN_END }', to: 'if (i < 0) { ...s, steps: STEP_TURN_END }' },
  { name: 'valdi-no-clash', what: 'ヴァルディガイヤー: 【激突】でも「ブロックしない」を選べる', kind: 'test', by: 'valdiTest',
    from: 'if (clash and bl.length() > 0) bl else bl.append(TakeLife)', to: 'bl.append(TakeLife)' },
  { name: 'valdi-refresh-lv1', what: 'ヴァルディガイヤー: Lv1 でもブロックされた時に回復する', kind: 'test', by: 'valdiTest',
    from: 'info(u.card).fx == FX_VALDI and unitLevel(u) == 2 and u.tired)', to: 'info(u.card).fx == FX_VALDI and u.tired)' },
  { name: 'valdi-refresh-any-bp', what: 'ヴァルディガイヤー: BP 5000 を超えるスピリットにブロックされても回復する', kind: 'test', by: 'valdiTest',
    from: 'foldl(false, (x, u) => unitBp(s, u) <= 5000)', to: 'foldl(false, (x, u) => true)' },
  { name: 'zeku-awake-twice', what: 'ゼクーガ: 【ソウル覚醒】をターンに 2 回使える', kind: 'test', by: 'zekuTest',
    from: 'else if (fx == FX_ZEKU and not(p.awake)', to: 'else if (fx == FX_ZEKU' },
  { name: 'zeku-awake-reserve', what: 'ゼクーガ: リザーブのソウルコアでも【ソウル覚醒】を使える', kind: 'test', by: 'zekuTest',
    from: 'and (p.coreTrashSoul or p.field.select(u => u.soul and u.card.id != s.attacker).length() > 0))',
    to: 'and (p.coreTrashSoul or p.coreReserveSoul or p.field.select(u => u.soul and u.card.id != s.attacker).length() > 0))' },
  { name: 'zeku-awake-no-refresh', what: 'ゼクーガ: 【ソウル覚醒】で回復しない', kind: 'test', by: 'zekuTest',
    from: '{ ...u, soul: true, tired: false } else u))', to: '{ ...u, soul: true } else u))' },
  { name: 'zeku-awake-soul-dup', what: 'ゼクーガ: 【ソウル覚醒】で、トラッシュのソウルコアが残る', kind: 'test', by: 'zekuTest',
    from: 'val p1 = if (p.coreTrashSoul) { ...p, coreTrashSoul: false }', to: 'val p1 = if (p.coreTrashSoul) p' },
  { name: 'zeku-end-lv1', what: 'ゼクーガ: Lv1 でもバトル終了時の効果を発揮する', kind: 'test', by: 'zekuTest',
    from: 'info(u.card).fx == FX_ZEKU and unitLevel(u) == 2)', to: 'info(u.card).fx == FX_ZEKU)' },
  { name: 'zeku-end-twice', what: 'ゼクーガ: バトル終了時の効果をターンに 2 回使える', kind: 'test', by: 'zekuTest',
    from: 'and not(pa.zeku) and pd.life > 0) {', to: 'and pd.life > 0) {' },
  { name: 'zeku-end-core-lost', what: 'ゼクーガ: バトル終了時の効果で減ったライフのコアが相手のリザーブに行かない', kind: 'test', by: 'zekuTest',
    from: 'dfn, { ...pd, life: left, coreReserve: pd.coreReserve + 1, lifeLost: true })', to: 'dfn, { ...pd, life: left, lifeLost: true })' },
  { name: 'leon-own-spared', what: 'レオン・ハウル: 自分のスピリットを指定しない', kind: 'test', by: 'leonTest',
    from: 'val targets = spiritsUpTo(s, me, 4000).concat(spiritsUpTo(s, op, 4000))', to: 'val targets = spiritsUpTo(s, op, 4000)' },
  { name: 'leon-no-draw', what: 'レオン・ハウル: 破壊してもドローしない', kind: 'test', by: 'leonTest',
    from: 'withBoard(withBoard(s, seat, drawCards(me, n)), 1 - seat,', to: 'withBoard(withBoard(s, seat, me), 1 - seat,' },
  { name: 'leon-six', what: 'レオン・ハウル: 6 体まで指定する', kind: 'test', by: 'leonTest',
    from: 'if (pk.length() >= 5) leonResolve(s, pk) else { ...s, picked: pk }', to: 'if (pk.length() >= 6) leonResolve(s, pk) else { ...s, picked: pk }' },
  { name: 'leon-bp-lv1', what: 'レオン・ハウル: Lv1 でもアタック中に BP+4000 される', kind: 'test', by: 'leonTest',
    from: '+ (if (attacking and k.fx == FX_LEON and lv == 2) 4000 else 0)', to: '+ (if (attacking and k.fx == FX_LEON) 4000 else 0)' },
  { name: 'ripper-user-picks', what: 'ラピッドリッパー: 使った側が指定する', kind: 'test', by: 'ripperTest',
    from: 'else { ...s, steps: STEP_ASK, ask: A_TIRE, askSeat: 1 - seat, askN: 0, picked: [] }',
    to: 'else { ...s, steps: STEP_ASK, ask: A_TIRE, askSeat: seat, askN: 0, picked: [] }' },
  { name: 'ripper-tired-target', what: 'ラピッドリッパー: 疲労状態のスピリットも指定できる', kind: 'test', by: 'ripperTest',
    from: 'else if (s.ask == A_TIRE) unitPicks(me.field.select(u => info(u.card).spirit and not(u.tired)))',
    to: 'else if (s.ask == A_TIRE) unitPicks(me.field.select(u => info(u.card).spirit))' },
  { name: 'bpup-claw-2000', what: 'ブレイククロー・ハートアロー: BP+ が 2000', kind: 'test', by: 'flashTest,blockFlashTest',
    from: 'if (fx == FX_CLAW or fx == FX_ARROW) 3000', to: 'if (fx == FX_CLAW or fx == FX_ARROW) 2000' },
  { name: 'bpup-blaze-3000', what: 'ブレイズドロー・ゲートオープン、界放: BP+ が 3000', kind: 'test', by: 'blazeTest,effectsTest',
    from: 'else if (fx == FX_BLAZE or fx == FX_GATE) 2000', to: 'else if (fx == FX_BLAZE or fx == FX_GATE) 3000' },
  { name: 'claw-no-condition', what: 'ブレイククロー: 疲労状態の赤のスピリットがいなくてもコアが戻る', kind: 'test', by: 'payFromFieldTest,clawMainTest',
    from: 'if (tiredRed and me.coreTrash > 0)', to: 'if (me.coreTrash > 0)' },
  { name: 'claw-no-vanished', what: 'ブレイククロー: 支払いで消滅したスピリットを参照しない', kind: 'test', by: 'clawMainTest',
    from: 'val tiredRed = s.vanRed or me.field', to: 'val tiredRed = me.field' },
  { name: 'blaze-three', what: 'ブレイズドロー: 3 枚ドローする', kind: 'test', by: 'blazeTest',
    from: 'say(withBoard(done, seat, drawCards(me, 2)),', to: 'say(withBoard(done, seat, drawCards(me, 3)),' },
  { name: 'gate-open-five', what: 'ゲートオープン、界放: 5 枚オープンする', kind: 'test', by: 'gateTest',
    from: 'val n = lesser(4, me.deck.length())', to: 'val n = lesser(5, me.deck.length())' },
  { name: 'gate-any-keisho', what: 'ゲートオープン、界放: 継召を持つマジックも手札に加えられる', kind: 'test', by: 'gateTest',
    from: 'cardPicks(firstOfKinds(s.opened.select(x => info(x).keisho and info(x).spirit)))',
    to: 'cardPicks(firstOfKinds(s.opened.select(x => info(x).keisho)))' },
  { name: 'gate-to-top', what: 'ゲートオープン、界放: 残りをデッキの上に戻す', kind: 'test', by: 'gateTest',
    from: '...withBoard(s, seat, { ...me, deck: me.deck.concat(s.opened.select(c => c.id == id)) }),',
    to: '...withBoard(s, seat, { ...me, deck: s.opened.select(c => c.id == id).concat(me.deck) }),' },
  { name: 'storm-limit-fixed', what: 'フレイムストーム: ライフが減っていても BP 合計 7000 まで', kind: 'test', by: 'stormTest',
    from: 'askN: if (me.lifeLost) 10000 else 7000, picked: [] }', to: 'askN: 7000, picked: [] }' },
  { name: 'storm-four', what: 'フレイムストーム: 4 体まで指定できる', kind: 'test', by: 'stormTest',
    from: 'val cands = if (s.picked.length() >= 3) []', to: 'val cands = if (s.picked.length() >= 4) []' },
  { name: 'storm-no-total', what: 'フレイムストーム: BP を合計で数えない (1 体ごとに上限まで)', kind: 'test', by: 'stormTest',
    from: 'unitBp(s, u) <= s.askN - used,', to: 'unitBp(s, u) <= s.askN,' },
  { name: 'hurricane-limit-fixed', what: 'フレイムハリケーン: ライフが減っていても BP 7000 以下', kind: 'test', by: 'soulMagicTest',
    from: 'val limit = if (me.lifeLost) 10000 else 7000', to: 'val limit = 7000' },
  // ---- [bs] MAIN: リザーブ・フィールド上のコアを移動・交換する ----
  { name: 'move-not-offered', what: 'メインステップで、コアの移動・交換を選べない', kind: 'test', by: 'firstTurnTest,coreMoveDownTest',
    from: '.concat(moveChoices(s)).append(EndStep)', to: '.append(EndStep)' },
  { name: 'move-down-not-after-move', what: 'コアの移動: 1 度動かした後は、降ろす移動を選べない (前の制限が残っている)', kind: 'test', by: 'coreMoveUpTest',
    from: 'val down = p.field.foldl(', to: 'val down = if (s.trail.length() > 0) [] else p.field.foldl(' },
  { name: 'move-down-empty-offered', what: 'コアの移動: コアが乗っていない (ソウルコアだけの) カードからコアを降ろせる', kind: 'test', by: 'coreMoveSoulTest,coreSwapTest',
    from: 'val a = if (u.cores > 0) acc.append(MoveDown(u.card.id)) else acc', to: 'val a = acc.append(MoveDown(u.card.id))' },
  { name: 'move-down-soul-not-offered', what: 'コアの移動: ソウルコアを降ろす移動を選べない', kind: 'test', by: 'coreMoveSoulTest,coreSwapTest',
    from: 'if (u.soul) a.append(MoveDownSoul(u.card.id)) else a', to: 'a' },
  { name: 'move-up-limited', what: 'コアの移動: 一番上の Lv コストより多く乗せられない (前の決まりが残っている)', kind: 'test', by: 'coreMoveUpTest',
    from: 'val a = if (p.coreReserve > 0) acc.append(MoveUp(u.card.id)) else acc',
    to: 'val a = if (p.coreReserve > 0 and unitCores(u) < cardOf(u.card.kind).face.levels.foldl(0, (m, l) => if (l.cost > m) l.cost else m)) acc.append(MoveUp(u.card.id)) else acc' },
  { name: 'place-limited', what: '配置: 一番上の Lv コストより多く乗せられない (前の決まりが残っている)', kind: 'test', by: 'riteniaSummonTest',
    from: 'val cs = coreChoices(p, 1 + p.field.foldl(p.coreReserve, (a, u) => a + u.cores))',
    to: 'val cs = coreChoices(p, s.pending.foldl(0, (_, c) => cardOf(c.kind).face.levels.foldl(0, (m, l) => if (l.cost > m) l.cost else m)) - s.placed - bit(s.placedSoul))' },
  { name: 'move-up-empty-reserve', what: 'コアの移動: リザーブにコアが無くても乗せる移動を選べる', kind: 'test', by: 'firstTurnTest,coreMoveSoulTest',
    from: 'val a = if (p.coreReserve > 0) acc.append(MoveUp(u.card.id)) else acc', to: 'val a = acc.append(MoveUp(u.card.id))' },
  { name: 'move-up-soul-absent', what: 'コアの移動: リザーブにソウルコアが無くても、ソウルコアを乗せる移動を選べる', kind: 'test', by: 'firstTurnTest,coreMoveDownTest',
    from: 'if (p.coreReserveSoul) a.append(MoveUpSoul(u.card.id)) else a', to: 'a.append(MoveUpSoul(u.card.id))' },
  { name: 'move-down-core-lost', what: 'コアの移動: 降ろしたコアがリザーブに置かれない', kind: 'test', by: 'coreMoveDownTest,coreMoveSoulTest',
    from: '{ ...p2, coreReserve: p2.coreReserve + n, coreReserveSoul: p2.coreReserveSoul or soul }', to: '{ ...p2, coreReserve: p2.coreReserve, coreReserveSoul: p2.coreReserveSoul or soul }' },
  { name: 'move-down-soul-lost', what: 'コアの移動: 降ろしたソウルコアがリザーブに置かれない', kind: 'test', by: 'coreMoveSoulTest',
    from: '{ ...p2, coreReserve: p2.coreReserve + n, coreReserveSoul: p2.coreReserveSoul or soul }', to: '{ ...p2, coreReserve: p2.coreReserve + n, coreReserveSoul: p2.coreReserveSoul }' },
  { name: 'move-up-core-doubles', what: 'コアの移動: 乗せてもリザーブのコアが減らない (コアが増える)', kind: 'inv',
    from: 'putOnCard({ ...p, coreReserve: p.coreReserve - n, coreReserveSoul: p.coreReserveSoul and not(soul) }, id, n, soul)', to: 'putOnCard({ ...p, coreReserve: p.coreReserve, coreReserveSoul: p.coreReserveSoul and not(soul) }, id, n, soul)' },
  { name: 'move-up-soul-stays', what: 'コアの移動: ソウルコアを乗せても、リザーブにソウルコアが残る', kind: 'test', by: 'coreMoveSoulTest',
    from: 'putOnCard({ ...p, coreReserve: p.coreReserve - n, coreReserveSoul: p.coreReserveSoul and not(soul) }, id, n, soul)', to: 'putOnCard({ ...p, coreReserve: p.coreReserve - n, coreReserveSoul: p.coreReserveSoul }, id, n, soul)' },
  { name: 'over-not-offered', what: 'コアの移動: カードからカードへ、コアを直接移す移動を選べない', kind: 'test', by: 'coreMoveOverTest',
    from: 'val c = if (u.cores > 0) b.append(MoveOver({ src: u.card.id, dst: v.card.id })) else b', to: 'val c = b' },
  { name: 'over-empty-offered', what: 'コアの移動: コアが乗っていない (ソウルコアだけの) カードから、コアを直接移せる', kind: 'test', by: 'coreSwapTest',
    from: 'val c = if (u.cores > 0) b.append(MoveOver({ src: u.card.id, dst: v.card.id })) else b', to: 'val c = b.append(MoveOver({ src: u.card.id, dst: v.card.id }))' },
  { name: 'over-soul-not-offered', what: 'コアの移動: カードからカードへ、ソウルコアを直接移す移動を選べない', kind: 'test', by: 'coreMoveOverTest',
    from: 'if (u.soul) c.append(MoveOverSoul({ src: u.card.id, dst: v.card.id })) else c', to: 'c' },
  { name: 'over-soul-absent', what: 'コアの移動: ソウルコアが乗っていないカードから、ソウルコアを直接移せる', kind: 'test', by: 'coreMoveOverTest',
    from: 'if (u.soul) c.append(MoveOverSoul({ src: u.card.id, dst: v.card.id })) else c', to: 'c.append(MoveOverSoul({ src: u.card.id, dst: v.card.id }))' },
  { name: 'over-self', what: 'コアの移動: カードから同じカードへ移す移動を選べる', kind: 'test', by: 'coreMoveDownTest',
    from: 'if (v.card.id == u.card.id) b\n', to: 'if (false) b\n' },
  { name: 'over-core-copied', what: 'コアの移動: カードからカードへ移しても、元のカードのコアが減らない (コアが増える)', kind: 'inv',
    from: 'putOnCard(takeFromCard(p, src, n, soul), dst, n, soul)', to: 'putOnCard(p, dst, n, soul)' },
  { name: 'over-core-lost', what: 'コアの移動: カードからカードへ移したコアが、移した先に置かれない', kind: 'test', by: 'coreMoveOverTest',
    from: 'putOnCard(takeFromCard(p, src, n, soul), dst, n, soul)', to: 'takeFromCard(p, src, n, soul)' },
  { name: 'over-soul-as-core', what: 'コアの移動: カードからカードへソウルコアを移すと、コアが移る', kind: 'test', by: 'coreMoveOverTest',
    from: '    | MoveOverSoul(r) => moveOverCore(s, r.src, r.dst, true)\n', to: '    | MoveOverSoul(r) => moveOverCore(s, r.src, r.dst, false)\n' },
  { name: 'swap-once', what: 'コアの交換: 1 度動かした後は選べない (前の制限が残っている)', kind: 'test', by: 'coreSwapTest',
    from: 'if (not(p.coreReserveSoul or soulOnField)) over', to: 'if (s.trail.length() > 0 or not(p.coreReserveSoul or soulOnField)) over' },
  { name: 'swap-without-soul', what: 'コアの交換: ソウルコアがフィールドにもリザーブにも無くても選べる', kind: 'test', by: 'firstTurnTest,coreMoveDownTest',
    from: 'if (not(p.coreReserveSoul or soulOnField)) over', to: 'if (false) over' },
  { name: 'swap-own-card', what: 'コアの交換: ソウルコアが乗っているカード自身のコアと交換を選べる', kind: 'test', by: 'coreMoveSoulTest,coreSwapTest',
    from: 'if (not(u.soul) and u.cores > 0) acc.append(Swap(u.card.id)) else acc)', to: 'if (u.cores > 0) acc.append(Swap(u.card.id)) else acc)' },
  { name: 'swap-reserve-empty', what: 'コアの交換: リザーブにコアが無くても、リザーブのコアとの交換を選べる', kind: 'test', by: 'coreMoveSoulTest,coreSwapTest',
    from: 'if (soulOnField and p.coreReserve > 0) sw.append(Swap(-1)) else sw', to: 'if (soulOnField) sw.append(Swap(-1)) else sw' },
  { name: 'swap-soul-copied', what: 'コアの交換: リザーブのソウルコアが、交換の後もリザーブに残る', kind: 'test', by: 'coreSwapTest',
    from: 'val p1 = if (p.coreReserveSoul) { ...p, coreReserveSoul: false, coreReserve: p.coreReserve + 1 }', to: 'val p1 = if (p.coreReserveSoul) { ...p, coreReserveSoul: true, coreReserve: p.coreReserve + 1 }' },
  { name: 'swap-core-lost', what: 'コアの交換: ソウルコアのあったカードに、コアが置かれない', kind: 'test', by: 'coreSwapTest',
    from: 'acc.append(if (u.soul) { ...u, soul: false, cores: u.cores + 1 } else u)) }', to: 'acc.append(if (u.soul) { ...u, soul: false, cores: u.cores } else u)) }' },
  { name: 'swap-target-keeps-core', what: 'コアの交換: ソウルコアを置いたカードのコアが減らない', kind: 'test', by: 'coreSwapTest',
    from: 'acc.append(if (u.card.id == dst) { ...u, cores: u.cores - 1, soul: true } else u)) }', to: 'acc.append(if (u.card.id == dst) { ...u, cores: u.cores, soul: true } else u)) }' },
  { name: 'swap-reserve-keeps-core', what: 'コアの交換: リザーブのコアと交換しても、リザーブのコアが減らない', kind: 'test', by: 'coreSwapTest',
    from: 'val p2 = if (dst < 0) { ...p1, coreReserve: p1.coreReserve - 1, coreReserveSoul: true }', to: 'val p2 = if (dst < 0) { ...p1, coreReserve: p1.coreReserve, coreReserveSoul: true }' },
  // ---- 同一局面 (すでに現れた局面と同じ局面に戻る選択肢の印) ----
  { name: 'repeat-no-start', what: '同一局面: 控えに、動かす前の最初の局面を入れない', kind: 'test', by: 'repeatTest',
    from: 'val past = if (s.trail.length() == 0) [placeKey(s)] else s.trail',
    to: 'val past = s.trail' },
  { name: 'repeat-never', what: '同一局面: 印を付けない', kind: 'test', by: 'repeatTest',
    from: '{ ...n, trail: if (again) past else past.append(key), repeat: again }',
    to: '{ ...n, trail: if (again) past else past.append(key), repeat: false }' },
  { name: 'repeat-always', what: '同一局面: コアの移動・交換には、いつも印を付ける', kind: 'test', by: 'repeatTest',
    from: '{ ...n, trail: if (again) past else past.append(key), repeat: again }',
    to: '{ ...n, trail: if (again) past else past.append(key), repeat: true }' },
  { name: 'repeat-not-recorded', what: '同一局面: 動かした後の局面を控えに足さない', kind: 'test', by: 'repeatTest',
    from: '{ ...n, trail: if (again) past else past.append(key), repeat: again }',
    to: '{ ...n, trail: past, repeat: again }' },
  { name: 'repeat-last-only', what: '同一局面: 1 つ前の局面だけを控える (2 手以上前の局面に戻っても印が付かない)', kind: 'test', by: 'repeatTest',
    from: '{ ...n, trail: if (again) past else past.append(key), repeat: again }',
    to: '{ ...n, trail: if (again) past else [placeKey(s), key], repeat: again }' },
  { name: 'repeat-recorded-twice', what: '同一局面: 戻った局面を、控えに重ねて足す', kind: 'inv',
    from: '{ ...n, trail: if (again) past else past.append(key), repeat: again }',
    to: '{ ...n, trail: past.append(key), repeat: again }' },
  { name: 'repeat-kept-on-use', what: '同一局面: カードを使った後に、控えを空に戻さない', kind: 'test', by: 'repeatResetTest',
    from: 'else advance(applyChoice({ ...seen(s), trail: [], repeat: false }, c))',
    to: 'else advance(applyChoice({ ...seen(s), trail: if (c == EndStep) [] else s.trail, repeat: false }, c))' },
  { name: 'repeat-kept-on-play', what: '同一局面: スピリットかネクサスの使い始め (Play) の後だけ、控えを空に戻さない', kind: 'test', by: 'repeatResetTest',
    from: 'else advance(applyChoice({ ...seen(s), trail: [], repeat: false }, c))',
    to: 'else advance(applyChoice({ ...seen(s), trail: match c { | Play(_) => s.trail | _ => [] }, repeat: false }, c))' },
  { name: 'repeat-kept-on-end', what: '同一局面: メインステップを終えた後に、控えを空に戻さない', kind: 'test', by: 'repeatResetTest',
    from: 'else advance(applyChoice({ ...seen(s), trail: [], repeat: false }, c))',
    to: 'else advance(applyChoice({ ...seen(s), trail: if (c == EndStep) s.trail else [], repeat: false }, c))' },
  { name: 'repeat-kept-inv', what: '同一局面: 控えを空に戻さない (不変条件で検出)', kind: 'inv',
    from: 'else advance(applyChoice({ ...seen(s), trail: [], repeat: false }, c))',
    to: 'else advance(applyChoice({ ...seen(s), repeat: false }, c))' },
  { name: 'repeat-mark-stays', what: '同一局面: 戻った後に、メインステップを終える選択肢にも印が残る', kind: 'test', by: 'repeatTest',
    from: 'else advance(applyChoice({ ...seen(s), trail: [], repeat: false }, c))',
    to: 'else advance(applyChoice({ ...seen(s), trail: [] }, c))' },
  { name: 'repeat-mark-stays-inv', what: '同一局面: 戻った後に、メインステップを終える選択肢にも印が残る (PC が選べる選択肢が無くなる。不変条件で検出)', kind: 'inv',
    from: 'else advance(applyChoice({ ...seen(s), trail: [], repeat: false }, c))',
    to: 'else advance(applyChoice({ ...seen(s), trail: [] }, c))' },
  { name: 'repeat-other-seat', what: '同一局面: 相手のフィールドの内容で判定する', kind: 'test', by: 'repeatTest',
    from: 's.board[s.player].field.foldl([], (acc, u) => acc.append((u.card.id * 1000 + u.cores) * 2 + bit(u.soul)))',
    to: 's.board[1 - s.player].field.foldl([], (acc, u) => acc.append((u.card.id * 1000 + u.cores) * 2 + bit(u.soul)))' },
  { name: 'repeat-seat0', what: '同一局面: いつも席 0 のフィールドの内容で判定する (席 1 のターンでも)', kind: 'test', by: 'repeatSeatTest',
    from: 's.board[s.player].field.foldl([], (acc, u) => acc.append((u.card.id * 1000 + u.cores) * 2 + bit(u.soul)))',
    to: 's.board[0].field.foldl([], (acc, u) => acc.append((u.card.id * 1000 + u.cores) * 2 + bit(u.soul)))' },
  { name: 'repeat-ignores-id', what: '同一局面: UNIT の id を見ずに、内容の組だけで判定する (同じ種類の 2 体の、どちらにコアが乗っているかを区別しない)', kind: 'test', by: 'repeatEachUnitTest',
    from: 's.board[s.player].field.foldl([], (acc, u) => acc.append((u.card.id * 1000 + u.cores) * 2 + bit(u.soul)))',
    to: 's.board[s.player].field.foldl([], (acc, u) => {\n      val code = (u.card.kind * 1000 + u.cores) * 2 + bit(u.soul)\n      acc.select(x => x <= code).append(code).concat(acc.select(x => x > code))\n    })' },
  { name: 'repeat-ignores-cores', what: '同一局面: コアの数の違いを見ない', kind: 'test', by: 'repeatTest',
    from: 's.board[s.player].field.foldl([], (acc, u) => acc.append((u.card.id * 1000 + u.cores) * 2 + bit(u.soul)))',
    to: 's.board[s.player].field.foldl([], (acc, u) => acc.append(u.card.id * 2 + bit(u.soul)))' },
  { name: 'repeat-ignores-soul', what: '同一局面: ソウルコアの違いを見ない', kind: 'test', by: 'repeatSoulTest',
    from: 's.board[s.player].field.foldl([], (acc, u) => acc.append((u.card.id * 1000 + u.cores) * 2 + bit(u.soul)))',
    to: 's.board[s.player].field.foldl([], (acc, u) => acc.append((u.card.id * 1000 + u.cores)))' },
  { name: 'repeat-skips-move-down', what: '同一局面: コアを降ろす移動では判定しない', kind: 'test', by: 'repeatTest',
    from: '    | MoveDown(_) => true\n',
    to: '    | MoveDown(_) => false\n' },
  { name: 'repeat-skips-move-down-soul', what: '同一局面: ソウルコアを降ろす移動では判定しない', kind: 'test', by: 'repeatSoulTest',
    from: '    | MoveDownSoul(_) => true\n',
    to: '    | MoveDownSoul(_) => false\n' },
  { name: 'repeat-skips-move-up', what: '同一局面: コアを乗せる移動では判定しない', kind: 'test', by: 'repeatTest',
    from: '    | MoveUp(_) => true\n',
    to: '    | MoveUp(_) => false\n' },
  { name: 'repeat-skips-move-up-soul', what: '同一局面: ソウルコアを乗せる移動では判定しない', kind: 'test', by: 'repeatSoulTest',
    from: '    | MoveUpSoul(_) => true\n',
    to: '    | MoveUpSoul(_) => false\n' },
  { name: 'repeat-skips-over', what: '同一局面: カードからカードへコアを移す移動では判定しない', kind: 'test', by: 'repeatOverTest',
    from: '    | MoveOver(_) => true\n',
    to: '    | MoveOver(_) => false\n' },
  { name: 'repeat-skips-over-soul', what: '同一局面: カードからカードへソウルコアを移す移動では判定しない', kind: 'test', by: 'repeatOverTest',
    from: '    | MoveOverSoul(_) => true\n',
    to: '    | MoveOverSoul(_) => false\n' },
  { name: 'repeat-skips-swap-reserve', what: '同一局面: ソウルコアとリザーブのコアの交換 (Swap(-1)) では判定しない', kind: 'test', by: 'repeatResetTest',
    from: '    | Swap(_) => true\n',
    to: '    | Swap(id) => id >= 0\n' },
  { name: 'repeat-skips-swap', what: '同一局面: 交換では判定しない', kind: 'test', by: 'repeatSoulTest',
    from: '    | Swap(_) => true\n',
    to: '    | Swap(_) => false\n' },
  { name: 'encode-sees-repeat', what: '同一局面: 評価値の入力に印が入る (同じ局面なのに評価値が変わる)', kind: 'test', by: 'repeatTest',
    from: 'bit(s.vanStella), kumoRenEx(s.exList)',
    to: 'bit(s.vanStella), kumoRenEx(s.exList) + bit(s.repeat)' },
  // ---- [bs] UNIT は id で区別する (選択肢は UNIT ごと。表示名と出来事の #番号 は UNIT の id) ----
  { name: 'merge-move-down', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: コアを降ろす移動', kind: 'test', by: 'coreMoveEachUnitTest',
    from: 'val down = p.field.foldl([], (acc, u) => {',
    to: 'val down = p.field.foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v)).foldl([], (acc, u) => {' },
  { name: 'merge-move-up', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: コアを乗せる移動', kind: 'test', by: 'coreMoveEachUnitTest',
    from: 'val up = p.field.foldl(down, (acc, u) => {',
    to: 'val up = p.field.foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v)).foldl(down, (acc, u) => {' },
  { name: 'merge-over', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: カードからカードへの移動 (移す元)', kind: 'test', by: 'eachUnitChoicesTest',
    from: 'val over = p.field.foldl(up, (acc, u) =>',
    to: 'val over = p.field.foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v)).foldl(up, (acc, u) =>' },
  { name: 'merge-swap', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: 交換', kind: 'test', by: 'eachUnitChoicesTest',
    from: 'val sw = p.field.foldl(over, (acc, u) =>',
    to: 'val sw = p.field.foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v)).foldl(over, (acc, u) =>' },
  { name: 'merge-attack', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: アタック', kind: 'test', by: 'attackAgainTest',
    from: '(info(u.card).fx != FX_RARAIA or u.soul))\n      .foldl([], (acc, u) => acc.append(Attack(u.card.id)))',
    to: '(info(u.card).fx != FX_RARAIA or u.soul)).foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v))\n      .foldl([], (acc, u) => acc.append(Attack(u.card.id)))' },
  { name: 'merge-block', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: ブロック', kind: 'test', by: 'eachUnitChoicesTest',
    from: 'val bl = s.board[1 - s.player].field.select(u => not(u.tired) and info(u.card).spirit)',
    to: 'val bl = s.board[1 - s.player].field.select(u => not(u.tired) and info(u.card).spirit).foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v))' },
  { name: 'merge-pay', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: 支払いと、乗せるコアの取り方', kind: 'test', by: 'eachUnitChoicesTest',
    from: '    p.field.foldl(r2, (acc, u) => {',
    to: '    p.field.foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v)).foldl(r2, (acc, u) => {' },
  { name: 'merge-bpup', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: 「自分のスピリット 1 体を指定」(BP+)', kind: 'test', by: 'effectsTest',
    from: 'if (s.ask == A_BPUP) unitPicks(me.field.select(u => info(u.card).spirit))',
    to: 'if (s.ask == A_BPUP) unitPicks(me.field.select(u => info(u.card).spirit).foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v)))' },
  { name: 'merge-destroy', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: 「相手のスピリット 1 体を指定」(破壊)', kind: 'test', by: 'destroyEachUnitTest',
    from: 'if (s.ask == A_DESTROY) unitPicks(spiritsUpTo(s, op, s.askN))',
    to: 'if (s.ask == A_DESTROY) unitPicks(spiritsUpTo(s, op, s.askN).foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v)))' },
  { name: 'merge-storm', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: フレイムストームの指定', kind: 'test', by: 'stormTest',
    from: 'unitPicks(cands).append(PickDone)',
    to: 'unitPicks(cands.foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v))).append(PickDone)' },
  { name: 'merge-leon-own', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: レオン・ハウルの指定 (自分のスピリット)', kind: 'test', by: 'leonTest',
    from: 'unitPicks(spiritsUpTo(s, me, s.askN).select(u => s.picked.select(x => x == u.card.id).length() == 0))',
    to: 'unitPicks(spiritsUpTo(s, me, s.askN).select(u => s.picked.select(x => x == u.card.id).length() == 0).foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v)))' },
  { name: 'merge-leon-op', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: レオン・ハウルの指定 (相手のスピリット)', kind: 'test', by: 'eachUnitChoicesTest',
    from: 'unitPicks(spiritsUpTo(s, op, s.askN).select(u => s.picked.select(x => x == u.card.id).length() == 0))',
    to: 'unitPicks(spiritsUpTo(s, op, s.askN).select(u => s.picked.select(x => x == u.card.id).length() == 0).foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v)))' },
  { name: 'merge-tire', what: '同じ種類・同じ内容の UNIT を 1 つにまとめる: ラピッドリッパーの指定 (疲労)', kind: 'test', by: 'eachUnitChoicesTest',
    from: 'unitPicks(me.field.select(u => info(u.card).spirit and not(u.tired)))',
    to: 'unitPicks(me.field.select(u => info(u.card).spirit and not(u.tired)).foldl([], (m, v) => if (m.select(x => x.card.kind == v.card.kind and { ...x, card: v.card } == v).length() > 0) m else m.append(v)))' },
  { name: 'number-label-attack', what: '#番号 が違う UNIT の番号になる: アタックの選択肢', kind: 'test', by: 'unitNumberTest',
    from: 'unitBp({ ...s, attacker: id }, u)), id]',
    to: 'unitBp({ ...s, attacker: id }, u)), s.board[s.player].field[0].card.id]' },
  { name: 'number-label-block', what: '#番号 が違う UNIT の番号になる: ブロックの選択肢', kind: 'test', by: 'unitNumberTest',
    from: 'nums: [findUnit(s.board[1 - s.player], id).foldl(0, (a, u) => unitBp(s, u)), id]',
    to: 'nums: [findUnit(s.board[1 - s.player], id).foldl(0, (a, u) => unitBp(s, u)), s.board[1 - s.player].field[0].card.id]' },
  { name: 'number-label-core', what: '#番号 が違う UNIT の番号になる: 支払い・乗せるコアの選択肢 (カードの上のコア)', kind: 'test', by: 'unitNumberTest',
    from: 'nums: [r.n, r.id]',
    to: 'nums: [r.n, s.board[s.user].field[0].card.id]' },
  { name: 'number-label-soul', what: '#番号 が違う UNIT の番号になる: 支払い・乗せるコアの選択肢 (カードの上のソウルコア)', kind: 'test', by: 'unitNumberTest',
    from: '"乗せる: {card} #{0} の上のソウルコア", nums: [id]',
    to: '"乗せる: {card} #{0} の上のソウルコア", nums: [s.board[s.user].field[0].card.id]' },
  { name: 'number-label-move-down', what: '#番号 が違う UNIT の番号になる: コアを降ろす選択肢', kind: 'test', by: 'coreMoveEachUnitTest',
    from: '"移動: {card} #{0} の上のコア 1 個をリザーブへ", nums: [id]',
    to: '"移動: {card} #{0} の上のコア 1 個をリザーブへ", nums: [s.board[s.player].field[0].card.id]' },
  { name: 'number-label-move-down-soul', what: '#番号 が違う UNIT の番号になる: ソウルコアを降ろす選択肢', kind: 'test', by: 'unitNumberTest',
    from: '"移動: {card} #{0} の上のソウルコアをリザーブへ", nums: [id]',
    to: '"移動: {card} #{0} の上のソウルコアをリザーブへ", nums: [s.board[s.player].field[0].card.id]' },
  { name: 'number-label-move-up', what: '#番号 が違う UNIT の番号になる: コアを乗せる選択肢', kind: 'test', by: 'coreMoveEachUnitTest',
    from: '"移動: リザーブのコア 1 個を {card} #{0} へ", nums: [id]',
    to: '"移動: リザーブのコア 1 個を {card} #{0} へ", nums: [s.board[s.player].field[0].card.id]' },
  { name: 'number-label-move-up-soul', what: '#番号 が違う UNIT の番号になる: ソウルコアを乗せる選択肢', kind: 'test', by: 'unitNumberTest',
    from: '"移動: リザーブのソウルコアを {card} #{0} へ", nums: [id]',
    to: '"移動: リザーブのソウルコアを {card} #{0} へ", nums: [s.board[s.player].field[0].card.id]' },
  { name: 'number-label-over', what: '#番号 が違う UNIT の番号になる: カードからカードへコアを移す選択肢 (元と先が逆)', kind: 'test', by: 'coreMoveOverTest',
    from: '"移動: {card} #{0} の上のコア 1 個を #{1} へ", nums: [r.src, r.dst]',
    to: '"移動: {card} #{0} の上のコア 1 個を #{1} へ", nums: [r.dst, r.src]' },
  { name: 'number-label-over-soul', what: '#番号 が違う UNIT の番号になる: カードからカードへソウルコアを移す選択肢 (元と先が逆)', kind: 'test', by: 'coreMoveOverTest',
    from: '"移動: {card} #{0} の上のソウルコアを #{1} へ", nums: [r.src, r.dst]',
    to: '"移動: {card} #{0} の上のソウルコアを #{1} へ", nums: [r.dst, r.src]' },
  { name: 'number-label-over-item', what: 'カードからカードへコアを移す選択肢の {card} が、移す先のカードの名前になる', kind: 'test', by: 'coreMoveOverTest',
    from: 'の上のコア 1 個を #{1} へ", nums: [r.src, r.dst] }, item: r.src }',
    to: 'の上のコア 1 個を #{1} へ", nums: [r.src, r.dst] }, item: r.dst }' },
  { name: 'number-label-swap-reserve', what: '#番号 が違う UNIT の番号になる: リザーブのコアとの交換の選択肢', kind: 'test', by: 'unitNumberTest',
    from: 'の上のソウルコアと、リザーブのコア 1 個", nums: [holder]',
    to: 'の上のソウルコアと、リザーブのコア 1 個", nums: [s.board[s.player].field[0].card.id]' },
  { name: 'number-label-swap-field', what: '#番号 が違う UNIT の番号になる: フィールドのコアとの交換の選択肢', kind: 'test', by: 'coreSwapTest',
    from: '"交換: ソウルコアと、{card} #{0} の上のコア 1 個", nums: [id]',
    to: '"交換: ソウルコアと、{card} #{0} の上のコア 1 個", nums: [s.board[s.player].field[0].card.id]' },
  { name: 'number-label-bpup', what: '#番号 が違う UNIT の番号になる: BP+ の指定の選択肢', kind: 'test', by: 'unitNumberTest',
    from: '"指定: {card} #{1} を BP+{0}", nums: [s.askN, id]',
    to: '"指定: {card} #{1} を BP+{0}", nums: [s.askN, s.board[s.askSeat].field[0].card.id]' },
  { name: 'number-label-tire', what: '#番号 が違う UNIT の番号になる: 疲労の指定の選択肢', kind: 'test', by: 'unitNumberTest',
    from: '"指定: {card} #{0} を疲労させる", nums: [id]',
    to: '"指定: {card} #{0} を疲労させる", nums: [s.board[s.askSeat].field[0].card.id]' },
  { name: 'number-label-destroy', what: '#番号 が違う UNIT の番号になる: 破壊の指定の選択肢', kind: 'test', by: 'unitNumberTest',
    from: 'select(u => u.card.id == id).foldl(0, (a, u) => unitBp(s, u)), id]',
    to: 'select(u => u.card.id == id).foldl(0, (a, u) => unitBp(s, u)), s.board[1 - s.askSeat].field[0].card.id]' },
  { name: 'number-label-awake', what: '#番号 が違う UNIT の番号になる: 【ソウル覚醒】の選択肢', kind: 'test', by: 'unitNumberTest',
    from: '"【ソウル覚醒】: ソウルコアを {card} #{0} に置いて回復させる", nums: [s.askUnit]',
    to: '"【ソウル覚醒】: ソウルコアを {card} #{0} に置いて回復させる", nums: [s.board[s.askSeat].field[0].card.id]' },
  { name: 'number-label-ritenia', what: '#番号 が違う UNIT の番号になる: リテニアのエンドステップの選択肢', kind: 'test', by: 'unitNumberTest',
    from: '"トラッシュのコア 1 個を {card} #{0} に置く", nums: [s.askUnit]',
    to: '"トラッシュのコア 1 個を {card} #{0} に置く", nums: [s.board[s.askSeat].field[0].card.id]' },
  { name: 'number-item-unit', what: '#番号 が違う UNIT の番号になる: フィールドのカードの表示 (カードの種類の番号になる)', kind: 'test', by: 'levelTest',
    from: 'unitLevel(u), unitBp(s, u), up, u.card.id]',
    to: 'unitLevel(u), unitBp(s, u), up, u.card.kind]' },
  { name: 'number-item-effect', what: '#番号 が違う UNIT の番号になる: 続いている効果の表示 (使ったマジックの番号になる)', kind: 'test', by: 'effectsTest',
    from: 'nums: [e.bp, e.unit]',
    to: 'nums: [e.bp, e.card.id]' },
  { name: 'number-note-move-down', what: '#番号 が違う UNIT の番号になる: コアを降ろした出来事', kind: 'test', by: 'unitNumberTest',
    from: 'の上のコア 1 個をリザーブに置いた", nums: [playerNo(seat), id]',
    to: 'の上のコア 1 個をリザーブに置いた", nums: [playerNo(seat), p.field[0].card.id]' },
  { name: 'number-note-move-vanish', what: '#番号 が違う UNIT の番号になる: コアを降ろして消滅した出来事', kind: 'test', by: 'unitNumberTest',
    from: 'say(s2, { text: "P{0}: コアが最低の Lv コストより少なくなった #{1} が消滅", nums: [playerNo(seat), id]',
    to: 'say(s2, { text: "P{0}: コアが最低の Lv コストより少なくなった #{1} が消滅", nums: [playerNo(seat), p.field[0].card.id]' },
  { name: 'number-note-move-up', what: '#番号 が違う UNIT の番号になる: コアを乗せた出来事', kind: 'test', by: 'unitNumberTest',
    from: 'nums: [playerNo(seat), shown[0], shown[1], shown[2], id]',
    to: 'nums: [playerNo(seat), shown[0], shown[1], shown[2], p.field[0].card.id]' },
  { name: 'number-note-over', what: '#番号 が違う UNIT の番号になる: カードからカードへコアを移した出来事 (元と先が逆)', kind: 'test', by: 'coreMoveOverTest',
    from: 'nums: [playerNo(seat), shown[0], shown[1], shown[2], src, dst]',
    to: 'nums: [playerNo(seat), shown[0], shown[1], shown[2], dst, src]' },
  { name: 'number-note-over-vanish', what: '#番号 が違う UNIT の番号になる: カードからカードへコアを移して、元のカードが消滅した出来事', kind: 'test', by: 'coreMoveOverTest',
    from: 'が消滅", nums: [playerNo(seat), src]',
    to: 'が消滅", nums: [playerNo(seat), dst]' },
  { name: 'number-note-swap-reserve', what: '#番号 が違う UNIT の番号になる: リザーブのコアと交換した出来事', kind: 'test', by: 'unitNumberTest',
    from: 'if (dst < 0) p.field.select(u => u.soul).foldl(-1, (a, u) => u.card.id) else dst',
    to: 'if (dst < 0) p.field[0].card.id else dst' },
  { name: 'number-note-swap-field', what: '#番号 が違う UNIT の番号になる: フィールドのコアと交換した出来事', kind: 'test', by: 'coreSwapTest',
    from: 'if (dst < 0) p.field.select(u => u.soul).foldl(-1, (a, u) => u.card.id) else dst',
    to: 'if (dst < 0) p.field.select(u => u.soul).foldl(-1, (a, u) => u.card.id) else p.field[0].card.id' },
  { name: 'number-note-pay-vanish', what: '#番号 が違う UNIT の番号になる: 支払い・乗せるコアを取って消滅した出来事', kind: 'test', by: 'unitNumberTest',
    from: 'が消滅", nums: [playerNo(s.user), id]',
    to: 'が消滅", nums: [playerNo(s.user), p.field[0].card.id]' },
  { name: 'number-note-put', what: '#番号 が違う UNIT の番号になる: フィールドに置いた出来事', kind: 'test', by: 'unitNumberTest',
    from: 'shown[1], s.pending.foldl(-1, (a, c) => c.id)]',
    to: 'shown[1], p.field.concat(us)[0].card.id]' },
  { name: 'number-note-attack', what: '#番号 が違う UNIT の番号になる: アタックの出来事', kind: 'test', by: 'unitNumberTest',
    from: 'findUnit(p2, id).foldl(0, (a, u) => unitBp(s2, u)), id]',
    to: 'findUnit(p2, id).foldl(0, (a, u) => unitBp(s2, u)), p.field[0].card.id]' },
  { name: 'number-note-block', what: '#番号 が違う UNIT の番号になる: ブロックの出来事', kind: 'test', by: 'unitNumberTest',
    from: 'findUnit(p2, id).foldl(0, (a, u) => unitBp(s, u)), id]',
    to: 'findUnit(p2, id).foldl(0, (a, u) => unitBp(s, u)), p.field[0].card.id]' },
  { name: 'number-note-awake', what: '#番号 が違う UNIT の番号になる: 【ソウル覚醒】の出来事', kind: 'test', by: 'unitNumberTest',
    from: 'ソウルコアを #{1} に置き、回復させた", nums: [playerNo(seat), s.askUnit]',
    to: 'ソウルコアを #{1} に置き、回復させた", nums: [playerNo(seat), p.field[0].card.id]' },
  { name: 'number-note-bpup', what: '#番号 が違う UNIT の番号になる: BP+ の出来事', kind: 'test', by: 'unitNumberTest',
    from: 'を、このターン中 BP+{1}", nums: [playerNo(seat), s.askN, id]',
    to: 'を、このターン中 BP+{1}", nums: [playerNo(seat), s.askN, me.field[0].card.id]' },
  { name: 'number-note-destroy', what: '#番号 が違う UNIT の番号になる: 破壊した出来事', kind: 'test', by: 'unitNumberTest',
    from: '"P{0}: 相手の #{1} を破壊", nums: [playerNo(seat), id]',
    to: '"P{0}: 相手の #{1} を破壊", nums: [playerNo(seat), op.field[0].card.id]' },
  { name: 'number-note-tire', what: '#番号 が違う UNIT の番号になる: 疲労させた出来事', kind: 'test', by: 'unitNumberTest',
    from: '"P{0}: 自分の #{1} を疲労させた", nums: [playerNo(seat), id]',
    to: '"P{0}: 自分の #{1} を疲労させた", nums: [playerNo(seat), me.field[0].card.id]' },
  { name: 'number-note-ritenia', what: '#番号 が違う UNIT の番号になる: リテニアのエンドステップの出来事', kind: 'test', by: 'unitNumberTest',
    from: 'トラッシュのコア 1 個を #{1} に置いた", nums: [playerNo(s.askSeat), s.askUnit]',
    to: 'トラッシュのコア 1 個を #{1} に置いた", nums: [playerNo(s.askSeat), p.field[0].card.id]' },
  // ---- [bs] Board[Player] の EFFECTS (期間中発揮し続ける効果) ----
  { name: 'effects-replaced', what: '続いている効果が、新しい効果を足した時に消える', kind: 'test', by: 'effectsTest',
    from: 's.pending.foldl(me.effects, (acc, c) => acc.append({ card: c, unit: id, bp: s.askN }))',
    to: 's.pending.foldl([], (acc, c) => acc.append({ card: c, unit: id, bp: s.askN }))' },
  { name: 'effects-any-unit', what: '続いている効果の BP+N が、指定していないスピリットにも付く', kind: 'test', by: 'refreshTest,blockFlashTest',
    from: 'if (e.unit == id) b + e.bp else b',
    to: 'b + e.bp' },
  { name: 'effects-first-only', what: '同じスピリットに続いている効果のうち、1 つしか数えない', kind: 'test', by: 'effectsTest',
    from: 'if (e.unit == id) b + e.bp else b',
    to: 'if (e.unit == id) e.bp else b' },
  { name: 'effects-stay-on-vanish', what: '消滅したスピリットが受けていた効果が残る', kind: 'test', by: 'effectsTest',
    from: 'coreReserveSoul: acc.coreReserveSoul or u2.soul,\n                    effects: withoutUnit(acc.effects, id) }',
    to: 'coreReserveSoul: acc.coreReserveSoul or u2.soul }' },
  { name: 'effects-stay-on-destroy', what: '破壊されたスピリットが受けていた効果が残る', kind: 'test', by: 'blockFlashTest,effectsTest',
    from: 'coreReserveSoul: acc.coreReserveSoul or u.soul,\n                     effects: withoutUnit(acc.effects, id) })',
    to: 'coreReserveSoul: acc.coreReserveSoul or u.soul })' },
  { name: 'effects-all-dropped', what: 'スピリットが 1 体離れると、ほかのスピリットの効果も無くなる', kind: 'test', by: 'effectsTest',
    from: 'l.select(e => e.unit != id)',
    to: '[]' },
  { name: 'effects-end-late', what: '「このターン中」の効果が、『エンドステップ』の効果の後に終わる', kind: 'test', by: 'effectsTest',
    from: '{ ...s, board: [{ ...s.board[0], effects: [] }, { ...s.board[1], effects: [] }], scan: 0, steps: STEP_END_FX }',
    to: '(if (range(0, s.board[s.player].field.length()).select(j => info(s.board[s.player].field[j].card).fx == FX_RITENIA).length() > 0) { ...s, scan: 0, steps: STEP_END_FX }\n     else { ...s, board: [{ ...s.board[0], effects: [] }, { ...s.board[1], effects: [] }], scan: 0, steps: STEP_END_FX })' },
  { name: 'effects-not-in-view', what: '続いている効果が画面に出ない', kind: 'test', by: 'effectsTest',
    from: 'p.effects.foldl([], (acc, e) => acc.append(effectItem(p, e)))',
    to: '[]' },
  { name: 'effects-no-target-name', what: '続いている効果の表示に、指定したスピリットの名前が出ない', kind: 'test', by: 'effectsTest',
    from: '.concat(findUnit(p, e.unit).foldl([], (acc, u) => acc.append(faceOf(u.card).name)))',
    to: '' },
  { name: 'bp-text-no-period', what: 'スピリットの表示に、BP のうち「このターン中」のぶんが出ない', kind: 'test', by: 'levelTest',
    from: 'else if (up > 0) "#{5} /',
    to: 'else if (false) "#{5} /' },
  // ---- [bs] Game: この情報だけで状況を判断できる (評価値の入力と表示) ----
  { name: 'encode-no-effects', what: '評価値の入力に、自分に続いている効果が入らない', kind: 'test', by: 'effectsTest',
    from: '.concat(effectTokens(s, 11, me))',
    to: '' },
  { name: 'encode-no-op-effects', what: '評価値の入力に、相手に続いている効果が入らない', kind: 'test', by: 'effectsTest',
    from: '.concat(effectTokens(s, 12, op))',
    to: '' },
  { name: 'encode-effect-bp', what: '評価値の入力の、続いている効果の BP が、スピリットの BP のまま', kind: 'test', by: 'effectsTest',
    from: 'a.append({ ...t, nums: t.nums.replaceAt(NUM_COUNT - 3, e.bp) })',
    to: 'a.append(t)' },
  { name: 'encode-no-trash', what: '評価値の入力に、自分のトラッシュの内容が入らない', kind: 'test', by: 'gameInputTest,pickInputTest',
    from: 'val t5 = me.trush.foldl(t4, (acc, c) => acc.append(deckCardToken(5, c)))',
    to: 'val t5 = t4' },
  { name: 'encode-trash-swapped', what: '評価値の入力で、自分と相手のトラッシュが逆', kind: 'test', by: 'gameInputTest,pickInputTest',
    from: 'val t5 = me.trush.foldl(t4, (acc, c) => acc.append(deckCardToken(5, c)))\n    val t6 = op.trush.foldl(',
    to: 'val t5 = op.trush.foldl(t4, (acc, c) => acc.append(deckCardToken(5, c)))\n    val t6 = me.trush.foldl(' },
  { name: 'encode-no-removed', what: '評価値の入力に、自分の除外エリアの内容が入らない', kind: 'test', by: 'gameInputTest,useInputTest',
    from: 'val t7 = me.removed.foldl(t6, (acc, c) => acc.append(deckCardToken(7, c)))',
    to: 'val t7 = t6' },
  { name: 'encode-no-op-removed', what: '評価値の入力に、相手の除外エリアの内容が入らない', kind: 'test', by: 'gameInputTest',
    from: 'val t8 = op.removed.foldl(t7, (acc, c) => acc.append(deckCardToken(8, c)))',
    to: 'val t8 = t7' },
  { name: 'encode-no-attacker', what: '評価値の入力に、どのスピリットがアタックしているかが入らない', kind: 'test', by: 'battleInputTest',
    from: 'val t9 = atk.foldl(t8, (acc, u) => acc.append(unitToken(s, 9, u)))',
    to: 'val t9 = t8' },
  { name: 'encode-no-blocker', what: '評価値の入力に、どのスピリットがブロックしているかが入らない', kind: 'test', by: 'battleInputTest',
    from: 'val t10 = blk.foldl(t9, (acc, u) => acc.append(unitToken(s, 10, u)))',
    to: 'val t10 = t9' },
  { name: 'encode-picks-hidden', what: '複数を指定する途中で、どれを指定したかが評価値の入力に出ない', kind: 'test', by: 'pickInputTest',
    from: 'val s = settled(s0)',
    to: 'val s = s0' },
  { name: 'encode-leon-picks-hidden', what: 'レオン・ハウルの指定の途中だけ、どれを指定したかが評価値の入力に出ない', kind: 'test', by: 'pickInputTest',
    from: 'if (s.ask == A_STORM or s.ask == A_LEON)\n      { ...s, board:',
    to: 'if (s.ask == A_STORM)\n      { ...s, board:' },
  { name: 'encode-no-ask-unit', what: 'エンドステップの効果で、どのスピリットについて選んでいるかが評価値の入力に出ない', kind: 'test', by: 'askUnitInputTest',
    from: 'val asked = if (s.ask == A_RITENIA) findUnit(s.board[s.askSeat], s.askUnit) else []',
    to: 'val asked = findUnit(s.board[0], -1)' },
  { name: 'encode-main-steps-merged', what: '評価値の入力で、1 回目と 2 回目のメインステップのどちらで使っているカードかが分からない', kind: 'test', by: 'useInputTest',
    from: 'bit(s.user >= 0 and s.back == STEP_MAIN1), bit(s.user >= 0 and s.back == STEP_MAIN2)',
    to: 'bit(s.user >= 0 and (s.back == STEP_MAIN1 or s.back == STEP_MAIN2)), 0' },
  { name: 'encode-no-van-red', what: '評価値の入力に、支払いで疲労状態の赤のスピリットが消滅した記録が入らない', kind: 'test', by: 'useInputTest',
    from: 'bit(s.vanRed), bit(s.vanStella)',
    to: '0, bit(s.vanStella)' },
  { name: 'encode-no-kumo-ren', what: '評価値の入力に、除外した 紅雲/煉翼 の EX シンボルの数が入らない', kind: 'test', by: 'useInputTest',
    from: 'bit(s.vanStella), kumoRenEx(s.exList)',
    to: 'bit(s.vanStella), 0' },
  { name: 'picked-tag-lost', what: '指定し終えたスピリットの印が画面に出ない', kind: 'test', by: 'pickInputTest',
    from: 's.picked.select(x => x == u.card.id).length() > 0) ["指定済み"] else [])',
    to: 's.picked.select(x => x == u.card.id).length() > 0) [] else [])' },
  { name: 'use-step-tag', what: '使っているカードの表示で、使ったメインステップが分からない', kind: 'test', by: 'useInputTest',
    from: 'if (s.back == STEP_MAIN2) "メイン 2 回目"',
    to: 'if (s.back == STEP_MAIN2) "メイン"' },
  { name: 'use-effect-tag', what: '使っているマジックの表示で、[メイン] と [フラッシュ] が逆', kind: 'test', by: 'useInputTest',
    from: 'if (s.useEff == 0) ["[メイン]"] else if (s.useEff == 1) ["[フラッシュ]"]',
    to: 'if (s.useEff == 1) ["[メイン]"] else if (s.useEff == 0) ["[フラッシュ]"]' },
  { name: 'trash-soul-hidden', what: 'トラッシュのソウルコアが画面に出ない', kind: 'test', by: 'boardViewTest',
    from: '{ name: "トラッシュのソウルコア", value: bit(p.coreTrashSoul) }',
    to: '{ name: "トラッシュのソウルコア", value: 0 }' },
  { name: 'record-life-hidden', what: 'このターンにライフが減ったことが画面に出ない', kind: 'test', by: 'boardViewTest',
    from: 'if (p.lifeLost) [{ name: "このターンにライフ減少", value: 1 }] else []',
    to: '[]' },
  // ---- [U2] PC の選び方 ----
  { name: 'gain-not-swap', what: 'PC の選び方: リザーブのコアとの交換は、評価値が上がらなくても選ぶ', kind: 'test', by: 'gainTest',
    from: 'pure def needsGain(c: Choice): bool = isCoreMove(c)', to: 'pure def needsGain(c: Choice): bool = isCoreMove(c) and c != Swap(-1)' },
  { name: 'gain-everything', what: 'PC の選び方: コアの移動・交換以外も、評価値が上がる時だけになる', kind: 'test', by: 'gainTest',
    from: 'pure def needsGain(c: Choice): bool = isCoreMove(c)', to: 'pure def needsGain(c: Choice): bool = isCoreMove(c) or c == EndStep' },
  { name: 'gain-outside-main', what: 'PC の選び方: メインステップの外にも、評価値が上がる時だけのものがある', kind: 'inv',
    from: 'pure def needsGain(c: Choice): bool = isCoreMove(c)', to: 'pure def needsGain(c: Choice): bool = isCoreMove(c) or c == PassFlash' },
  { name: 'seen-keeps-fresh', what: 'PC の選び方: 今の局面の評価値を、引いたカードを伏せたまま計算する', kind: 'test', by: 'gainTest',
    from: 'withBoard(s1, a, { ...s1.board[a], fresh: 0 })', to: 'withBoard(s1, a, { ...s1.board[a], fresh: s1.board[a].fresh })' },
  // ---- ネクサスと【レッドステラ】 (確認用のデッキで確かめる) ----
  { name: 'claw-needs-target', what: 'ブレイククロー: 指定できるネクサスが無いと「その後」の後ろも行わない', kind: 'test', by: 'clawMainTest',
    from: 'if (nexusTargets(op, fx).length() == 0) clawRest(s, true) else askNexus', to: 'if (nexusTargets(op, fx).length() == 0) done else askNexus' },
  { name: 'claw-released-ok', what: 'ブレイククロー: 真界放しているネクサスも指定できる', kind: 'nexus', by: 'clawTargetTest',
    from: '(if (fx == FX_CLAW) not(released(u)) else', to: '(if (fx == FX_CLAW) true else' },
  { name: 'released-any-lv2', what: '真界放状態: 《真界放》を持たないネクサスも Lv2 なら真界放状態になる', kind: 'nexus', by: 'nexusFactsTest,clawTargetTest',
    from: 'hasShinkaiho(faceOf(u.card)) and unitLevel(u) == 2', to: 'unitLevel(u) == 2' },
  { name: 'released-always', what: '真界放状態: 《真界放》を持つネクサスは Lv1 でも真界放状態になる', kind: 'nexus', by: 'nexusFactsTest,clawTargetTest',
    from: 'hasShinkaiho(faceOf(u.card)) and unitLevel(u) == 2', to: 'hasShinkaiho(faceOf(u.card))' },
  { name: 'arrow-cost-5', what: 'ハートアロー: コスト 5 のネクサスも指定できる', kind: 'nexus', by: 'arrowTargetTest',
    from: 'info(u.card).cost <= 4))', to: 'info(u.card).cost <= 5))' },
  { name: 'arrow-cost-3', what: 'ハートアロー: コスト 4 のネクサスを指定できない', kind: 'nexus', by: 'arrowTargetTest',
    from: 'info(u.card).cost <= 4))', to: 'info(u.card).cost <= 3))' },
  { name: 'arrow-released-no', what: 'ハートアロー: 真界放しているネクサスを指定できない', kind: 'nexus', by: 'arrowTargetTest',
    from: 'info(u.card).cost <= 4))', to: '(info(u.card).cost <= 4 and not(released(u)))))' },
  { name: 'nexus-target-spirit', what: 'ネクサスの指定: スピリットも指定できる', kind: 'nexus', by: 'clawTargetTest,arrowTargetTest',
    from: 'op.field.select(u => info(u.card).nexus and (if', to: 'op.field.select(u => (if' },
  { name: 'nexus-target-own', what: 'ネクサスの指定: 選択肢に自分のネクサスが出る', kind: 'nexus', by: 'clawTargetTest',
    from: 'unitPicks(nexusTargets(op, usingFx(s)))', to: 'unitPicks(nexusTargets(me, usingFx(s)))' },
  { name: 'nexus-opponent-picks', what: 'ネクサスの指定: 相手が選ぶ', kind: 'nexus', by: 'clawTargetTest,arrowTargetTest',
    from: 'ask: A_NEXUS, askSeat: seat, askN: 0, picked: [] }', to: 'ask: A_NEXUS, askSeat: 1 - seat, askN: 0, picked: [] }' },
  { name: 'nexus-stays', what: 'ネクサスの指定: 指定したネクサスが破壊されない', kind: 'nexus', by: 'clawTargetTest,arrowTargetTest',
    from: 'endAsk(withBoard(s, 1 - seat, destroyUnit(op, id)), STEP_USED), { text: "P{0}: 相手のネクサス', to: 'endAsk(withBoard(s, 1 - seat, op), STEP_USED), { text: "P{0}: 相手のネクサス' },
  { name: 'claw-rest-lost', what: 'ブレイククロー: ネクサスを破壊した時は「その後」の後ろを行わない', kind: 'nexus', by: 'clawRestTest',
    from: 'if (usingFx(s) == FX_CLAW) clawRest(s2, false) else s2', to: 's2' },
  { name: 'arrow-gets-rest', what: 'ハートアロー: ブレイククローの「その後」の後ろも行う', kind: 'nexus', by: 'arrowTargetTest',
    from: 'if (usingFx(s) == FX_CLAW) clawRest(s2, false) else s2', to: 'clawRest(s2, false)' },
  { name: 'claw-rest-nexus', what: 'ブレイククロー: 疲労状態の赤のネクサスも「疲労状態の自分の赤のスピリット」に数える', kind: 'nexus', by: 'clawRestTest',
    from: 'u.tired and info(u.card).spirit and info(u.card).red)', to: 'u.tired and info(u.card).red)' },
  { name: 'claw-rest-blue', what: 'ブレイククロー: 赤ではないスピリットも数える', kind: 'nexus', by: 'clawRestTest',
    from: 'u.tired and info(u.card).spirit and info(u.card).red)', to: 'u.tired and info(u.card).spirit)' },
  { name: 'arrow-no-condition', what: 'ハートアロー: 条件を満たさなくても指定できる', kind: 'nexus', by: 'arrowConditionTest',
    from: 'if (not(s.vanStella) and me.field.select(u => u.tired and info(u.card).spirit and info(u.card).stella).length() == 0)', to: 'if (false)' },
  { name: 'arrow-fresh-ok', what: 'ハートアロー: 回復状態のスピリットでも条件を満たす', kind: 'nexus', by: 'arrowConditionTest',
    from: 'u.tired and info(u.card).spirit and info(u.card).stella)', to: 'info(u.card).spirit and info(u.card).stella)' },
  { name: 'arrow-any-team', what: 'ハートアロー: 別のチームのスピリットでも条件を満たす', kind: 'nexus', by: 'nexusFactsTest,arrowConditionTest',
    from: 'k.name == "チーム" and k.param == "レッドステラ"', to: 'k.name == "チーム"' },
  { name: 'arrow-no-vanished', what: 'ハートアロー: 支払いで消滅したスピリットを参照しない', kind: 'nexus', by: 'arrowConditionTest',
    from: 'if (not(s.vanStella) and me.field', to: 'if (me.field' },
  { name: 'vanish-fresh', what: '支払いで消滅した回復状態のスピリットも、疲労状態だったものとして記録する', kind: 'nexus', by: 'arrowConditionTest',
    from: 'findUnit(p, id).select(u => u.tired and info(u.card).spirit) else []', to: 'findUnit(p, id).select(u => info(u.card).spirit) else []' },
  { name: 'vanish-any-stella', what: '支払いで消滅したスピリットを、どれも【レッドステラ】を持つものとして記録する', kind: 'nexus', by: 'clawRestTest,arrowConditionTest',
    from: 'lost.select(u => info(u.card).stella).length() > 0', to: 'lost.length() > 0' },
  { name: 'vanish-stella-stays', what: '【レッドステラ】の消滅の記録が、マジックを使い終えても残る', kind: 'nexus', by: 'arrowConditionTest',
    from: 'vanRed: false, vanStella: false, askUnit: -1, steps: s.back', to: 'vanRed: false, askUnit: -1, steps: s.back' },
  { name: 'encode-no-van-stella', what: '評価値の入力に、【レッドステラ】を持つスピリットが消滅した記録が入らない', kind: 'nexus', by: 'nexusInputTest',
    from: 'bit(s.vanStella), kumoRenEx(s.exList)', to: '0, kumoRenEx(s.exList)' },
  { name: 'ask-count-short', what: '評価値の入力に、ネクサスを指定する所かどうかが入らない', kind: 'test', by: 'initialTest',
    from: 'pure val ASK_COUNT = 12', to: 'pure val ASK_COUNT = 11' },
  { name: 'nexus-bp-shown', what: 'ネクサスの表示に BP が出る', kind: 'nexus', by: 'nexusPlaceTest',
    from: 'if (info(u.card).nexus) "#{5} /', to: 'if (false) "#{5} /' },
  { name: 'nexus-placed-bp', what: 'ネクサスを置いた時の出来事に BP が出る', kind: 'nexus', by: 'nexusPlaceTest',
    from: 'if (us.select(u => info(u.card).nexus).length() > 0) "P{0}', to: 'if (false) "P{0}' },
  { name: 'nexus-attacks', what: 'ネクサスでアタックできる', kind: 'nexus', by: 'nexusFieldTest',
    from: 'not(u.tired) and info(u.card).spirit and (info(u.card).fx != FX_RARAIA or u.soul)', to: 'not(u.tired) and (info(u.card).fx != FX_RARAIA or u.soul)' },
  { name: 'nexus-blocks', what: 'ネクサスでブロックできる', kind: 'nexus', by: 'nexusFieldTest',
    from: 's.board[1 - s.player].field.select(u => not(u.tired) and info(u.card).spirit)', to: 's.board[1 - s.player].field.select(u => not(u.tired))' },
  { name: 'nexus-vanishes', what: 'コアが無くなったネクサスが消滅する', kind: 'nexus', by: 'nexusFieldTest',
    from: 'if (unitCores(u2) < info(u.card).lv1)', to: 'if (unitCores(u2) < 1)' },
  { name: 'nexus-needs-core', what: 'ネクサスを置くのにコアが 1 個要る', kind: 'nexus', by: 'nexusPlaceTest',
    from: 'if (s.placed + bit(s.placedSoul) >= s.pending.foldl(0, (a, c) => info(c).lv1)) cs.append(PutDone) else cs', to: 'if (s.placed + bit(s.placedSoul) >= 1) cs.append(PutDone) else cs' },
  { name: 'storm-nexus', what: 'フレイムストーム: ネクサスも指定できる', kind: 'nexus', by: 'nexusFieldTest',
    from: 'info(u.card).spirit, s.picked.select(x => x == u.card.id).length() == 0, unitBp(s, u) <= s.askN - used,', to: 's.picked.select(x => x == u.card.id).length() == 0, unitBp(s, u) <= s.askN - used,' },
  // ---- [bs] Game の Player: P1, P2 ----
  { name: 'player-from-zero', what: 'プレイヤーの番号が 0 から始まる', kind: 'test', by: 'coreMoveDownTest,coreMoveUpTest',
    from: 'pure def playerNo(seat: int): int = seat + 1',
    to: 'pure def playerNo(seat: int): int = seat' },
  { name: 'player-names-swapped', what: '盤面の P1 と P2 が逆', kind: 'test', by: 'playerNameTest',
    from: 'name: if (seat == 0) (if (s.first == 0) "P1 (先攻)"',
    to: 'name: if (seat == 1) (if (s.first == 0) "P1 (先攻)"' },
  // ---- 見えない情報 ----
  { name: 'fresh-not-hidden', what: '選んだ結果として引いたカードが、その選択の評価値の入力に入る', kind: 'test', by: 'mulliganTest,faltexTest',
    from: 'acc.append(if (i < shown) deckCardToken(0, me.hand[i]) else hiddenHand))', to: 'acc.append(deckCardToken(0, me.hand[i])))' },
  { name: 'open-not-hidden', what: 'オープンしたカードが、オープンを選んだ時の評価値の入力に入る', kind: 'test', by: 'gateTest',
    from: 'acc.append(if (s.openFresh) hiddenOpen else deckCardToken(4, c)))', to: 'acc.append(deckCardToken(4, c)))' },
  { name: 'hand-shown', what: '相手の手札が表向きで見える', kind: 'inv',
    from: 'acc.append(if (seat == viewer) cardItem(c, []) else backItem)', to: 'acc.append(cardItem(c, []))' },
  { name: 'encode-sees-hand', what: '評価値の入力に、相手の手札が入る', kind: 'inv',
    from: '      tokens: t10.concat(', to: '      tokens: op.hand.foldl(t10, (acc, c) => acc.append(deckCardToken(0, c))).concat(' },
  { name: 'core-vanishes', what: 'フィールドに置く時、乗せたコアが 1 個増える', kind: 'inv',
    from: 'acc.append({ card: c, cores: s.placed, soul: s.placedSoul, tired: false })',
    to: 'acc.append({ card: c, cores: s.placed + 1, soul: s.placedSoul, tired: false })' },
  { name: 'effects-wrong-target', what: '続いている効果の対象が、指定したスピリットではなく使ったマジックになる', kind: 'inv',
    from: 'acc.append({ card: c, unit: id, bp: s.askN })',
    to: 'acc.append({ card: c, unit: c.id, bp: s.askN })' },
];

// mise で入れた quint (版はプロジェクトの mise.toml で決まる) の、コマンドの関数
const quintDir = execFileSync('mise where npm:@informalsystems/quint', { cwd: project, shell: true, encoding: 'utf8' }).trim();
const quintSrc = path.join(quintDir, 'node_modules', '@informalsystems', 'quint', 'dist', 'src');
const q = require(path.join(quintSrc, 'cliCommands.js'));
const { typeSchemeToString } = require(path.join(quintSrc, 'index.js'));

const RULE = path.join(work, 'rules', 'rule.qnt');
const TESTS = path.join(work, testFile);
const lf = file => fs.readFileSync(file, 'utf8').replace(/\r\n/g, '\n');
const NOT_ONE = '変える所が 1 か所ではない', BROKEN = '読み込みか型検査で失敗 (誤りの入れ方が不正)';

// 変異 i の、変えた定義 (元の定義の写しに誤りを入れ、名前を変えたもの)
const copyOf = (rule, m, i) => {
  const at = rule.indexOf(m.from);
  if (at < 0 || rule.indexOf(m.from, at + 1) >= 0) return null;
  const tops = [...rule.matchAll(/^(?:  [^\s})]|\})/gm)].map(x => x.index); // モジュール直下の行の始まり
  const start = tops.filter(x => x <= at).pop(), end = tops.find(x => x > start);
  const name = (rule.slice(start, end).match(/^  (?:pure )?(?:def|val|action) (\w+)/) || [])[1];
  if (!name || at + m.from.length > end) return null;
  const text = rule.slice(start, at) + m.to + rule.slice(at + m.from.length, end);
  return { m, orig: name, name: name + '__m' + i, end, text: text.replace(/^(  (?:pure )?\w+ )\w+/, (_, x) => x + name + '__m' + i) };
};

const take = r => (r.isRight() ? { msg: '', stage: r.value } : { msg: r.value.msg, stage: r.value.stage });
// 読み込みと型検査 (型検査は、main = 変えないテストのモジュールを除く)
const parse = async args => { const r = await q.load(args); return r.isRight() ? q.parse(r.value) : r; };
const load = async args => {
  // quint 0.35.1 は、import したファイルの文法エラーを報告しない。進行のファイルを単独で読み込んで、先に確かめる
  let r = await parse({ ...args, input: RULE, main: 'rule' });
  if (r.isRight()) r = await parse(args);
  if (r.isLeft()) return take(r);
  const modules = r.value.modules;
  r = take(await q.typecheck({ ...r.value, modules: modules.filter(x => x.name !== args.main) }));
  return { msg: r.msg, stage: { ...r.stage, modules } };
};

(async () => {
  const t0 = Date.now(), sec = from => ((Date.now() - from) / 1000).toFixed(1) + ' 秒';
  fs.rmSync(work, { recursive: true, force: true });
  fs.cpSync(path.join(project, 'rules'), path.join(work, 'rules'), { recursive: true });
  fs.mkdirSync(path.dirname(TESTS), { recursive: true });
  fs.copyFileSync(path.join(project, testFile), TESTS);
  if (nexus) fs.copyFileSync(path.join(project, 'tests', 'nexus_deck.qnt'), path.join(work, 'rules', 'bs', 'deck.qnt'));
  const rule = lf(RULE), tests = lf(TESTS);

  const listed = only.includes(',') ? only.split(',').filter(x => x) : null;
  const unknown = (listed || []).filter(x => !mutants.some(m => m.name === x));
  if (unknown.length > 0) { console.log('一覧に無い名前: ' + unknown.join(', ')); process.exit(1); }
  const todo = mutants.filter(m => (m.kind === 'nexus') === nexus).filter(m => (listed ? listed.includes(m.name) : m.name.includes(only))).filter((_, i) => i % shards === shard - 1);

  // 変えた定義を、それぞれの元の定義のすぐ後に足した写し
  const copies = todo.map((m, i) => copyOf(rule, m, i));
  const names = mutants.map(m => m.name), runs = new Set([...tests.matchAll(/^  run (\w+) =/gm)].map(x => x[1]));
  const lists = [[NOT_ONE, todo.filter((_, i) => !copies[i]).map(m => m.name)], ['名前が重なっている', names.filter((n, i) => names.indexOf(n) !== i)],
    ['by のテストが無い (全部のテストを流して確かめる)', todo.filter(m => (m.by || '').split(',').some(x => x && !runs.has(x))).map(m => m.name)]];
  for (const [label, l] of lists) if (l.length > 0) console.log(label + ' ' + l.length + ' 件: ' + l.join(', '));
  if (process.argv.includes('--check')) { console.log('一覧の確認: 変異 ' + todo.length + ' 件'); process.exit(lists.some(x => x[1].length > 0) ? 1 : 0); }
  const sorted = copies.filter(c => c).sort((x, y) => x.end - y.end);
  let text = '', pos = 0;
  for (const c of sorted) { text += rule.slice(pos, c.end) + c.text; pos = c.end; }
  text += rule.slice(pos);
  fs.writeFileSync(RULE, text);

  const { msg, stage } = await load({ input: TESTS, main: testMain, verbosity: 0 });
  if (msg) {
    // どの変異の定義で失敗したか。閉じ忘れなどは次の定義の行で見つかるので、変異の定義でなければ、すぐ前の変異も出す
    const lines = text.split('\n').map(l => (l.match(/^  (?:pure )?(?:def|val|action) (\w+)/) || [])[1]);
    const owner = line => {
      const names = lines.slice(0, line + 1).filter(x => x).reverse(), near = names[0], c = names.map(n => copies.find(x => x && x.name === n)).find(x => x);
      return c && c.name === near ? c.m.name : near + (c ? ' (すぐ前の変異: ' + c.m.name + ')' : '');
    };
    console.log(BROKEN + ': ' + msg);
    for (const e of (stage.errors || []).slice(0, 20)) {
      const loc = (e.locs || []).find(l => String(l.source).endsWith('rule.qnt'));
      console.log('  ' + (loc ? owner(loc.start.line) + ': ' : '') + e.explanation.split('\n').slice(0, 3).join(' / '));
    }
    process.exit(1);
  }
  console.log('読み込みと型検査: 変えた定義 ' + sorted.length + ' 個 (' + sec(t0) + ')');

  // 参照の番号 → 定義 の表。元の定義を参照している所を、定義ごとに集めておく
  const table = stage.table, defs = stage.resolver.collector.definitionsByModule.get('rule');
  if (stage.resolver.table !== table) throw new Error('quint の表が 2 つある (この版の quint では、この進め方は使えない)');
  const defOf = name => defs.get(name)[0];
  const typeOf = name => { const x = stage.types.get(defOf(name).id); if (!x) throw new Error('型が無い: ' + name); return typeSchemeToString(x); };
  // 型の注釈がある定義は、型検査が中身と照らしている。注釈の無い定義 (pure val など) は、推論された型が元と同じか
  const plain = new Set(stage.modules.find(x => x.name === 'rule').declarations.filter(d => d.kind === 'def' && !d.typeAnnotation).map(d => d.name));
  const wrong = sorted.filter(c => plain.has(c.orig) && typeOf(c.name) !== typeOf(c.orig));
  if (wrong.length > 0) {
    for (const c of wrong) console.log(BROKEN + ': ' + c.m.name + ' (' + c.orig + ' の型 ' + typeOf(c.orig) + ' → ' + typeOf(c.name) + ')');
    process.exit(1);
  }
  const refs = new Map(sorted.map(c => [defOf(c.orig).id, []]));
  for (const [ref, def] of table) if (def.kind === 'def' && refs.has(def.id)) refs.get(def.id).push(ref);

  // names のテスト (無ければ全部) を実行し、失敗したテストの名前を返す
  const runTests = async names => {
    const r = take(await q.runTests({ ...stage, args: { ...stage.args, maxSamples: 1, backend: 'typescript', match: names ? '^(' + names.join('|') + ')$' : undefined } }));
    if (r.msg && r.msg !== 'Tests failed') throw new Error(r.msg);
    return r.stage;
  };
  // quint run rules/rule.qnt --invariant inv --max-samples 4 --max-steps 150 --seed 3 --backend typescript
  const runInv = async () => take(await q.runSimulator({ ...stage, args: { ...stage.args, main: 'rule', init: 'init', step: 'step', invariant: 'inv',
    invariants: [], witnesses: [], observation: [], hide: [], maxSamples: 4, maxSteps: 150, nTraces: 1, seed: 3n, mbt: false, backend: 'typescript' } }));

  // 変えていない進行: テストが全部通り、(不変条件で見つける変異があれば) 不変条件が破れないこと
  const base = async (label, withInv) => {
    const t1 = Date.now(), r = await runTests(null);
    console.log(label + ': テスト ' + r.passed.length + ' 件通過' + (r.failed.length ? '、失敗 ' + r.failed.join(', ') : '') + ' (' + sec(t1) + ')');
    if (r.failed.length > 0 || r.passed.length !== (tests.match(/^  run \w+ =/gm) || []).length) return false;
    if (!withInv) return true;
    const t2 = Date.now(), v = await runInv();
    console.log(label + ': 不変条件 ' + (v.msg || '違反なし') + ' (' + sec(t2) + ')');
    return !v.msg;
  };
  if (!await base('変えていない進行', todo.some(m => m.kind === 'inv'))) process.exit(1);

  const check = async c => {
    if (!c) return { state: NOT_ONE };
    const ids = refs.get(defOf(c.orig).id), old = ids.map(id => table.get(id)), changed = defOf(c.name);
    ids.forEach(id => table.set(id, changed));
    try {
      if (c.m.kind === 'inv') {
        const r = await runInv();
        return r.msg === 'Invariant violated' ? { state: '検出', detail: 'inv の違反' } : { state: '見逃し', detail: r.msg };
      }
      const by = c.m.by && !all ? c.m.by.split(',') : null;
      for (const names of by ? [by, null] : [null]) {
        const f = (await runTests(names)).failed;
        if (f.length > 0) return { state: '検出', detail: f.join(', ') + (by && !names ? ' (by のテストでは見つからない)' : '') };
      }
      return { state: '見逃し' };
    } finally { ids.forEach((id, k) => table.set(id, old[k])); }
  };
  let bad = 0;
  for (let i = 0; i < todo.length; i++) {
    const m = todo[i], t1 = Date.now(), r = await check(copies[i]);
    if (r.state !== '検出') bad++;
    console.log(r.state + '  ' + m.name + ': ' + m.what + (r.detail ? '  → ' + r.detail : '') + ' (' + sec(t1) + ')');
  }
  // 参照先をすべて元に戻したこと: 変えていない進行が、もう 1 度通る
  if (!await base('終わりの確認 (変えていない進行)', false)) { console.log('参照先が元に戻っていない。結果は使えない'); process.exit(1); }
  for (const f of ['rules/rule.qnt', testFile]) {
    if (lf(path.join(project, f)) !== (f.startsWith('rules') ? rule : tests)) console.log('注意: 実行中に ' + f + ' が変わった (結果は、始めた時の写しのもの)');
  }
  console.log('結果: ' + (todo.length - bad) + ' / ' + todo.length + ' 件を検出' + (bad ? '、検出できなかったもの ' + bad + ' 件' : '') + ' (' + sec(t0) + ')');
  process.exit(bad ? 1 : 0);
})().catch(e => { console.log('FAIL ' + (e.stack || e)); process.exit(1); });
