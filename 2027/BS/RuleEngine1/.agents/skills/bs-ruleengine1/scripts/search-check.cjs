// 🤖 AI 生成: 先読み (server/src/Search.kt) の値を、1 手先の API だけで作った総当たりの計算と突き合わせる
// 使い方: node search-check.cjs <1 手先のサーバーの URL> <N 手先のサーバーの URL> <N>
//           [<対戦数 6>] [<1 対戦で調べる局面数の上限 8>] [<調べる秒数の上限 55>] [<乱数の種 1>]
//   例: node search-check.cjs http://127.0.0.1:8134 http://127.0.0.1:8136 3
// 前提: 両方のサーバーが、determinize が何も変えない進行と、同じパラメータを読んでいること (並べ直しの影響を無くすため)。手順は ../SKILL.md
// 総当たりの決め方は先読みと同じ:
//   選んだ席の番は子の最大、相手の番は最小。末端は「選んだ席から見た 1 手先の評価値」(選んだ席でなければ 1 から引く)
//   2 手目以降は、PC が選ばない選択肢 (同一局面になる repeat と、評価値が今の局面より上がらない noGain) をたどらない。
//   noGain を除くと 1 つも残らない所では、repeat だけを除く。印は 1 手先のサーバーの答えを使う (印が正しいかは repeat-check.cjs)
//   1 手目 (調べる局面の選択肢) は、印の付いたものにも値が付くので、それも比べる
// 調べる局面: 無作為に選んで進めた対戦 (印の付いた選択肢も選ぶ) の、途中のある手から後の局面。
//   同一局面の印の付いた選択肢がある局面と、ない局面を、半分ずつ選ぶ
// 終了コード: 食い違いがあるか、比べた数が 0 なら 1
const [url1, urlN, depthArg, gamesArg, perGameArg, limitArg, seedArg] = process.argv.slice(2);
const [base1, baseN] = [url1, urlN].map(u => u && u.replace(/\/+$/, ''));
const depth = Number(depthArg), games = Number(gamesArg || 6), perGame = Number(perGameArg || 8);
const limitSec = Number(limitArg || 55), seed = Number(seedArg || 1);
if (!base1 || !baseN || !(depth >= 2)) {
  console.log('usage: node search-check.cjs <1 手先の URL> <N 手先の URL> <N (2 以上)> [<対戦数>] [<1 対戦の局面数>] [<秒数の上限>] [<乱数の種>]');
  process.exit(2);
}

