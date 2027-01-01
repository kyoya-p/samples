// 🤖 AI 生成: 「局面の情報だけで状況を判断できる (過去の履歴は不要)」の確認。進行 rules/rule.qnt 用 (局面 Game の項目名を使う)
// 使い方: node input-check.cjs <URL> [<対戦数 8>] [<乱数の種 1>] [<秒数の上限。省略時は無し>]
//   秒数の上限に達したら、対戦の途中でも進めるのをやめて、それまでに調べた局面で集計する (決着した対戦の数は出力に出る)
//   種を変えて 2 つ同時に動かすと早い (1 つのサーバーに同時に送ってよい。1 組 4 対戦で 1 分ほど)
//   ネクサスを指定する所 (A_NEXUS) は、ネクサスの入ったデッキで起動した時だけ現れる
//   (進行と学習したパラメータで server.exe serve --mode watch … を起動した状態で。手順は ../SKILL.md)
// 選択肢を無作為に選んで対戦を進めながら、局面ごとに次を調べる:
//   (1) 選んだ後の局面が、選ぶ席から見て違うのに、評価値が同じになる選択肢の組が無いか (あれば、評価の入力に足りない情報がある)
//       「席から見た局面」は、見えない部分 (相手の手札、デッキの並び、選んだ結果として引いた・オープンしたカード) を枚数だけにし、
//       カードの id を種類の番号に替え、置き場の中の順を並べ直したもの。決着する選択肢 (評価値 0 / 1) は比べない
//   (2) 直前の出来事 (notes = 履歴) を空にした局面でも、選択肢・評価値・次の局面が同じか
//   (3) 対戦全体で評価した局面すべてについて、「席から見た局面」が同じなら評価値も同じか (見えない情報が入力に混ざっていないか)、
//       違えば評価値も違うか (入力に足りない情報が無いか)。
//       同一局面の印 (選択肢の repeat) が付いた選択肢の評価値も、ここで、前に評価した同じ局面の評価値と比べる。
//       局面が持つ控えと印 (Game の trail と repeat) は「席から見た局面」に入れていないので、入力に混ざっていれば、評価値の違いとして出る
// 進める手は、同一局面の印が付いたものも含めて無作為に選ぶ (人は選べるため)
// 終了コード: 食い違いがあるか、印の付いた選択肢を 1 件も比べられなければ 1
const base = (process.argv[2] || '').replace(/\/+$/, '');
const games = Number(process.argv[3] || 8), seed = Number(process.argv[4] || 1);
const endAt = process.argv[5] ? Date.now() + Number(process.argv[5]) * 1000 : Infinity;
if (!base) {
  console.log('usage: node input-check.cjs <URL> [<対戦数>] [<乱数の種>] [<秒数の上限>]');
  process.exit(2);
}
const ASK = ['', 'マリガン', '継召', 'BP+', '破壊 1 体', '破壊 3 体まで', '破壊 5 体', '疲労', '手札に加える', 'デッキの下', '覚醒', 'コアを置く', 'ネクサスを破壊'];
const STEP_PLACE = 5, STEP_ATTACK_FLASH = 6, STEP_BLOCK_FLASH = 8, A_GATE_PICK = 8, A_AWAKE = 10, A_RITENIA = 11;

