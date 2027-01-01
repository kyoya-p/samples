// 🤖 AI 生成: PC が選ばない選択肢の印の確認: 「同一局面」(repeat) と、「評価値が今の局面より上がらないコアの移動・交換」(noGain)。進行 rules/rule.qnt 用 (局面 Game の項目名を使う)
// 使い方: node repeat-check.cjs <URL> [<対戦数の上限 40>] [<乱数の種 1>] [<秒数の上限 50>] [--break]
//   (進行を server.exe serve --mode watch --params … で、先読みの指定なしで起動した状態で。手順は ../SKILL.md)
// ルールの控え (局面の trail と repeat) は使わず、このスクリプトが持つ対戦の履歴だけで「すでに現れた局面と同じか」を決めて、サーバーの答えと比べる。
// 選択肢を無作為に選んで対戦を進めながら (印の付いた選択肢も選ぶ)、局面ごとに次を調べる:
//   (1) すべての選択肢について、repeat が「選んだ後の局面が、その対戦でこれまでに現れた局面 (今の局面を含む) のどれかと同じか」と一致するか。
//       /api/rule/next が返す局面の repeat も同じ値か
//   (2) 印の付いた選択肢も /api/rule/next で選べるか (人は選べる)
//   (3) どちらの印も無い選択肢が 1 つ以上あるか (PC が選べる)
//   (4) trail と repeat を消した局面でも、選択肢と評価値が同じか。その時の印は、今の局面と同じ局面になる選択肢にだけ付くか
//   (5) 比べる時に見ない項目 (下の fresh と openFresh) を消しても、次の局面が同じか
//   (6) noGain が「コアの移動・交換で、評価値が now (今の局面の評価値) 以下か」と一致するか
//   (7) now が、コアを 1 つ動かしてから今の局面に戻す選択肢の評価値と同じか (戻った局面は今の局面と同じなので、評価値も同じはず)
// 同じ局面かどうか: 局面の JSON から trail・repeat・notes (直前の出来事) を除いて比べる。フィールドの UNIT は id で区別する (bs.md の UNIT の id)。
//   手札・トラッシュ・除外エリアのカードは種類の番号に替えて並べ直す (同じ種類は区別しない)。デッキは並び順のまま比べる。
//   fresh (選ぶ席の手札のうち、直前の選択の結果として引いた枚数) と openFresh は、次に選ぶ時に消える目印なので見ない
// 始め方: 奇数番目の対戦は最初の局面から。偶数番目の対戦は、最初のメインステップで両方のフィールドに同じ種類のスピリットを 2 体ずつ 2 種類置き、
//   ターン 3 にした局面から (デッキから移す)。同じ種類のスピリットが並ぶ局面は、無作為の対戦ではほとんど現れないため
// 選び方: 召喚は選ばれやすく、自分のスピリットが減る選択肢 (コアの移動や支払いでの消滅など) は選ばれにくくする (スピリットが何体もいる局面を多く調べるため)
// --break は検査そのものの確認用 (ソウルコアの場所を見ずに比べる。(1) が食い違いを報告して終了コード 1 になる)
// 終了コード: 食い違いがあるか、どちらかの印の付いた選択肢か、評価値が上がるコアの移動か、(7) を 1 つも調べていなければ 1
const args = process.argv.slice(2).filter(a => a !== '--break');
const broken = process.argv.includes('--break');
const base = (args[0] || '').replace(/\/+$/, '');
const games = Number(args[1] || 40), seed = Number(args[2] || 1), seconds = Number(args[3] || 50);
if (!base) {
  console.log('usage: node repeat-check.cjs <URL> [<対戦数の上限>] [<乱数の種>] [<秒数の上限>] [--break]');
  process.exit(2);
}
const http = require('http');

const CORE_MOVES = ['MoveDown', 'MoveDownSoul', 'MoveUp', 'MoveUpSoul', 'MoveOver', 'MoveOverSoul', 'Swap'];

// 種を決めた乱数 (0 以上 1 未満)
let state32 = seed * 1000003;
const rand = () => {
  state32 = (state32 + 0x6D2B79F5) | 0;
  let t = Math.imul(state32 ^ (state32 >>> 15), 1 | state32);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};

// 1 回の実行で数千回送るので、fetch より速い http を使う
const post = (path, body) => new Promise((resolve, reject) => {
  const req = http.request(base + path, { method: 'POST', headers: { 'content-type': 'application/json' }, agent: false }, r => {
    const parts = [];
    r.on('data', d => parts.push(d));
    r.on('end', () => {
      const text = Buffer.concat(parts).toString('utf8'), ok = r.statusCode === 200;
      resolve({ ok, status: r.statusCode, text, json: ok ? JSON.parse(text) : null });
    });
  });
  req.on('error', reject);
  req.end(JSON.stringify(body));
});
const need = async (path, body) => {
  const r = await post(path, body);
  if (!r.ok) throw new Error(path + ' ' + r.status + ' ' + r.text.slice(0, 200));
  return r.json;
};

