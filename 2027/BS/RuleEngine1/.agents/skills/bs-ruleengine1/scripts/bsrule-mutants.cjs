// 🤖 AI 生成: 進行 (rules/bsrule.qnt) の確認が、進行の誤りを検出できるかの確認。
// 進行の 1 か所をわざと誤った内容に変えた写しを作り、場面ごとのテスト (tests/bsrule_test.qnt) か不変条件 (inv) が失敗することを確かめる
// 使い方 (プロジェクトの場所で): node .agents\skills\bs-ruleengine1\scripts\bsrule-mutants.cjs <プロジェクトの場所> <作業用の場所> [<名前の一部>]
//   作業用の場所は build\mutants など (中身は作り直す)。プロジェクトの rules/ と tests/ は書き換えない。
//   3 つ目の引数を付けると、名前にそれを含むものだけを実行する。コンマで区切って並べると、その名前のものだけを実行する (例 reserve4,life-four)
// 出力: 1 件ごとに「検出」(失敗したテストの名前、または inv の違反) か「見逃し」。最初に、変えていない写しが通ることを確かめる
// 終了コード: 見逃し・変えた所が見つからない・型検査で落ちた (誤りの入れ方が不正) が 1 件でもあれば 1
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

if (process.argv.length < 4) {
  console.log('usage: node bsrule-mutants.cjs <プロジェクトの場所> <作業用の場所> [<名前の一部>]');
  process.exit(2);
}
const project = path.resolve(process.argv[2]);
const work = path.resolve(process.argv[3]);
const only = process.argv[4] || '';
const PARALLEL = 5;