// 要求は、同時に 8 件まで
let calls = 0, active = 0;
const waiting = [];
async function post(base, path, body) {
  if (active >= 8) await new Promise(r => waiting.push(r));
  active++;
  calls++;
  try {
    const r = await fetch(base + path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error(path + ' ' + r.status + ' ' + (await r.text()).slice(0, 200));
    return await r.json();
  } finally {
    active--;
    if (waiting.length) waiting.shift()();
  }
}
const answerOf = (base, s) => post(base, '/api/rule/choices', { state: s });
const choicesOf = async (base, s) => (await answerOf(base, s)).choices;
const nextOf = (s, c) => post(base1, '/api/rule/next', { state: s, choice: c.choice });

// 選んだ直後の局面 info ({state, actor, winner}) を、席 root から見た値。あと left 手ぶん (1 以上) たどる。
//   v     PC が選ばない選択肢をたどらない時の値 (先読みと比べる)
//   rep   repeat だけをたどらない時の値 / all  どれもたどる時の値 (除くかどうかで値が変わる場合を、実際に調べているかを数えるため)
//   cut   repeat でたどらなかった選択肢の数 / cutGain  noGain でたどらなかった選択肢の数
async function value(info, left, root) {
  if (info.actor < 0) {
    const w = info.winner === root ? 1 : info.winner < 0 ? 0.5 : 0;
    return { v: w, rep: w, all: w, cut: 0, cutGain: 0 };
  }
  const mine = info.actor === root;
  const cs = await choicesOf(base1, info.state);
  const sub = await Promise.all(cs.map(async c => {
    // 末端は 1 手先の評価値 (決着する選択肢の 1 / 0 / 0.5 も、この値に入っている)
    if (left === 1) { const x = mine ? c.value : 1 - c.value; return { v: x, rep: x, all: x, cut: 0, cutGain: 0 }; }
    return value(await nextOf(info.state, c), left - 1, root);
  }));
  const best = l => (mine ? Math.max(...l) : Math.min(...l));
  const open = sub.filter((x, i) => !cs[i].repeat);
  if (open.length === 0) throw new Error('同一局面にならない選択肢が無い');
  const plain = sub.filter((x, i) => !cs[i].repeat && !cs[i].noGain), used = plain.length > 0 ? plain : open;
  return { v: best(used.map(x => x.v)), rep: best(open.map(x => x.rep)), all: best(sub.map(x => x.all)),
    cut: cs.length - open.length + used.reduce((a, x) => a + x.cut, 0), cutGain: open.length - used.length + used.reduce((a, x) => a + x.cutGain, 0) };
}

function rng(n) { let x = n >>> 0; return () => { x = (Math.imul(x, 1664525) + 1013904223) >>> 0; return x / 4294967296; }; }

(async () => {
  const t0 = Date.now();
  const st = { states: 0, single: 0, compared: 0, bad: 0, worst: 0, differ: 0, flagBad: 0, marks: 0, markedStates: 0, cut: 0, cutStates: 0, matters: 0, mattersMarked: 0, gainMarks: 0, cutGain: 0, cutGainStates: 0, mattersGain: 0, nowBad: 0 };
  let stopped = false, played = 0;

  const examine = async (info, one, where) => {
    const answer = await answerOf(baseN, info.state), deep = answer.choices;
    // 今の局面の評価値は、先読みの指定があっても先読みなしの値
    if (answer.now !== (await answerOf(base1, info.state)).now) st.nowBad++;
    if (deep.length !== one.length) throw new Error('選択肢の数が違う');
    st.states++;
    if (one.some(c => c.repeat)) st.markedStates++;
    if (one.length <= 1) st.single++;
    const want = one.length <= 1 ? one.map(c => ({ v: c.value, rep: c.value, all: c.value, cut: 0, cutGain: 0 }))
      : await Promise.all(one.map(async c => value(await nextOf(info.state, c), depth - 1, info.actor)));
    const cut = want.reduce((a, x) => a + x.cut, 0);
    st.cut += cut;
    if (cut > 0) st.cutStates++;
    const cutGain = want.reduce((a, x) => a + x.cutGain, 0);
    st.cutGain += cutGain;
    if (cutGain > 0) st.cutGainStates++;
    for (let i = 0; i < one.length; i++) {
      const d = Math.abs(want[i].v - deep[i].value);
      st.compared++;
      if (d > st.worst) st.worst = d;
      if (!(d <= 1e-9)) {
        st.bad++;
        if (st.bad <= 5) console.log('MISMATCH ' + where + ' 選択肢 ' + i + ' ' + JSON.stringify(one[i].choice) + ' 総当たり ' + want[i].v + ' / 先読み ' + deep[i].value);
      }
      if (one[i].repeat) st.marks++;
      if (one[i].noGain) st.gainMarks++;
      if (['repeat', 'noGain'].some(k => typeof one[i][k] !== 'boolean' || one[i][k] !== deep[i][k])) st.flagBad++;
      if (Math.abs(one[i].value - deep[i].value) > 1e-9) st.differ++;
      if (Math.abs(want[i].all - want[i].rep) > 1e-9) { st.matters++; if (one[i].repeat) st.mattersMarked++; }
      if (Math.abs(want[i].rep - want[i].v) > 1e-9) st.mattersGain++;
    }
  };

  for (let g = 0; g < games && !stopped; g++) {
    const rand = rng(100000 * seed + g);
    let info = await post(base1, '/api/rule/initial', { seed: 1000 * seed + g });
    // 序盤から終盤まで当たるように、調べ始める手を対戦ごとに変える
    const start = Math.floor(rand() * 160);
    const left = { marked: Math.ceil(perGame / 2), plain: Math.floor(perGame / 2) };
    played++;
    for (let step = 0; info.actor >= 0 && step < 600 && left.marked + left.plain > 0; step++) {
      const one = await choicesOf(base1, info.state);
      if (one.length === 0) break;
      const kind = one.some(c => c.repeat) ? 'marked' : 'plain';
      if (step >= start && left[kind] > 0 && rand() < 0.5) {
        if (Date.now() - t0 > limitSec * 1000) { stopped = true; break; }
        left[kind]--;
        await examine(info, one, '対戦 ' + g + ' 手 ' + step);
      }
      info = await nextOf(info.state, one[Math.floor(rand() * one.length)]);
    }
  }
  console.log('search-check depth=' + depth + ': 対戦 ' + played + '、調べた局面 ' + st.states + ' (選択肢 1 つ: ' + st.single + ')、要求 ' + calls + ' 回、'
    + Math.round((Date.now() - t0) / 1000) + ' 秒' + (stopped ? ' (秒数の上限 ' + limitSec + ' で終わり)' : ''));
  console.log('CHECK 評価値: ' + (st.compared - st.bad) + ' / ' + st.compared + ' 件が総当たりと一致 (最大の差 ' + st.worst.toExponential(2) + ')。1 手先と値が違う選択肢 ' + st.differ + ' 件');
  console.log('CHECK 印: ' + (st.compared - st.flagBad) + ' / ' + st.compared + ' 件が 1 手先と同じ。同一局面の印 ' + st.marks + ' 件 (' + st.markedStates + ' 局面)、評価値が上がらない印 ' + st.gainMarks
    + ' 件。今の局面の評価値が 1 手先と違う局面 ' + st.nowBad);
  console.log('CHECK 2 手目以降で、同一局面なのでたどらなかった選択肢: ' + st.cut + ' 件 (' + st.cutStates + ' 局面)。たどると値が変わる 1 手目の選択肢 ' + st.matters + ' 件 (うち印の付いたもの ' + st.mattersMarked + ' 件)');
  console.log('CHECK 2 手目以降で、評価値が上がらないのでたどらなかった選択肢: ' + st.cutGain + ' 件 (' + st.cutGainStates + ' 局面)。たどると値が変わる 1 手目の選択肢 ' + st.mattersGain + ' 件');
  process.exit(st.bad || st.flagBad || st.nowBad || st.compared === 0 ? 1 : 0);
})().catch(e => { console.log('ERROR ' + e.message + (e.cause ? ' (' + (e.cause.code || e.cause) + ')' : '')); process.exit(1); });
