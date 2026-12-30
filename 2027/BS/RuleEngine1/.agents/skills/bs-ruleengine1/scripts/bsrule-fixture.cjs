// 🤖 AI 生成: 雛形 (rules/bsrule.qnt) の枠と部品の確認用。「ここに書く」の所に最小の進行を入れた写しを作る
// 入れる進行は確認用の独自のもの: 手札 3 枚から 1 枚を出して 1 枚引く、を交互に 4 回ずつ行い、出したカードのコストの合計が大きい席の勝ち。
// Battle Spirits のルール (コストの支払い・バトル・効果など) は入っていない。
// 確認できること: 並べ替えたデッキ・相手に見えない手札・並べ直し (determinize)・カードの表示と選択肢の対応・評価値の入力・学習
// 使い方: node bsrule-fixture.cjs <雛形 (rules/bsrule.qnt)> <出力先の .qnt>
//   出力先は、作業用の場所の rules/bsrule.qnt にする (同じ場所に rules/bs/ の写しを置く)。プロジェクトには入れない。手順は ../SKILL.md
// 雛形の該当する所が 1 か所ずつ見つからなければ、何も書かずに終了コード 1
const fs = require('fs');
if (process.argv.length < 4) {
  console.log('usage: node bsrule-fixture.cjs <雛形> <出力先>');
  process.exit(2);
}
let t = fs.readFileSync(process.argv[2], 'utf8').replace(/\r\n/g, '\n');
const rep = (from, to) => {
  if (t.split(from).length !== 2) {
    console.log('置き換える所が 1 か所ではない: ' + from.slice(0, 60));
    process.exit(1);
  }
  t = t.replace(from, () => to);
};

// 局面: デッキ・手札・出したカード (席ごと) と、選ぶ番の席
rep('  type State = {\n    decks: List[List[DeckCard]],\n    note: Text\n  }',
  '  type State = {\n    decks: List[List[DeckCard]],\n    hands: List[List[DeckCard]],\n    piles: List[List[DeckCard]],\n' +
  '    turn: int,\n    note: Text\n  }');
rep('  type Choice = | NoChoice', '  type Choice = | Play(int)');
rep('  // ---- 進行 ----\n',
  '  pure val HAND = 3\n  pure val ROUNDS = 4\n' +
  '  pure def pileCost(p: List[DeckCard]): int = p.foldl(0, (a, c) => a + cardOf(c.kind).face.cost)\n' +
  '  pure def over(s: State): bool = s.piles[0].length() == ROUNDS and s.piles[1].length() == ROUNDS\n' +
  '  pure def handCard(s: State, id: int): DeckCard = s.hands[s.turn].select(c => c.id == id).head()\n\n' +
  '  // ---- 進行 ----\n');
rep('    { decks: [d0.out, d1.out], note: txt("進行は未記述") }',
  '    { decks: [d0.out.slice(HAND, DECK_SIZE), d1.out.slice(HAND, DECK_SIZE)],\n' +
  '      hands: [d0.out.slice(0, HAND), d1.out.slice(0, HAND)],\n' +
  '      piles: [[], []], turn: rngBelow(nextRng(d1.rng), 2), note: txt("開始") }');
rep('pure def actor(s: State): int = -1', 'pure def actor(s: State): int = if (over(s)) -1 else s.turn');
rep('pure def winner(s: State): int = -1',
  'pure def winner(s: State): int =\n    if (not(over(s))) -1\n    else if (pileCost(s.piles[0]) > pileCost(s.piles[1])) 0\n' +
  '    else if (pileCost(s.piles[1]) > pileCost(s.piles[0])) 1\n    else -1');
rep('pure def choices(s: State): List[Choice] = []',
  'pure def choices(s: State): List[Choice] =\n    if (over(s)) [] else s.hands[s.turn].foldl([], (acc, c) => acc.append(Play(c.id)))');
rep('    | NoChoice => s\n',
  '    | Play(id) => {\n        val seat = s.turn\n        val card = handCard(s, id)\n' +
  '        val hand = s.hands[seat].select(c => c.id != id).append(s.decks[seat].head())\n' +
  '        { decks: s.decks.replaceAt(seat, s.decks[seat].tail()),\n          hands: s.hands.replaceAt(seat, hand),\n' +
  '          piles: s.piles.replaceAt(seat, s.piles[seat].append(card)),\n          turn: 1 - seat,\n' +
  '          note: { text: "席 {0}: コスト {1} を出した", nums: [seat, cardOf(card.kind).face.cost] } }\n      }\n');