let rng = seed;
const rand = n => { rng = (rng * 1103515245 + 12345) % 2147483648; return Math.floor(rng / 65536) % n; };
const post = async (path, body) => {
  const r = await fetch(base + path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(path + ' ' + r.status + ' ' + (await r.text()).slice(0, 200));
  return r.json();
};

const kinds = l => l.map(c => c.kind).sort((a, b) => a - b);
// 席 seat から見た局面。先の進み方に関係しない、使い終わった項目の残りの値は入れない
const seenBy = (s, seat) => {
  const using = s.user >= 0;
  const flash = s.steps === STEP_ATTACK_FLASH || s.steps === STEP_BLOCK_FLASH || (using && (s.back === STEP_ATTACK_FLASH || s.back === STEP_BLOCK_FLASH));
  const lasting = s.board.flatMap(p => p.effects);
  const unit = u => JSON.stringify([
    u.card.kind, u.cores, u.soul, u.tired, u.card.id === s.attacker, u.card.id === s.blocker,
    lasting.filter(e => e.unit === u.card.id).map(e => e.bp).sort((a, b) => a - b), // 続いている効果
    (s.ask === A_AWAKE || s.ask === A_RITENIA) && s.askUnit === u.card.id,
    s.ask !== A_GATE_PICK && s.picked.includes(u.card.id)]);
  const side = (p, own) => ({
    life: p.life, coreReserve: p.coreReserve, coreReserveSoul: p.coreReserveSoul, coreTrash: p.coreTrash, coreTrashSoul: p.coreTrashSoul,
    デッキの枚数: p.deck.length, 手札の枚数: p.hand.length,
    hand: own ? kinds(p.hand.slice(0, p.hand.length - p.fresh)) : null, 伏せた手札: own ? p.fresh : null,
    field: p.field.map(unit).sort(), trush: kinds(p.trush), removed: kinds(p.removed),
    lifeLost: p.lifeLost, awake: p.awake, zeku: p.zeku,
  });
  // 席は番号ではなく「自分か相手か」にする (両方の席が同じデッキなので、席を入れ替えた局面は同じ内容)
  const who = x => (x < 0 ? null : x === seat ? '自分' : '相手');
  return {
    me: side(s.board[seat], true), op: side(s.board[1 - seat], false),
    first: who(s.first), player: who(s.player), turn: s.turn, step: s.steps, winner: who(s.winner),
    user: who(s.user), pending: kinds(s.pending), useEff: s.useEff, exList: kinds(s.exList), vanRed: s.vanRed, vanStella: s.vanStella, payLeft: s.payLeft,
    back: using ? s.back : null, placed: s.steps === STEP_PLACE ? [s.placed, s.placedSoul] : null,
    ask: s.ask, askSeat: who(s.askSeat), askN: s.askN, 選び終えた数: s.picked.length,
    opened: s.openFresh ? s.opened.length : kinds(s.opened), flashSeat: flash ? who(s.flashSeat) : null, passes: flash ? s.passes : null,
  };
};
const diffKeys = (a, b) => Object.keys(a).flatMap(k => (JSON.stringify(a[k]) === JSON.stringify(b[k]) ? []
  : k === 'me' || k === 'op' ? Object.keys(a[k]).filter(j => JSON.stringify(a[k][j]) !== JSON.stringify(b[k][j])).map(j => k + '.' + j) : [k]));

(async () => {
  const stat = {}, examples = [];
  let positions = 0, finished = 0, pairs = 0, same = 0, history = 0, historyBad = 0;
  const valueOfView = new Map();   // 席から見た局面 → 評価値
  let leaks = 0;                   // 見える内容が同じなのに、評価値が違った回数
  // 同一局面の印が付いた選択肢: 全体 / 進める手に選んだもの / 前に評価した同じ局面があるもの / そのうち評価値が違ったもの
  let marked = 0, markedPicked = 0, markedKnown = 0, markedBad = 0;
  for (let g = 0; g < games && Date.now() < endAt; g++) {
    let info = await post('/api/rule/initial', { seed: 100000 * seed + g });
    for (let ply = 0; Date.now() < endAt; ply++) {
      const s = info.state;
      const cs = (await post('/api/rule/choices', { state: s })).choices || [];
      if (cs.length === 0) { finished++; break; }
      positions++;
      const seat = info.actor;
      const next = [];
      for (const c of cs) next.push(await post('/api/rule/next', { state: s, choice: c.choice }));
      const views = next.map(n => seenBy(n.state, seat));
      const keys = views.map(v => JSON.stringify(v));
      for (let i = 0; i < cs.length; i++) {
        if (cs[i].repeat) marked++;
        if (cs[i].value === 0 || cs[i].value === 1) continue;
        const known = valueOfView.get(keys[i]);
        if (known === undefined) { valueOfView.set(keys[i], cs[i].value); continue; }
        const differs = Math.abs(known - cs[i].value) > 1e-9;
        if (cs[i].repeat) { markedKnown++; if (differs) markedBad++; }
        if (differs) {
          leaks++;
          if (leaks <= 3) examples.push({ kind: '見える内容が同じで評価値が違う', a: known, b: cs[i].value, view: views[i] });
        }
      }
      for (let i = 0; i < cs.length; i++) for (let j = i + 1; j < cs.length; j++) {
        if (keys[i] === keys[j] || cs[i].value === 0 || cs[i].value === 1) continue;
        const kind = [cs[i].choice.tag, cs[j].choice.tag].filter((x, k, l) => l.indexOf(x) === k).join('/') + (s.ask ? ' (' + ASK[s.ask] + ')' : '');
        const st = (stat[kind] = stat[kind] || { pairs: 0, same: 0 });
        st.pairs++; pairs++;
        if (Math.abs(cs[i].value - cs[j].value) < 1e-12) {
          st.same++; same++;
          if (examples.filter(x => x.kind === kind).length < 3)
            examples.push({ kind, a: cs[i].choice, b: cs[j].choice, value: cs[i].value, 違う項目: diffKeys(views[i], views[j]) });
        }
      }
      // (2) 履歴なし
      const pick = rand(cs.length);
      if (cs[pick].repeat) markedPicked++;
      const bare = { ...s, notes: [] };
      const c2 = (await post('/api/rule/choices', { state: bare })).choices || [];
      const n2 = await post('/api/rule/next', { state: bare, choice: cs[pick].choice });
      history++;
      if (JSON.stringify(c2) !== JSON.stringify(cs) || JSON.stringify(n2) !== JSON.stringify(next[pick])) historyBad++;
      info = next[pick];
    }
  }
  console.log('対戦 ' + games + ' (決着 ' + finished + ')、局面 ' + positions);
  console.log('CHECK 見える内容が違う選択肢の組: ' + pairs + ' 組のうち、評価値が同じもの ' + same + ' 組');
  for (const [k, v] of Object.entries(stat).filter(([, v]) => v.same > 0)) console.log('  ' + k + ': ' + v.same + ' / ' + v.pairs + ' 組');
  for (const e of examples) console.log('  例 ' + JSON.stringify(e));
  const picks = Object.entries(stat).filter(([k]) => k.startsWith('Pick')).map(([k, v]) => k + ' ' + v.pairs);
  console.log('  (Pick の内訳: ' + picks.join('、') + ')');
  // 評価値の順に並べ、隣どうしの差がごく小さい (入力が同じと見なせる) のに見える内容が違うものを数える
  const sorted = [...valueOfView.entries()].sort((a, b) => a[1] - b[1]);
  let clash = 0;
  for (let i = 1; i < sorted.length; i++) {
    if (sorted[i][1] - sorted[i - 1][1] >= 1e-13) continue;
    clash++;
    if (clash <= 3) console.log('  例 評価値 ' + sorted[i][1] + ' が同じ。違う項目: ' + diffKeys(JSON.parse(sorted[i - 1][0]), JSON.parse(sorted[i][0])).join('、'));
  }
  console.log('CHECK 対戦全体で評価した、見える内容が違う局面 ' + sorted.length + ' 件: 評価値が同じもの ' + clash + ' 件 / 見える内容が同じなのに評価値が違ったもの ' + leaks + ' 件');
  console.log('CHECK 同一局面の印が付いた選択肢 ' + marked + ' 件 (進める手に選んだもの ' + markedPicked + ' 件): 前に評価した同じ局面があるもの ' + markedKnown + ' 件のうち、評価値が違ったもの ' + markedBad + ' 件');
  console.log('CHECK 履歴 (notes) なしの局面: ' + (history - historyBad) + ' / ' + history + ' 件で、選択肢・評価値・次の局面が同じ');
  process.exit(same || historyBad || clash || leaks || markedKnown === 0 ? 1 : 0);
})().catch(e => { console.log('FAIL ' + e); process.exit(1); });