const num = (a, b) => a - b;
// 局面 s (選ぶ席 actor) を、比べるための文字にする。フィールドの UNIT は id で区別する。
// byKind が true なら、UNIT も種類と内容だけにする (「内容は同じで、id だけが違う局面」を数えるため)。
// 名前を書いていない項目は、そのまま比べる (Game や Board に項目が増えた時も、見落とさない)
const canon = (s, actor, byKind = false) => {
  const { trail, repeat, notes, openFresh, board, attacker, blocker, askUnit, picked, opened, pending, exList, ...rest } = s;
  const code = c => c.kind;
  const unitCode = c => (byKind ? c.kind : c.id);
  const codes = l => l.map(code).sort(num);
  const field = board.flatMap(p => p.field);
  const effects = board.flatMap(p => p.effects);
  const where = id => (id < 0 ? null : field.some(u => u.card.id === id) ? 'フィールド' : 'フィールドの外');
  const unit = (u, i) => {
    const { card, soul, ...own } = u;
    return JSON.stringify([unitCode(card), own, broken ? null : soul, effects.filter(e => e.unit === card.id).reduce((a, e) => a + e.bp, 0),
      card.id === attacker, card.id === blocker, card.id === askUnit, picked.includes(card.id), i < s.scan]);
  };
  const side = (p, own) => {
    const { deck, hand, field, trush, removed, effects: lasting, fresh, coreReserveSoul, ...others } = p;
    const known = hand.length - (own ? 0 : fresh);
    const target = id => field.filter(u => u.card.id === id).map(u => unitCode(u.card));
    return [others, broken ? null : coreReserveSoul, deck.map(code), codes(hand.slice(0, known)), codes(hand.slice(known)), field.map(unit).sort(),
      codes(trush), codes(removed), lasting.map(e => JSON.stringify([code(e.card), e.bp, target(e.unit)])).sort()];
  };
  return JSON.stringify([rest, where(attacker), where(blocker), where(askUnit), picked.length, codes(pending), codes(exList),
    opened.map(c => JSON.stringify([code(c), picked.includes(c.id)])).sort(), board.map((p, i) => side(p, i === actor))]);
};

// 最初のメインステップの局面 s を、両方のフィールドに同じ種類のスピリットが 2 体ずつ 2 種類いる、ターン 3 の局面にする
const STEP_MAIN1 = 1;
let spirits = null;   // スピリットの種類の番号 (手札に置いた時に召喚の選択肢が出る種類)
const prepare = async s => {
  if (!spirits) {
    spirits = [];
    const me = s.board[s.player], all = me.deck.concat(me.hand);
    for (const kind of new Set(all.map(c => c.kind))) {
      const one = { ...me, hand: [all.find(c => c.kind === kind)], coreReserve: 20 };
      const cs = (await need('/api/rule/choices', { state: { ...s, board: s.board.map((p, i) => (i === s.player ? one : p)) } })).choices;
      if (cs.some(c => c.choice.tag === 'Play')) spirits.push(kind);
    }
  }
  const board = s.board.map(p => {
    const able = spirits.filter(k => p.deck.filter(c => c.kind === k).length >= 2);
    const field = [];
    for (let n = 0; n < 2 && able.length > 0; n++) {
      const kind = able.splice(Math.floor(rand() * able.length), 1)[0];
      for (const card of p.deck.filter(c => c.kind === kind).slice(0, 2)) field.push({ card, cores: 1, soul: false, tired: false });
    }
    return { ...p, deck: p.deck.filter(c => !field.some(u => u.card.id === c.id)), field };
  });
  return { ...s, turn: 3, board };
};

const unitsText = p => p.field.map(u => u.card.kind + ':' + u.cores + (u.soul ? '+S' : '') + (u.tired ? '疲' : '')).join(' ') + ' / リザーブ ' + p.coreReserve + (p.coreReserveSoul ? '+S' : '');