// 並べ直し: 自分のデッキの並びと、相手の手札 + デッキ (どちらにあるかが seat に分からない)
rep('    val d0 = shuffle(s.decks[0], normSeed(seed))\n    val d1 = shuffle(s.decks[1], d0.rng)\n    { ...s, decks: [d0.out, d1.out] }',
  '    val opp = 1 - seat\n    val mine = shuffle(s.decks[seat], normSeed(seed))\n' +
  '    val pool = shuffle(s.hands[opp].concat(s.decks[opp]), mine.rng)\n    val n = s.hands[opp].length()\n' +
  '    { ...s,\n      decks: s.decks.replaceAt(seat, mine.out).replaceAt(opp, pool.out.slice(n, pool.out.length())),\n' +
  '      hands: s.hands.replaceAt(opp, pool.out.slice(0, n)) }');
// 評価値の入力: 置き場 0 自分の手札 / 1 自分が出したカード / 2 相手が出したカード
rep('pure val ZONES = 1', 'pure val ZONES = 3');
rep('pure val GLOBALS = 0', 'pure val GLOBALS = 3');
rep('pure def encode(s: State, seat: int): Encoding = { globals: [], tokens: [] }',
  'pure def encode(s: State, seat: int): Encoding = {\n    val opp = 1 - seat\n' +
  '    val t0 = s.hands[seat].foldl([], (acc, c) => acc.append(deckCardToken(0, c)))\n' +
  '    val t1 = s.piles[seat].foldl(t0, (acc, c) => acc.append(deckCardToken(1, c)))\n' +
  '    val t2 = s.piles[opp].foldl(t1, (acc, c) => acc.append(deckCardToken(2, c)))\n' +
  '    { globals: [s.piles[seat].length(), s.piles[opp].length(), if (s.turn == seat) 1 else 0], tokens: t2 }\n  }');
rep('    { name: if (seat == 0) "席 0" else "席 1", counters: [{ name: "デッキ", value: s.decks[seat].length() }], zones: [] }',
  '    { name: if (seat == 0) "席 0" else "席 1",\n' +
  '      counters: [{ name: "デッキ", value: s.decks[seat].length() }, { name: "手札", value: s.hands[seat].length() },\n' +
  '                 { name: "出したコスト", value: pileCost(s.piles[seat]) }],\n      zones: [\n' +
  '        { name: "手札", items: s.hands[seat].foldl([], (acc, c) => acc.append(if (seat == viewer) cardItem(c, []) else backItem)) },\n' +
  '        { name: "出したカード", items: s.piles[seat].foldl([], (acc, c) => acc.append(cardItem(c, []))) }\n      ] }');
rep('title: "bsrule (進行は未記述)"', 'title: "雛形の確認用"');
rep('message: txt("進行は未記述 (rules/bsrule.qnt)")',
  'message: if (over(s)) txt("終了") else { text: "席 {0} が出すカードを選ぶ", nums: [s.turn] }');
rep('    | NoChoice => { label: txt("(未記述)"), item: -1 }',
  '    | Play(id) => { label: { text: "コスト {0} を出す", nums: [cardOf(handCard(s, id).kind).face.cost] }, item: id }');
rep('    s.decks.length() == 2,\n    sameCards(s.decks[0], 0),\n    sameCards(s.decks[1], 1),',
  '    sameCards(s.decks[0].concat(s.hands[0]).concat(s.piles[0]), 0),\n' +
  '    sameCards(s.decks[1].concat(s.hands[1]).concat(s.piles[1]), 1),\n' +
  '    s.hands[0].length() == HAND,\n    s.hands[1].length() == HAND,\n' +
  '    s.piles[0].length() <= ROUNDS,\n    s.piles[1].length() <= ROUNDS,\n' +
  '    allHidden(view(s, 0).sides[1].zones[0].items),\n    allHidden(view(s, 1).sides[0].zones[0].items),');
fs.writeFileSync(process.argv[3], t);
console.log('書き出し: ' + process.argv[3] + ' (' + t.split('\n').length + ' 行)');