// kind: 'test' = 場面ごとのテストが失敗するはず / 'inv' = 不変条件が破れるはず
// from は rules/bsrule.qnt の中に 1 か所だけある文字列
const mutants = [
  // ---- 初期状態・マリガン・ターンの進行 ([bs]) ----
  { name: 'reserve4', what: '最初のリザーブのコアが 4 個 + ソウルコア', kind: 'test',
    from: 'pure val RESERVE_CORES = 3', to: 'pure val RESERVE_CORES = 4' },
  { name: 'life-four', what: '最初のライフのコアが 4 個', kind: 'test',
    from: 'pure val LIFE = 5', to: 'pure val LIFE = 4' },
  { name: 'hand-three', what: '最初の手札が 3 枚', kind: 'test',
    from: 'deck: cards.slice(OPENING_HAND, cards.length()), hand: cards.slice(0, OPENING_HAND), units: [], trash: [], removed: [],',
    to: 'deck: cards.slice(3, cards.length()), hand: cards.slice(0, 3), units: [], trash: [], removed: [],' },
  { name: 'no-shuffle', what: '最初にデッキをシャッフルしない', kind: 'test',
    from: 'val d0 = shuffle(deckCards(0), normSeed(seed))', to: 'val d0 = { out: deckCards(0), rng: normSeed(seed) }' },
  { name: 'first-fixed', what: '先攻がいつも席 0', kind: 'test',
    from: 'val first = rngBelow(r, 2)', to: 'val first = 0' },
  { name: 'mulligan-second-first', what: 'マリガンを後攻から選ぶ', kind: 'test',
    from: 'ask: A_MULLIGAN, askSeat: first, askN: 0,', to: 'ask: A_MULLIGAN, askSeat: 1 - first, askN: 0,' },
  { name: 'mulligan-first-only', what: 'マリガンを先攻しか選べない', kind: 'test',
    from: 'if (s.askSeat == s.first) { ...s, askSeat: 1 - s.first }', to: 'if (false) { ...s, askSeat: 1 - s.first }' },
  { name: 'mulligan-forced', what: '引き直さないを選んでも引き直す', kind: 'test',
    from: 'mulliganNext(if (yes) say(redraw(s, s.askSeat),', to: 'mulliganNext(if (true) say(redraw(s, s.askSeat),' },
  { name: 'mulligan-no-shuffle', what: '引き直しでデッキを並べ替えない', kind: 'test',
    from: 'val d = shuffle(p.hand.concat(p.deck), s.rng)', to: 'val d = { out: p.hand.concat(p.deck), rng: s.rng }' },
  { name: 'core-on-turn1', what: '先攻の最初のターンにもコアステップがある', kind: 'test',
    from: 'if (s.turnNo == 1) { ...s, phase: P_DRAW }', to: 'if (false) { ...s, phase: P_DRAW }' },
  { name: 'attack-on-turn1', what: '先攻の最初のターンにも ATTACK と 2 回目の MAIN がある', kind: 'test',
    from: 'if (s.phase == P_MAIN1) { ...s, movedUp: false, swapped: false, phase: if (s.turnNo == 1) P_END else P_ATTACK }',
    to: 'if (s.phase == P_MAIN1) { ...s, movedUp: false, swapped: false, phase: P_ATTACK }' },
  { name: 'main2-on-turn1', what: '先攻の最初のターンにも 2 回目の MAIN がある', kind: 'test',
    from: 'if (s.phase == P_MAIN1) { ...s, movedUp: false, swapped: false, phase: if (s.turnNo == 1) P_END else P_ATTACK }',
    to: 'if (s.phase == P_MAIN1) { ...s, movedUp: false, swapped: false, phase: if (s.turnNo == 1) P_MAIN2 else P_ATTACK }' },
  { name: 'no-main2', what: '2 回目のメインステップが無い', kind: 'test',
    from: 'else if (s.phase == P_ATTACK) { ...s, phase: P_MAIN2 }', to: 'else if (s.phase == P_ATTACK) { ...s, phase: P_END }' },
  { name: 'no-draw', what: 'ドローステップで引かない', kind: 'test',
    from: 'pure def drawStep(s: State): State = { ...withPlayer(s, s.turn, drawCards(s.players[s.turn], 1)), phase: P_REFRESH }',
    to: 'pure def drawStep(s: State): State = { ...s, phase: P_REFRESH }' },
  { name: 'deck-out-ignored', what: 'デッキが 0 枚でも負けにならない', kind: 'test',
    from: 'if (s.players[s.turn].deck.length() == 0)', to: 'if (false)' },
  { name: 'refresh-no-cores', what: 'リフレッシュステップでトラッシュのコアが戻らない', kind: 'test',
    from: 'reserve: p.reserve + p.trashCores, trashCores: 0,', to: 'reserve: p.reserve, trashCores: p.trashCores,' },
  { name: 'refresh-no-untire', what: 'リフレッシュステップで回復しない', kind: 'test',
    from: 'units: p.units.foldl([], (acc, u) => acc.append({ ...u, tired: false })),', to: 'units: p.units,' },
  { name: 'bpup-stays', what: '「このターン中」の BP+ がエンドステップで終わらない', kind: 'test',
    from: '{ ...s, players: [{ ...s.players[0], effects: [] }, { ...s.players[1], effects: [] }], scan: 0, phase: P_END_FX }',
    to: '{ ...s, scan: 0, phase: P_END_FX }' },
  { name: 'turn-flags-stay', what: 'ライフが減った記録がターンの終わりに戻らない', kind: 'test',
    from: 'pure def resetTurn(p: Player): Player = { ...p, lifeLost: false, awake: false, zeku: false }',
    to: 'pure def resetTurn(p: Player): Player = { ...p, awake: false, zeku: false }' },
  // ---- コストと配置 ([bs]) ----
  { name: 'reduce-no-cap', what: '軽減に、軽減シンボルの数の上限が無い', kind: 'test',
    from: 'a + lesser(k.cutColors.select(x => x == col).length(), have.select(x => x == col).length()))',
    to: 'a + (if (k.cutColors.select(x => x == col).length() > 0) have.select(x => x == col).length() else 0))' },
  { name: 'reduce-any-color', what: '軽減が、シンボルの色を見ない', kind: 'test',
    from: 'a + lesser(k.cutColors.select(x => x == col).length(), have.select(x => x == col).length()))',
    to: 'a + lesser(k.cutColors.select(x => x == col).length(), have.length()))' },
  { name: 'play-without-lv1', what: 'スピリットを使えるかの判定に、最低の Lv コストぶんのコアを数えない', kind: 'test',
    from: '(k.spirit or k.nexus) and totalCores(p) >= bestCost(p, c) + k.lv1', to: '(k.spirit or k.nexus) and totalCores(p) >= bestCost(p, c)' },
  { name: 'overpay', what: 'コストを過剰に支払える', kind: 'test',
    from: 'coreChoices(s.players[s.user], s.payLeft)', to: 'coreChoices(s.players[s.user], s.payLeft + 1)' },
  { name: 'pay-to-reserve', what: '支払ったコアがトラッシュに行かず、リザーブに戻る', kind: 'test',
    from: '...withPlayer(s, s.user, { ...p, trashCores: p.trashCores + n, trashSoul: p.trashSoul or soul }),',
    to: '...withPlayer(s, s.user, { ...p, reserve: p.reserve + n, reserveSoul: p.reserveSoul or soul }),' },
  { name: 'place-below-lv1', what: '最低の Lv コストに届かなくてもフィールドに置ける', kind: 'test',
    from: 'if (have >= k.lv1) cs.append(PutDone) else cs', to: 'cs.append(PutDone)' },
  { name: 'summon-tired', what: '置いたスピリットが疲労状態', kind: 'test',
    from: 'acc.append({ card: c, cores: s.placed, soul: s.placedSoul, tired: false })',
    to: 'acc.append({ card: c, cores: s.placed, soul: s.placedSoul, tired: true })' },
  { name: 'no-vanish', what: 'コアが最低の Lv コストより少なくなっても消滅しない', kind: 'test',
    from: 'if (unitCores(u2) < info(u.card).lv1)', to: 'if (false)' },
  { name: 'magic-not-trashed', what: '使ったマジックがトラッシュに行かず、手札に戻る', kind: 'test',
    from: '...withPlayer(s, seat, { ...p, trash: p.trash.concat(s.pending) }),',
    to: '...withPlayer(s, seat, { ...p, hand: p.hand.concat(s.pending) }),' },
  // ---- アタックとブロック ([bs] と [S 8-1]) ----
  { name: 'attack-tired', what: '疲労状態のスピリットでもアタックできる', kind: 'test',
    from: 'not(u.tired) and info(u.card).spirit and (info(u.card).fx != FX_RARAIA or u.soul)))',
    to: 'info(u.card).spirit and (info(u.card).fx != FX_RARAIA or u.soul)))' },
  { name: 'block-tired', what: '疲労状態のスピリットでもブロックできる', kind: 'test',
    from: 'distinctUnits(s, s.players[1 - s.turn].units.select(u => not(u.tired) and info(u.card).spirit))',
    to: 'distinctUnits(s, s.players[1 - s.turn].units.select(u => info(u.card).spirit))' },
  { name: 'attack-no-tire', what: 'アタックしても疲労しない', kind: 'test',
    from: '    val p = s.players[s.turn]\n    val p2 = { ...p, units: p.units.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: true } else u)) }',
    to: '    val p = s.players[s.turn]\n    val p2 = { ...p, units: p.units.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: false } else u)) }' },
  { name: 'block-no-tire', what: 'ブロックしても疲労しない', kind: 'test',
    from: '    val p = s.players[seat]\n    val p2 = { ...p, units: p.units.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: true } else u)) }',
    to: '    val p = s.players[seat]\n    val p2 = { ...p, units: p.units.foldl([], (acc, u) => acc.append(if (u.card.id == id) { ...u, tired: false } else u)) }' },
  { name: 'flash-attacker-first', what: 'ATTACK_FLASH の権利が、アタックしている側から始まる', kind: 'test',
    from: 'pure def toFlash1(s: State): State = { ...s, flashSeat: 1 - s.turn, passes: 0, phase: P_FLASH1 }',
    to: 'pure def toFlash1(s: State): State = { ...s, flashSeat: s.turn, passes: 0, phase: P_FLASH1 }' },
  { name: 'block-flash-attacker-first', what: 'BLOCK_FLASH の権利が、アタックしている側から始まる', kind: 'test',
    from: 'val s2 = { ...s, flashSeat: 1 - s.turn, passes: 0, phase: P_FLASH2 }',
    to: 'val s2 = { ...s, flashSeat: s.turn, passes: 0, phase: P_FLASH2 }' },
  { name: 'flash-keep-right', what: 'フラッシュで使った後、権利がもう一方の席に移らない', kind: 'test',
    from: '{ ...s2, flashSeat: 1 - seat, passes: 0 }', to: '{ ...s2, flashSeat: seat, passes: 0 }' },
  { name: 'flash-one-pass', what: 'ATTACK_FLASH がパス 1 回で終わる', kind: 'test',
    from: 'if (s.passes >= 1) { ...s, passes: 0, phase: P_BLOCK }', to: 'if (s.passes >= 0) { ...s, passes: 0, phase: P_BLOCK }' },
  { name: 'attack-flash-round', what: 'ATTACK_FLASH が BLOCK_FLASH と同じ終わり方 (相手が使った巡では終わらない)', kind: 'test',
    from: '          if (s.passes >= 1) { ...s, passes: 0, phase: P_BLOCK }\n          else { ...s, passes: 1, flashSeat: 1 - s.flashSeat }',
    to: '          if (s.flashSeat != s.turn) { ...s, passes: 1, flashSeat: s.turn }\n          else if (s.passes >= 1) { ...s, passes: 0, phase: P_BLOCK }\n          else { ...s, passes: 0, flashSeat: 1 - s.turn }' },
  { name: 'block-flash-two-passes', what: 'BLOCK_FLASH が ATTACK_FLASH と同じ終わり方 (パスが 2 回続いたら終わる)', kind: 'test',
    from: '          if (s.flashSeat != s.turn) { ...s, passes: 1, flashSeat: s.turn }\n          else if (s.passes >= 1) { ...s, passes: 0, phase: P_RESOLVE }\n          else { ...s, passes: 0, flashSeat: 1 - s.turn }',
    to: '          if (s.passes >= 1) { ...s, passes: 0, phase: P_RESOLVE }\n          else { ...s, passes: 1, flashSeat: 1 - s.flashSeat }' },
  { name: 'block-flash-own-pass-ends', what: 'BLOCK_FLASH が、相手が使った巡でも自分のパスで終わる', kind: 'test',
    from: '          else { ...s, passes: 0, flashSeat: 1 - s.turn }\n        }', to: '          else { ...s, passes: 0, phase: P_RESOLVE }\n        }' },
  { name: 'life-two', what: 'ライフの減る数がシンボルの数でない (常に 2)', kind: 'test',
    from: 'val hit = lesser(a.foldl(0, (x, u) => info(u.card).symbols), pd.life)', to: 'val hit = lesser(a.foldl(0, (x, u) => 2), pd.life)' },
  { name: 'life-core-lost', what: '減ったライフのコアがリザーブに行かない', kind: 'test',
    from: '{ ...pd, life: left, reserve: pd.reserve + hit, lifeLost: pd.lifeLost or hit > 0 }',
    to: '{ ...pd, life: left, lifeLost: pd.lifeLost or hit > 0 }' },
  { name: 'life-lost-not-set', what: 'ライフが減った記録が付かない', kind: 'test',
    from: '{ ...pd, life: left, reserve: pd.reserve + hit, lifeLost: pd.lifeLost or hit > 0 }',
    to: '{ ...pd, life: left, reserve: pd.reserve + hit, lifeLost: pd.lifeLost }' },
  { name: 'life-zero-ignored', what: 'ライフが 0 になっても終わらない', kind: 'test',
    from: 'else if (left == 0)', to: 'else if (false)' },
  { name: 'bp-equal-one-side', what: 'BP が同じ時に、アタックした側だけ破壊', kind: 'test',
    from: 'if (bb <= ba) destroyUnit(pd, s.blocker) else pd', to: 'if (bb < ba) destroyUnit(pd, s.blocker) else pd' },
  { name: 'bp-reversed', what: 'BP の高い方を破壊', kind: 'test',
    from: 'if (ba <= bb) destroyUnit(pa, s.attacker) else pa', to: 'if (ba >= bb) destroyUnit(pa, s.attacker) else pa' },
  { name: 'gone-attacker-hits', what: 'アタックしたスピリットがいなくなっていても、ライフが 1 減る', kind: 'test',
    from: 'val hit = lesser(a.foldl(0, (x, u) => info(u.card).symbols), pd.life)', to: 'val hit = lesser(1, pd.life)' },
  { name: 'destroy-cores-to-trash', what: '破壊されたスピリットの上のコアがリザーブに行かない', kind: 'test',
    from: '{ ...acc, trash: acc.trash.append(u.card), reserve: acc.reserve + u.cores, reserveSoul: acc.reserveSoul or u.soul,\n',
    to: '{ ...acc, trash: acc.trash.append(u.card), trashCores: acc.trashCores + u.cores, reserveSoul: acc.reserveSoul or u.soul,\n' },
  { name: 'battle-units-merged', what: 'バトルしているスピリットも、同じ内容のスピリットと選択肢をまとめる', kind: 'test',
    from: 'pure def inBattleUnit(s: State, u: Unit): bool = u.card.id == s.attacker or u.card.id == s.blocker',
    to: 'pure def inBattleUnit(s: State, u: Unit): bool = false' },
  // ---- 《継召》《ソウルマジック》 ----
  { name: 'keisho-any-color', what: '《継召》で、軽減シンボルと色が合わない EX シンボルのカードも除外できる', kind: 'test',
    from: 'else p.trash.select(x => info(x).exColors.select(col => k.cutColors.select(y => y == col).length() > 0).length() > 0)',
    to: 'else p.trash.select(x => info(x).exColors.length() > 0)' },
  { name: 'keisho-no-limit', what: '《継召》で、軽減シンボルの数より多く除外できる', kind: 'test',
    from: 'if (ex.length() >= info(c).cutColors.length()) [] else firstOfKinds(keishoPool(p, c))', to: 'firstOfKinds(keishoPool(p, c))' },
  { name: 'keisho-stays-in-trash', what: '《継召》で除外したカードがトラッシュに残る', kind: 'test',
    from: '{ ...me, trash: me.trash.select(c => c.id != id), removed: me.removed.concat(x) }', to: '{ ...me, removed: me.removed.concat(x) }' },
  { name: 'keisho-no-reduction', what: '《継召》で除外しても軽減されない', kind: 'test',
    from: 'val have = fieldColors(p).concat(ex.foldl([], (acc, x) => acc.concat(info(x).exColors)))', to: 'val have = fieldColors(p)' },
  { name: 'soul-magic-no-symbol', what: '《ソウルマジック》が、指定されたシンボルがフィールドに無くても使える', kind: 'test',
    from: 'k.soulColors.foldl(true, (ok, col) => ok and have.select(x => x == col).length() > 0),', to: 'true,' },
  { name: 'soul-magic-trash-soul', what: '《ソウルマジック》が、ソウルコアがトラッシュにあっても使える', kind: 'test',
    from: 'p.reserveSoul or p.units.select(u => u.soul).length() > 0,', to: 'true,' },
  { name: 'soul-magic-keeps-soul', what: '《ソウルマジック》で支払ったソウルコアがリザーブに残る', kind: 'test',
    from: 'val p2 = if (p1.reserveSoul) { ...p1, reserveSoul: false }', to: 'val p2 = if (p1.reserveSoul) p1' },
  // ---- カードの効果 ([L]) ----
  { name: 'raraia-attacks', what: 'ラライア: ソウルコアが無くてもアタックできる', kind: 'test',
    from: '(info(u.card).fx != FX_RARAIA or u.soul)', to: '(true)' },
  { name: 'faltex-no-bp', what: 'ファルテックス: アタック中に BP+2000 されない', kind: 'test',
    from: '+ (if (attacking and k.fx == FX_FALTEX) 2000 else 0)', to: '+ 0' },
  { name: 'faltex-draw-any-hand', what: 'ファルテックス: 手札が 6 枚以上でもドローする', kind: 'test',
    from: 'unitLevel(u)) == 2 and p.hand.length() <= 5 and p.deck.length() > 0)', to: 'unitLevel(u)) == 2 and p.deck.length() > 0)' },
  { name: 'faltex-draw-lv1', what: 'ファルテックス: Lv1 でもドローする', kind: 'test',
    from: 'if (fx == FX_FALTEX and a.foldl(0, (x, u) => unitLevel(u)) == 2 and p.hand.length() <= 5', to: 'if (fx == FX_FALTEX and p.hand.length() <= 5' },
  { name: 'ritenia-no-bonus', what: 'リテニア: 継召で除外しても指定する BP が増えない', kind: 'test',
    from: 'val limit = 4000 + 2000 * kumoRenEx(s.exList)', to: 'val limit = 4000' },
  { name: 'ritenia-any-family', what: 'リテニア: 系統が 紅雲/煉翼 でないカードの EX シンボルでも指定する BP が増える', kind: 'test',
    from: 'l.foldl(0, (a, x) => if (info(x).kumoRen) a + info(x).exColors.length() else a)',
    to: 'l.foldl(0, (a, x) => a + info(x).exColors.length())' },
  { name: 'ritenia-end-lv1', what: 'リテニア: Lv1 でもエンドステップの効果を発揮する', kind: 'test',
    from: 'info(p.units[j].card).fx == FX_RITENIA and unitLevel(p.units[j]) == 2) j else found)',
    to: 'info(p.units[j].card).fx == FX_RITENIA) j else found)' },
  { name: 'ritenia-end-no-core', what: 'リテニア: トラッシュにコアが無くても選ぶ所が出る', kind: 'test',
    from: 'if (i < 0 or p.trashCores == 0) { ...s, phase: P_TURN_END }', to: 'if (i < 0) { ...s, phase: P_TURN_END }' },
  { name: 'valdi-no-clash', what: 'ヴァルディガイヤー: 【激突】でも「ブロックしない」を選べる', kind: 'test',
    from: 'if (clash and bl.length() > 0) bl else bl.append(TakeLife)', to: 'bl.append(TakeLife)' },
  { name: 'valdi-refresh-lv1', what: 'ヴァルディガイヤー: Lv1 でもブロックされた時に回復する', kind: 'test',
    from: 'info(u.card).fx == FX_VALDI and unitLevel(u) == 2 and u.tired)', to: 'info(u.card).fx == FX_VALDI and u.tired)' },
  { name: 'valdi-refresh-any-bp', what: 'ヴァルディガイヤー: BP 5000 を超えるスピリットにブロックされても回復する', kind: 'test',
    from: 'foldl(false, (x, u) => unitBp(s, u) <= 5000)', to: 'foldl(false, (x, u) => true)' },
  { name: 'zeku-awake-twice', what: 'ゼクーガ: 【ソウル覚醒】をターンに 2 回使える', kind: 'test',
    from: 'else if (fx == FX_ZEKU and not(p.awake)', to: 'else if (fx == FX_ZEKU' },
  { name: 'zeku-awake-reserve', what: 'ゼクーガ: リザーブのソウルコアでも【ソウル覚醒】を使える', kind: 'test',
    from: 'and (p.trashSoul or p.units.select(u => u.soul and u.card.id != s.attacker).length() > 0))',
    to: 'and (p.trashSoul or p.reserveSoul or p.units.select(u => u.soul and u.card.id != s.attacker).length() > 0))' },
  { name: 'zeku-awake-no-refresh', what: 'ゼクーガ: 【ソウル覚醒】で回復しない', kind: 'test',
    from: '{ ...u, soul: true, tired: false } else u))', to: '{ ...u, soul: true } else u))' },
  { name: 'zeku-awake-soul-dup', what: 'ゼクーガ: 【ソウル覚醒】で、トラッシュのソウルコアが残る', kind: 'test',
    from: 'val p1 = if (p.trashSoul) { ...p, trashSoul: false }', to: 'val p1 = if (p.trashSoul) p' },
  { name: 'zeku-end-lv1', what: 'ゼクーガ: Lv1 でもバトル終了時の効果を発揮する', kind: 'test',
    from: 'info(u.card).fx == FX_ZEKU and unitLevel(u) == 2)', to: 'info(u.card).fx == FX_ZEKU)' },
  { name: 'zeku-end-twice', what: 'ゼクーガ: バトル終了時の効果をターンに 2 回使える', kind: 'test',
    from: 'and not(pa.zeku) and pd.life > 0) {', to: 'and pd.life > 0) {' },
  { name: 'zeku-end-core-lost', what: 'ゼクーガ: バトル終了時の効果で減ったライフのコアが相手のリザーブに行かない', kind: 'test',
    from: 'dfn, { ...pd, life: left, reserve: pd.reserve + 1, lifeLost: true })', to: 'dfn, { ...pd, life: left, lifeLost: true })' },
  { name: 'leon-own-spared', what: 'レオン・ハウル: 自分のスピリットを指定しない', kind: 'test',
    from: 'val targets = spiritsUpTo(s, me, 4000).concat(spiritsUpTo(s, op, 4000))', to: 'val targets = spiritsUpTo(s, op, 4000)' },
  { name: 'leon-no-draw', what: 'レオン・ハウル: 破壊してもドローしない', kind: 'test',
    from: 'withPlayer(withPlayer(s, seat, drawCards(me, n)), 1 - seat,', to: 'withPlayer(withPlayer(s, seat, me), 1 - seat,' },
  { name: 'leon-six', what: 'レオン・ハウル: 6 体まで指定する', kind: 'test',
    from: 'if (pk.length() >= 5) leonResolve(s, pk) else { ...s, picked: pk }', to: 'if (pk.length() >= 6) leonResolve(s, pk) else { ...s, picked: pk }' },
  { name: 'leon-bp-lv1', what: 'レオン・ハウル: Lv1 でもアタック中に BP+4000 される', kind: 'test',
    from: '+ (if (attacking and k.fx == FX_LEON and lv == 2) 4000 else 0)', to: '+ (if (attacking and k.fx == FX_LEON) 4000 else 0)' },
  { name: 'ripper-user-picks', what: 'ラピッドリッパー: 使った側が指定する', kind: 'test',
    from: 'else { ...s, phase: P_ASK, ask: A_TIRE, askSeat: 1 - seat, askN: 0, picked: [] }',
    to: 'else { ...s, phase: P_ASK, ask: A_TIRE, askSeat: seat, askN: 0, picked: [] }' },
  { name: 'ripper-tired-target', what: 'ラピッドリッパー: 疲労状態のスピリットも指定できる', kind: 'test',
    from: 'else if (s.ask == A_TIRE) unitPicks(distinctUnits(s, me.units.select(u => info(u.card).spirit and not(u.tired))))',
    to: 'else if (s.ask == A_TIRE) unitPicks(distinctUnits(s, me.units.select(u => info(u.card).spirit)))' },
  { name: 'bpup-claw-2000', what: 'ブレイククロー・ハートアロー: BP+ が 2000', kind: 'test',
    from: 'if (fx == FX_CLAW or fx == FX_ARROW) 3000', to: 'if (fx == FX_CLAW or fx == FX_ARROW) 2000' },
  { name: 'bpup-blaze-3000', what: 'ブレイズドロー・ゲートオープン、界放: BP+ が 3000', kind: 'test',
    from: 'else if (fx == FX_BLAZE or fx == FX_GATE) 2000', to: 'else if (fx == FX_BLAZE or fx == FX_GATE) 3000' },
  { name: 'claw-no-condition', what: 'ブレイククロー: 疲労状態の赤のスピリットがいなくてもコアが戻る', kind: 'test',
    from: 'if (tiredRed and me.trashCores > 0)', to: 'if (me.trashCores > 0)' },
  { name: 'claw-no-vanished', what: 'ブレイククロー: 支払いで消滅したスピリットを参照しない', kind: 'test',
    from: 'val tiredRed = s.vanRed or me.units', to: 'val tiredRed = me.units' },
  { name: 'blaze-three', what: 'ブレイズドロー: 3 枚ドローする', kind: 'test',
    from: 'say(withPlayer(done, seat, drawCards(me, 2)),', to: 'say(withPlayer(done, seat, drawCards(me, 3)),' },
  { name: 'gate-open-five', what: 'ゲートオープン、界放: 5 枚オープンする', kind: 'test',
    from: 'val n = lesser(4, me.deck.length())', to: 'val n = lesser(5, me.deck.length())' },
  { name: 'gate-any-keisho', what: 'ゲートオープン、界放: 継召を持つマジックも手札に加えられる', kind: 'test',
    from: 'cardPicks(firstOfKinds(s.opened.select(x => info(x).keisho and info(x).spirit)))',
    to: 'cardPicks(firstOfKinds(s.opened.select(x => info(x).keisho)))' },
  { name: 'gate-to-top', what: 'ゲートオープン、界放: 残りをデッキの上に戻す', kind: 'test',
    from: '...withPlayer(s, seat, { ...me, deck: me.deck.concat(s.opened.select(c => c.id == id)) }),',
    to: '...withPlayer(s, seat, { ...me, deck: s.opened.select(c => c.id == id).concat(me.deck) }),' },
  { name: 'storm-limit-fixed', what: 'フレイムストーム: ライフが減っていても BP 合計 7000 まで', kind: 'test',
    from: 'askN: if (me.lifeLost) 10000 else 7000, picked: [] }', to: 'askN: 7000, picked: [] }' },
  { name: 'storm-four', what: 'フレイムストーム: 4 体まで指定できる', kind: 'test',
    from: 'val cands = if (s.picked.length() >= 3) []', to: 'val cands = if (s.picked.length() >= 4) []' },
  { name: 'storm-no-total', what: 'フレイムストーム: BP を合計で数えない (1 体ごとに上限まで)', kind: 'test',
    from: 'unitBp(s, u) <= s.askN - used,', to: 'unitBp(s, u) <= s.askN,' },
  { name: 'hurricane-limit-fixed', what: 'フレイムハリケーン: ライフが減っていても BP 7000 以下', kind: 'test',
    from: 'val limit = if (me.lifeLost) 10000 else 7000', to: 'val limit = 7000' },
  // ---- [bs] MAIN: リザーブ・フィールド上のコアを移動・交換する ----
  { name: 'move-not-offered', what: 'メインステップで、コアの移動・交換を選べない', kind: 'test',
    from: '.concat(moveChoices(s)).append(EndStep)', to: '.append(EndStep)' },
  { name: 'move-not-merged', what: 'コアの移動: 同じ内容のスピリットをまとめない', kind: 'test',
    from: '    val us = distinctUnits(s, p.units)\n    val soulOnField', to: '    val us = p.units\n    val soulOnField' },
  { name: 'move-down-after-up', what: 'コアの移動: 乗せた後も降ろせる', kind: 'test',
    from: 'val down = if (s.movedUp) [] else us.foldl(', to: 'val down = if (false) [] else us.foldl(' },
  { name: 'move-down-empty-offered', what: 'コアの移動: コアが乗っていない (ソウルコアだけの) カードからコアを降ろせる', kind: 'test',
    from: 'val a = if (u.cores > 0) acc.append(MoveDown(u.card.id)) else acc', to: 'val a = acc.append(MoveDown(u.card.id))' },
  { name: 'move-down-soul-not-offered', what: 'コアの移動: ソウルコアを降ろす移動を選べない', kind: 'test',
    from: 'if (u.soul) a.append(MoveDownSoul(u.card.id)) else a', to: 'a' },
  { name: 'move-up-over-top', what: 'コアの移動: 一番上の Lv コストを超えて乗せられる', kind: 'test',
    from: 'val room = unitCores(u) < info(u.card).top', to: 'val room = unitCores(u) <= info(u.card).top' },
  { name: 'move-up-empty-reserve', what: 'コアの移動: リザーブにコアが無くても乗せる移動を選べる', kind: 'test',
    from: 'val a = if (room and p.reserve > 0) acc.append(MoveUp(u.card.id)) else acc', to: 'val a = if (room) acc.append(MoveUp(u.card.id)) else acc' },
  { name: 'move-up-soul-absent', what: 'コアの移動: リザーブにソウルコアが無くても、ソウルコアを乗せる移動を選べる', kind: 'test',
    from: 'if (room and p.reserveSoul) a.append(MoveUpSoul(u.card.id)) else a', to: 'if (room) a.append(MoveUpSoul(u.card.id)) else a' },
  { name: 'move-down-core-lost', what: 'コアの移動: 降ろしたコアがリザーブに置かれない', kind: 'test',
    from: '{ ...p2, reserve: p2.reserve + n, reserveSoul: p2.reserveSoul or soul }', to: '{ ...p2, reserve: p2.reserve, reserveSoul: p2.reserveSoul or soul }' },
  { name: 'move-down-soul-lost', what: 'コアの移動: 降ろしたソウルコアがリザーブに置かれない', kind: 'test',
    from: '{ ...p2, reserve: p2.reserve + n, reserveSoul: p2.reserveSoul or soul }', to: '{ ...p2, reserve: p2.reserve + n, reserveSoul: p2.reserveSoul }' },
  { name: 'move-up-no-flag', what: 'コアの移動: 乗せた記録を付けない', kind: 'test',
    from: 'say({ ...withPlayer(s, seat, p2), movedUp: true },', to: 'say({ ...withPlayer(s, seat, p2), movedUp: false },' },
  { name: 'move-up-core-doubles', what: 'コアの移動: 乗せてもリザーブのコアが減らない (コアが増える)', kind: 'inv',
    from: '...p, reserve: p.reserve - n, reserveSoul: p.reserveSoul and not(soul),', to: '...p, reserve: p.reserve, reserveSoul: p.reserveSoul and not(soul),' },
  { name: 'move-up-soul-stays', what: 'コアの移動: ソウルコアを乗せても、リザーブにソウルコアが残る', kind: 'test',
    from: '...p, reserve: p.reserve - n, reserveSoul: p.reserveSoul and not(soul),', to: '...p, reserve: p.reserve - n, reserveSoul: p.reserveSoul,' },
  { name: 'swap-no-flag', what: 'コアの交換: 交換した記録を付けない', kind: 'test',
    from: 'say({ ...withPlayer(s, seat, p2), swapped: true },', to: 'say({ ...withPlayer(s, seat, p2), swapped: false },' },
  { name: 'swap-twice', what: 'コアの交換: 同じメインステップで何回でも選べる', kind: 'test',
    from: 'if (s.swapped or not(p.reserveSoul or soulOnField)) up', to: 'if (not(p.reserveSoul or soulOnField)) up' },
  { name: 'swap-without-soul', what: 'コアの交換: ソウルコアがフィールドにもリザーブにも無くても選べる', kind: 'test',
    from: 'if (s.swapped or not(p.reserveSoul or soulOnField)) up', to: 'if (s.swapped) up' },
  { name: 'swap-own-card', what: 'コアの交換: ソウルコアが乗っているカード自身のコアと交換を選べる', kind: 'test',
    from: 'if (not(u.soul) and u.cores > 0) acc.append(Swap(u.card.id)) else acc)', to: 'if (u.cores > 0) acc.append(Swap(u.card.id)) else acc)' },
  { name: 'swap-reserve-empty', what: 'コアの交換: リザーブにコアが無くても、リザーブのコアとの交換を選べる', kind: 'test',
    from: 'if (soulOnField and p.reserve > 0) sw.append(Swap(-1)) else sw', to: 'if (soulOnField) sw.append(Swap(-1)) else sw' },
  { name: 'swap-soul-copied', what: 'コアの交換: リザーブのソウルコアが、交換の後もリザーブに残る', kind: 'test',
    from: 'val p1 = if (p.reserveSoul) { ...p, reserveSoul: false, reserve: p.reserve + 1 }', to: 'val p1 = if (p.reserveSoul) { ...p, reserveSoul: true, reserve: p.reserve + 1 }' },
  { name: 'swap-core-lost', what: 'コアの交換: ソウルコアのあったカードに、コアが置かれない', kind: 'test',
    from: 'acc.append(if (u.soul) { ...u, soul: false, cores: u.cores + 1 } else u)) }', to: 'acc.append(if (u.soul) { ...u, soul: false, cores: u.cores } else u)) }' },
  { name: 'swap-target-keeps-core', what: 'コアの交換: ソウルコアを置いたカードのコアが減らない', kind: 'test',
    from: 'acc.append(if (u.card.id == dst) { ...u, cores: u.cores - 1, soul: true } else u)) }', to: 'acc.append(if (u.card.id == dst) { ...u, cores: u.cores, soul: true } else u)) }' },
  { name: 'swap-reserve-keeps-core', what: 'コアの交換: リザーブのコアと交換しても、リザーブのコアが減らない', kind: 'inv',
    from: 'val p2 = if (dst < 0) { ...p1, reserve: p1.reserve - 1, reserveSoul: true }', to: 'val p2 = if (dst < 0) { ...p1, reserve: p1.reserve, reserveSoul: true }' },
  { name: 'move-flags-kept-main1', what: 'コアの移動: 乗せた・交換した記録が、メインステップを終えても残る', kind: 'test',
    from: 'if (s.phase == P_MAIN1) { ...s, movedUp: false, swapped: false, phase: if (s.turnNo == 1) P_END else P_ATTACK }',
    to: 'if (s.phase == P_MAIN1) { ...s, phase: if (s.turnNo == 1) P_END else P_ATTACK }' },
  { name: 'move-flags-kept-main2', what: 'コアの移動: 乗せた・交換した記録が、2 回目のメインステップを終えても残る', kind: 'test',
    from: 'else { ...s, movedUp: false, swapped: false, phase: P_END }', to: 'else { ...s, phase: P_END }' },
  { name: 'move-flags-kept-inv', what: 'コアの移動: 乗せた記録が、メインステップを終えても残る (不変条件で検出)', kind: 'inv',
    from: 'if (s.phase == P_MAIN1) { ...s, movedUp: false, swapped: false, phase: if (s.turnNo == 1) P_END else P_ATTACK }',
    to: 'if (s.phase == P_MAIN1) { ...s, swapped: false, phase: if (s.turnNo == 1) P_END else P_ATTACK }' },
  // ---- [bs] Board[Player] の EFFECTS (期間中発揮し続ける効果) ----
  { name: 'effects-replaced', what: '続いている効果が、新しい効果を足した時に消える', kind: 'test',
    from: 's.pending.foldl(me.effects, (acc, c) => acc.append({ card: c, unit: id, bp: s.askN }))',
    to: 's.pending.foldl([], (acc, c) => acc.append({ card: c, unit: id, bp: s.askN }))' },
  { name: 'effects-any-unit', what: '続いている効果の BP+N が、指定していないスピリットにも付く', kind: 'test',
    from: 'if (e.unit == id) b + e.bp else b',
    to: 'b + e.bp' },
  { name: 'effects-first-only', what: '同じスピリットに続いている効果のうち、1 つしか数えない', kind: 'test',
    from: 'if (e.unit == id) b + e.bp else b',
    to: 'if (e.unit == id) e.bp else b' },
  { name: 'effects-stay-on-vanish', what: '消滅したスピリットが受けていた効果が残る', kind: 'test',
    from: 'reserveSoul: acc.reserveSoul or u2.soul,\n                    effects: withoutUnit(acc.effects, id) }',
    to: 'reserveSoul: acc.reserveSoul or u2.soul }' },
  { name: 'effects-stay-on-destroy', what: '破壊されたスピリットが受けていた効果が残る', kind: 'test',
    from: 'reserveSoul: acc.reserveSoul or u.soul,\n                     effects: withoutUnit(acc.effects, id) })',
    to: 'reserveSoul: acc.reserveSoul or u.soul })' },
  { name: 'effects-all-dropped', what: 'スピリットが 1 体離れると、ほかのスピリットの効果も無くなる', kind: 'test',
    from: 'l.select(e => e.unit != id)',
    to: '[]' },
  { name: 'effects-merged-choice', what: '効果を受けているスピリットと受けていないスピリットを、1 つの選択肢にまとめる', kind: 'test',
    from: 'x.tired == u.tired, effectBp(s, x.card.id) == effectBp(s, u.card.id),',
    to: 'x.tired == u.tired,' },
  { name: 'effects-end-late', what: '「このターン中」の効果が、『エンドステップ』の効果の後に終わる', kind: 'test',
    from: '{ ...s, players: [{ ...s.players[0], effects: [] }, { ...s.players[1], effects: [] }], scan: 0, phase: P_END_FX }',
    to: '(if (range(0, s.players[s.turn].units.length()).select(j => info(s.players[s.turn].units[j].card).fx == FX_RITENIA).length() > 0) { ...s, scan: 0, phase: P_END_FX }\n     else { ...s, players: [{ ...s.players[0], effects: [] }, { ...s.players[1], effects: [] }], scan: 0, phase: P_END_FX })' },
  { name: 'effects-not-in-view', what: '続いている効果が画面に出ない', kind: 'test',
    from: 'p.effects.foldl([], (acc, e) => acc.append(effectItem(p, e)))',
    to: '[]' },
  { name: 'effects-no-target-name', what: '続いている効果の表示に、指定したスピリットの名前が出ない', kind: 'test',
    from: '.concat(findUnit(p, e.unit).foldl([], (acc, u) => acc.append(faceOf(u.card).name)))',
    to: '' },
  { name: 'bp-text-no-period', what: 'スピリットの表示に、BP のうち「このターン中」のぶんが出ない', kind: 'test',
    from: 'if (up > 0) "コスト {0} / コア {1} / Lv{2} / BP {3} (うち {4} はこのターン中)" else ',
    to: '' },
  // ---- [bs] Game: この情報だけで状況を判断できる (評価値の入力と表示) ----
  { name: 'encode-no-effects', what: '評価値の入力に、自分に続いている効果が入らない', kind: 'test',
    from: '.concat(effectTokens(s, 11, me))',
    to: '' },
  { name: 'encode-no-op-effects', what: '評価値の入力に、相手に続いている効果が入らない', kind: 'test',
    from: '.concat(effectTokens(s, 12, op))',
    to: '' },
  { name: 'encode-effect-bp', what: '評価値の入力の、続いている効果の BP が、スピリットの BP のまま', kind: 'test',
    from: 'a.append({ ...t, nums: t.nums.replaceAt(NUM_COUNT - 3, e.bp) })',
    to: 'a.append(t)' },
  { name: 'encode-no-trash', what: '評価値の入力に、自分のトラッシュの内容が入らない', kind: 'test',
    from: 'val t5 = me.trash.foldl(t4, (acc, c) => acc.append(deckCardToken(5, c)))',
    to: 'val t5 = t4' },
  { name: 'encode-trash-swapped', what: '評価値の入力で、自分と相手のトラッシュが逆', kind: 'test',
    from: 'val t5 = me.trash.foldl(t4, (acc, c) => acc.append(deckCardToken(5, c)))\n    val t6 = op.trash.foldl(',
    to: 'val t5 = op.trash.foldl(t4, (acc, c) => acc.append(deckCardToken(5, c)))\n    val t6 = me.trash.foldl(' },
  { name: 'encode-no-removed', what: '評価値の入力に、自分の除外エリアの内容が入らない', kind: 'test',
    from: 'val t7 = me.removed.foldl(t6, (acc, c) => acc.append(deckCardToken(7, c)))',
    to: 'val t7 = t6' },
  { name: 'encode-no-op-removed', what: '評価値の入力に、相手の除外エリアの内容が入らない', kind: 'test',
    from: 'val t8 = op.removed.foldl(t7, (acc, c) => acc.append(deckCardToken(8, c)))',
    to: 'val t8 = t7' },
  { name: 'encode-no-attacker', what: '評価値の入力に、どのスピリットがアタックしているかが入らない', kind: 'test',
    from: 'val t9 = atk.foldl(t8, (acc, u) => acc.append(unitToken(s, 9, u)))',
    to: 'val t9 = t8' },
  { name: 'encode-no-blocker', what: '評価値の入力に、どのスピリットがブロックしているかが入らない', kind: 'test',
    from: 'val t10 = blk.foldl(t9, (acc, u) => acc.append(unitToken(s, 10, u)))',
    to: 'val t10 = t9' },
  { name: 'encode-picks-hidden', what: '複数を指定する途中で、どれを指定したかが評価値の入力に出ない', kind: 'test',
    from: 'val s = settled(s0)',
    to: 'val s = s0' },
  { name: 'encode-leon-picks-hidden', what: 'レオン・ハウルの指定の途中だけ、どれを指定したかが評価値の入力に出ない', kind: 'test',
    from: 'if (s.ask == A_STORM or s.ask == A_LEON)\n      { ...s, players:',
    to: 'if (s.ask == A_STORM)\n      { ...s, players:' },
  { name: 'encode-no-ask-unit', what: 'エンドステップの効果で、どのスピリットについて選んでいるかが評価値の入力に出ない', kind: 'test',
    from: 'val asked = if (s.ask == A_RITENIA) findUnit(s.players[s.askSeat], s.askUnit) else []',
    to: 'val asked = findUnit(s.players[0], -1)' },
  { name: 'encode-no-moved-up', what: '評価値の入力に、コアを乗せる移動をした記録が入らない', kind: 'test',
    from: '        bit(s.movedUp), bit(s.swapped),\n',
    to: '        0, bit(s.swapped),\n' },
  { name: 'encode-no-swapped', what: '評価値の入力に、ソウルコアを交換した記録が入らない', kind: 'test',
    from: '        bit(s.movedUp), bit(s.swapped),\n',
    to: '        bit(s.movedUp), 0,\n' },
  { name: 'encode-main-steps-merged', what: '評価値の入力で、1 回目と 2 回目のメインステップのどちらで使っているカードかが分からない', kind: 'test',
    from: 'bit(s.user >= 0 and s.back == P_MAIN1), bit(s.user >= 0 and s.back == P_MAIN2)',
    to: 'bit(s.user >= 0 and (s.back == P_MAIN1 or s.back == P_MAIN2)), 0' },
  { name: 'encode-no-van-red', what: '評価値の入力に、支払いで疲労状態の赤のスピリットが消滅した記録が入らない', kind: 'test',
    from: 'bit(s.vanRed), kumoRenEx(s.exList)',
    to: '0, kumoRenEx(s.exList)' },
  { name: 'encode-no-kumo-ren', what: '評価値の入力に、除外した 紅雲/煉翼 の EX シンボルの数が入らない', kind: 'test',
    from: 'bit(s.vanRed), kumoRenEx(s.exList)',
    to: 'bit(s.vanRed), 0' },
  { name: 'picked-tag-lost', what: '指定し終えたスピリットの印が画面に出ない', kind: 'test',
    from: 's.picked.select(x => x == u.card.id).length() > 0) ["指定済み"] else [])',
    to: 's.picked.select(x => x == u.card.id).length() > 0) [] else [])' },
  { name: 'use-step-tag', what: '使っているカードの表示で、使ったメインステップが分からない', kind: 'test',
    from: 'if (s.back == P_MAIN2) "メイン 2 回目"',
    to: 'if (s.back == P_MAIN2) "メイン"' },
  { name: 'use-effect-tag', what: '使っているマジックの表示で、[メイン] と [フラッシュ] が逆', kind: 'test',
    from: 'if (s.useEff == 0) ["[メイン]"] else if (s.useEff == 1) ["[フラッシュ]"]',
    to: 'if (s.useEff == 1) ["[メイン]"] else if (s.useEff == 0) ["[フラッシュ]"]' },
  { name: 'trash-soul-hidden', what: 'トラッシュのソウルコアが画面に出ない', kind: 'test',
    from: '{ name: "トラッシュのソウルコア", value: bit(p.trashSoul) }',
    to: '{ name: "トラッシュのソウルコア", value: 0 }' },
  { name: 'record-life-hidden', what: 'このターンにライフが減ったことが画面に出ない', kind: 'test',
    from: 'if (p.lifeLost) [{ name: "このターンにライフ減少", value: 1 }] else []',
    to: '[]' },
  { name: 'record-both-seats', what: 'コアを乗せる移動をした記録が、両方の席に出る', kind: 'test',
    from: 'if (s.turn == seat and s.movedUp) [{',
    to: 'if (s.movedUp) [{' },
  // ---- [bs] Game の Player: P1, P2 ----
  { name: 'player-from-zero', what: 'プレイヤーの番号が 0 から始まる', kind: 'test',
    from: 'pure def playerNo(seat: int): int = seat + 1',
    to: 'pure def playerNo(seat: int): int = seat' },
  { name: 'player-names-swapped', what: '盤面の P1 と P2 が逆', kind: 'test',
    from: 'name: if (seat == 0) (if (s.first == 0) "P1 (先攻)"',
    to: 'name: if (seat == 1) (if (s.first == 0) "P1 (先攻)"' },
  // ---- 見えない情報 ----
  { name: 'fresh-not-hidden', what: '選んだ結果として引いたカードが、その選択の評価値の入力に入る', kind: 'test',
    from: 'acc.append(if (i < shown) deckCardToken(0, me.hand[i]) else hiddenHand))', to: 'acc.append(deckCardToken(0, me.hand[i])))' },
  { name: 'open-not-hidden', what: 'オープンしたカードが、オープンを選んだ時の評価値の入力に入る', kind: 'test',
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

const copyDir = (from, to) => {
  fs.mkdirSync(to, { recursive: true });
  for (const e of fs.readdirSync(from, { withFileTypes: true })) {
    const a = path.join(from, e.name), b = path.join(to, e.name);
    if (e.isDirectory()) copyDir(a, b); else fs.copyFileSync(a, b);
  }
};

const runQuint = args => new Promise(resolve => {
  // quint は mise の shim (プロジェクトの場所でだけ動く) なので、プロジェクトの場所で起動する
  const p = spawn('quint ' + args.map(a => (/[\s"]/.test(a) ? '"' + a + '"' : a)).join(' '), { cwd: project, shell: true });
  let out = '';
  p.stdout.on('data', d => { out += d; });
  p.stderr.on('data', d => { out += d; });
  p.on('close', code => resolve({ code, out }));
});

const prepare = (name, edit) => {
  const dir = path.join(work, name);
  copyDir(path.join(project, 'rules'), path.join(dir, 'rules'));
  fs.mkdirSync(path.join(dir, 'tests'), { recursive: true });
  fs.copyFileSync(path.join(project, 'tests', 'bsrule_test.qnt'), path.join(dir, 'tests', 'bsrule_test.qnt'));
  const file = path.join(dir, 'rules', 'bsrule.qnt');
  let t = fs.readFileSync(file, 'utf8').replace(/\r\n/g, '\n');
  if (edit) {
    if (t.split(edit.from).length !== 2) return null;
    t = t.replace(edit.from, () => edit.to);
  }
  fs.writeFileSync(file, t);
  return dir;
};

const testArgs = dir => ['test', path.join(dir, 'tests', 'bsrule_test.qnt'), '--main', 'bsruleTest', '--max-samples', '1'];
const invArgs = dir => ['run', path.join(dir, 'rules', 'bsrule.qnt'), '--main', 'bsrule', '--invariant', 'inv',
  '--max-samples', '4', '--max-steps', '150', '--seed', '3'];
const failedTests = out => [...out.matchAll(/^\s+\d+\) (\w+) failed/gm)].map(m => m[1]);
const staticError = out => /error: (parsing|typechecking|names resolution|flattening) failed|QNT0|QNT1|QNT4/.test(out) && failedTests(out).length === 0 &&
  !/\[violation\]/.test(out);

(async () => {
  fs.rmSync(work, { recursive: true, force: true });
  fs.mkdirSync(work, { recursive: true });

  // 変えていない写し: テストが通り、不変条件が破れないこと
  const base = prepare('_base', null);
  const [bt, bi] = await Promise.all([runQuint(testArgs(base)), runQuint(invArgs(base))]);
  const passing = (bt.out.match(/(\d+) passing/) || [])[1];
  const baseOk = bt.code === 0 && bi.code === 0 && /\[ok\]/.test(bi.out);
  console.log('変えていない写し: テスト ' + (bt.code === 0 ? passing + ' 件通過' : '失敗') + ' / 不変条件 ' + (/\[ok\]/.test(bi.out) ? '違反なし' : '違反または失敗'));
  if (!baseOk) {
    console.log((bt.code !== 0 ? bt.out : bi.out).split('\n').slice(-25).join('\n'));
    process.exit(1);
  }

  const listed = only.includes(',') ? only.split(',').filter(x => x) : null;
  const unknown = (listed || []).filter(x => !mutants.some(m => m.name === x));
  if (unknown.length > 0) { console.log('一覧に無い名前: ' + unknown.join(', ')); process.exit(1); }
  const todo = mutants.filter(m => (listed ? listed.includes(m.name) : m.name.includes(only)));
  const results = new Array(todo.length);
  let next = 0;
  const worker = async () => {
    while (next < todo.length) {
      const i = next++;
      const m = todo[i];
      const dir = prepare(m.name, m);
      if (!dir) { results[i] = { m, state: 'nomatch' }; continue; }
      const r = await runQuint(m.kind === 'test' ? testArgs(dir) : invArgs(dir));
      if (staticError(r.out)) results[i] = { m, state: 'static', detail: r.out.split('\n').filter(l => /error|QNT/.test(l)).slice(0, 3).join(' | ') };
      else if (m.kind === 'test') {
        const f = failedTests(r.out);
        results[i] = { m, state: r.code !== 0 && f.length > 0 ? 'caught' : 'missed', detail: f.join(', ') };
      } else {
        results[i] = { m, state: r.code !== 0 && /\[violation\]/.test(r.out) ? 'caught' : 'missed', detail: 'inv の違反' };
      }
    }
  };
  await Promise.all(Array.from({ length: PARALLEL }, worker));

  let bad = 0;
  for (const r of results) {
    const label = { caught: '検出', missed: '見逃し', nomatch: '変える所が 1 か所ではない', static: '型検査で失敗 (誤りの入れ方が不正)' }[r.state];
    if (r.state !== 'caught') bad++;
    console.log(label + '  ' + r.m.name + ': ' + r.m.what + (r.detail ? '  → ' + r.detail : ''));
  }
  console.log('結果: ' + (results.length - bad) + ' / ' + results.length + ' 件を検出' + (bad ? '、検出できなかったもの ' + bad + ' 件' : ''));
  process.exit(bad ? 1 : 0);
})().catch(e => { console.log('FAIL ' + e); process.exit(1); });