(async () => {
  const until = Date.now() + seconds * 1000;
  const stat = {
    games: 0, prepared: 0, finished: 0, positions: 0, choices: 0, marked: 0, markedOther: 0, chosen: 0, accepted: 0, sameContent: 0, sameKind: 0, longest: 0,
    flagBad: 0, stateBad: 0, refused: 0, stuck: 0, bareBad: 0, bareMarkBad: 0, seenBad: 0,
    noGain: 0, gain: 0, gainBad: 0, back: 0, backFresh: 0, backBad: 0,
  };
  const tags = {}, examples = [];
  const example = e => { if (examples.length < 5) examples.push(e); };
  for (let g = 0; g < games && Date.now() < until; g++) {
    const gameSeed = 1000 * seed + g;
    let info = await need('/api/rule/initial', { seed: gameSeed });
    if (g % 2 === 1) {
      while (info.state.steps !== STEP_MAIN1) {
        const cs = (await need('/api/rule/choices', { state: info.state })).choices;
        info = await need('/api/rule/next', { state: info.state, choice: cs[cs.length - 1].choice });
      }
      info = { ...info, state: await prepare(info.state) };
      stat.prepared++;
    }
    const past = new Set(), pastKind = new Set();
    stat.games++;
    for (let ply = 0; Date.now() < until; ply++) {
      const s = info.state;
      const now = canon(s, info.actor);
      past.add(now);
      pastKind.add(canon(s, info.actor, true));
      const answer = await need('/api/rule/choices', { state: s }), cs = answer.choices, value = answer.now;
      if (cs.length === 0) { stat.finished++; break; }
      stat.positions++;
      if (s.trail.length > stat.longest) stat.longest = s.trail.length;
      const kinds = s.board[s.player].field.map(u => u.card.kind);
      if (new Set(kinds).size < kinds.length) stat.sameKind++;
      const next = [], keys = [];
      for (const c of cs) {
        const r = await post('/api/rule/next', { state: s, choice: c.choice });
        const t = (tags[c.choice.tag] = tags[c.choice.tag] || { choices: 0, marked: 0 });
        t.choices++; stat.choices++;
        if (c.repeat) { t.marked++; stat.marked++; if (!CORE_MOVES.includes(c.choice.tag)) stat.markedOther++; }
        const where = { seed: gameSeed, ply, step: s.steps, choice: c.choice };
        const isMove = CORE_MOVES.includes(c.choice.tag);
        if (isMove) { if (c.noGain) stat.noGain++; else stat.gain++; }
        if (typeof value !== 'number' || c.noGain !== (isMove && c.value <= value + 1e-12)) {
          stat.gainBad++; example({ 種類: 'noGain が、評価値の比べ方と違う', ...where, noGain: c.noGain, 評価値: c.value, 今: value });
        }
        if (!r.ok) {
          stat.refused++; example({ 種類: '選べない', ...where, status: r.status, text: r.text.slice(0, 120) });
          next.push(null); keys.push(null);
          continue;
        }
        if (c.repeat) stat.accepted++;
        const n = r.json, key = canon(n.state, n.actor);
        next.push(n); keys.push(key);
        if (typeof c.repeat !== 'boolean' || c.repeat !== past.has(key)) {
          stat.flagBad++;
          example({ 種類: '印が履歴と違う', ...where, 印: c.repeat, 履歴では: past.has(key), 控えの数: s.trail.length,
                    前: unitsText(s.board[s.player]), 後: unitsText(n.state.board[s.player]) });
        }
        if (n.state.repeat !== c.repeat) { stat.stateBad++; example({ 種類: '次の局面の repeat が選択肢の印と違う', ...where, 印: c.repeat, 局面: n.state.repeat }); }
        if (!past.has(key) && pastKind.has(canon(n.state, n.actor, true))) stat.sameContent++;
      }
      if (cs.every(c => c.repeat || c.noGain)) { stat.stuck++; example({ 種類: '印の無い選択肢が無い', seed: gameSeed, ply, step: s.steps }); }

      // (7) コアを 1 つ動かした局面から、今の局面に戻す選択肢の評価値
      const moves = cs.map((c, i) => i).filter(i => CORE_MOVES.includes(cs[i].choice.tag) && next[i] !== null && keys[i] !== now);
      if (moves.length > 0) {
        const n = next[moves[Math.floor(rand() * moves.length)]].state;
        for (const c of (await need('/api/rule/choices', { state: n })).choices.filter(x => x.repeat)) {
          const r = await need('/api/rule/next', { state: n, choice: c.choice });
          if (canon(r.state, r.actor) !== now) continue;
          stat.back++;
          if (s.board[info.actor].fresh > 0) stat.backFresh++;
          if (Math.abs(c.value - value) > 1e-9) { stat.backBad++; example({ 種類: '今の局面の評価値が、戻った時の評価値と違う', seed: gameSeed, ply, 戻す: c.choice, 戻った時: c.value, 今: value }); }
          break;
        }
      }

      // (4) 控えなし
      const bare = (await need('/api/rule/choices', { state: { ...s, trail: [], repeat: false } })).choices;
      const plain = l => JSON.stringify(l.map(c => [c.choice, c.value]));
      if (plain(bare) !== plain(cs)) { stat.bareBad++; example({ 種類: '控えを消すと選択肢が変わる', seed: gameSeed, ply, step: s.steps }); }
      else bare.forEach((c, i) => {
        if (keys[i] !== null && c.repeat !== (keys[i] === now)) {
          stat.bareMarkBad++;
          example({ 種類: '控えなしの時の印が、今の局面と同じかどうかと違う', seed: gameSeed, ply, choice: c.choice, 印: c.repeat });
        }
      });

      // 次に進む選択肢
      const own = x => x.board[info.actor].field.length;
      const weight = cs.map((c, i) => {
        if (next[i] === null) return 0;
        if (c.choice.tag === 'Play') return 4;
        return own(next[i].state) < own(s) ? 0.03 : 1;
      });
      let x = rand() * weight.reduce((a, w) => a + w, 0), pick = 0;
      while (pick < cs.length - 1 && x >= weight[pick]) { x -= weight[pick]; pick++; }
      if (next[pick] === null) break;
      if (cs[pick].repeat) stat.chosen++;

      // (5) 見ない項目
      const seen = { ...s, notes: [], openFresh: false, board: s.board.map((p, i) => (i === info.actor ? { ...p, fresh: 0 } : p)) };
      const again = await need('/api/rule/next', { state: seen, choice: cs[pick].choice });
      if (JSON.stringify(again) !== JSON.stringify(next[pick])) { stat.seenBad++; example({ 種類: 'fresh・openFresh・notes を消すと次の局面が変わる', seed: gameSeed, ply, choice: cs[pick].choice }); }
      info = next[pick];
    }
  }
  const of = (bad, all) => (all - bad) + ' / ' + all;
  console.log('対戦 ' + stat.games + ' (決着まで ' + stat.finished + '。スピリットを並べた局面から始めたもの ' + stat.prepared + ')、局面 ' + stat.positions + '、選択肢 ' + stat.choices + (broken ? '  [--break: スクリプト側の比べ方を変えてある]' : ''));
  console.log('CHECK (1) 印 = スクリプトの履歴での判定: ' + of(stat.flagBad, stat.choices) + ' 件一致 (印の付いた選択肢 ' + stat.marked + ' 件。うちコアの移動・交換以外 ' + stat.markedOther +
    ' 件)、次の局面の repeat も同じ: ' + of(stat.stateBad, stat.choices));
  console.log('  内容は前の局面と同じで、UNIT の id だけが違うもの (別の局面。印は付かない) ' + stat.sameContent + ' 件、同じ種類のスピリットが 2 体以上いた局面 ' + stat.sameKind + '、控えの数の最大 ' + stat.longest);
  console.log('  種類ごと (印 / 選択肢): ' + Object.entries(tags).map(([k, v]) => k + ' ' + v.marked + ' / ' + v.choices).join('、'));
  console.log('CHECK (2) 印の付いた選択肢を選べる: ' + stat.accepted + ' / ' + stat.marked + ' 件 (うち実際に選んで進めた ' + stat.chosen + ' 件)、選べなかった選択肢 ' + stat.refused + ' 件');
  console.log('CHECK (3) 印の無い選択肢が 1 つ以上ある局面: ' + of(stat.stuck, stat.positions));
  console.log('CHECK (4) 控えを消した局面で、選択肢と評価値が同じ: ' + of(stat.bareBad, stat.positions) + '、その時の印の誤り ' + stat.bareMarkBad + ' 件');
  console.log('CHECK (5) fresh・openFresh・notes を消しても次の局面が同じ: ' + of(stat.seenBad, stat.positions));
  console.log('CHECK (6) noGain = コアの移動・交換で、評価値が今の局面以下: ' + of(stat.gainBad, stat.choices) + ' (コアの移動・交換のうち、上がらないもの ' + stat.noGain + ' 件、上がるもの ' + stat.gain + ' 件)');
  console.log('CHECK (7) 今の局面の評価値 = 戻った時の評価値: ' + of(stat.backBad, stat.back) + ' 局面 (うち、引いたカードがある所 ' + stat.backFresh + ')');
  for (const e of examples) console.log('  例 ' + JSON.stringify(e));
  const bad = stat.flagBad + stat.stateBad + stat.refused + stat.stuck + stat.bareBad + stat.bareMarkBad + stat.seenBad + stat.gainBad + stat.backBad;
  const few = [stat.marked, stat.noGain, stat.gain, stat.back].includes(0);
  if (few) console.log('NG 印の付いた選択肢、上がらない・上がるコアの移動、戻す選択肢のどれかを、1 つも調べていない (パラメータを付けて起動しているか確かめる)');
  process.exit(bad > 0 || few ? 1 : 0);
})().catch(e => { console.log('FAIL ' + e + (e.cause ? ' (' + (e.cause.code || e.cause) + ')' : '')); process.exit(1); });
