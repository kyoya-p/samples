// 🤖 AI 生成: 先読み (server/src/Search.kt) の値を、1 手先の API だけで作った総当たりの計算と突き合わせる
// 使い方: node search-check.cjs <1 手先のサーバーの URL> <N 手先のサーバーの URL> <N> <対戦数> <1 対戦で調べる局面数の上限>
//   例: node search-check.cjs http://127.0.0.1:8131 http://127.0.0.1:8133 3 12 10
// 前提: 両方のサーバーが、determinize が何も変えないルールを読んでいること (並べ直しの影響を無くすため)。手順は ../SKILL.md
const [url1, urlN, depthArg, gamesArg, perGameArg] = process.argv.slice(2);
const [base1, baseN] = [url1, urlN].map(u => u && u.replace(/\/+$/, ''));
const depth = Number(depthArg), games = Number(gamesArg), perGame = Number(perGameArg);
let calls = 0;

async function post(base, path, body) {
  calls++;
  const r = await fetch(base + path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(path + ' ' + r.status + ' ' + (await r.text()));
  return r.json();
}

// 選んだ直後の局面 info ({state, actor, winner}) を、席 root から見た値。leaf は「選んだ席 mover から見た 1 手先の値」
async function value(info, mover, left, root, leaf) {
  if (info.actor < 0) return info.winner === root ? 1 : (info.winner < 0 ? 0.5 : 0);
  if (left <= 0) return mover === root ? leaf : 1 - leaf;
  const cs = (await post(base1, '/api/rule/choices', { state: info.state })).choices;
  if (cs.length === 0) return 0.5;
  const vs = [];
  for (const c of cs) {
    const next = await post(base1, '/api/rule/next', { state: info.state, choice: c.choice });
    vs.push(await value(next, info.actor, left - 1, root, c.value));
  }
  return info.actor === root ? Math.max(...vs) : Math.min(...vs);
}

function rng(seed) { let x = seed >>> 0; return () => { x = (Math.imul(x, 1664525) + 1013904223) >>> 0; return x / 4294967296; }; }

(async () => {
  let states = 0, compared = 0, worst = 0, bad = 0, single = 0, differ = 0;
  for (let g = 0; g < games; g++) {
    const rand = rng(1000 + g);
    let info = await post(base1, '/api/rule/initial', { seed: 100 + g });
    let step = 0, checked = 0;
    while (info.actor >= 0 && step < 400) {
      const one = (await post(base1, '/api/rule/choices', { state: info.state })).choices;
      if (one.length === 0) break;
      // 局面を間引いて調べる (序盤から終盤まで当たるように)
      if (checked < perGame && rand() < 0.35) {
        checked++; states++;
        const deep = (await post(baseN, '/api/rule/choices', { state: info.state })).choices;
        if (deep.length !== one.length) throw new Error('選択肢の数が違う');
        if (one.length <= 1) single++;
        for (let i = 0; i < one.length; i++) {
          let want;
          if (one.length <= 1) want = one[i].value;
          else {
            const next = await post(base1, '/api/rule/next', { state: info.state, choice: one[i].choice });
            want = await value(next, info.actor, depth - 1, info.actor, one[i].value);
          }
          const d = Math.abs(want - deep[i].value);
          compared++;
          if (d > worst) worst = d;
          if (d > 1e-9) { bad++; if (bad <= 5) console.log('MISMATCH game=' + g + ' step=' + step + ' choice=' + i + ' want=' + want + ' got=' + deep[i].value); }
          if (Math.abs(one[i].value - deep[i].value) > 1e-9) differ++;
        }
      }
      const pick = one[Math.floor(rand() * one.length)];
      info = await post(base1, '/api/rule/next', { state: info.state, choice: pick.choice });
      step++;
    }
  }
  console.log('search-check depth=' + depth + ': games=' + games + ' states=' + states + ' (選択肢 1 つ: ' + single + ') comparisons=' + compared
    + ' mismatches=' + bad + ' worst=' + worst.toExponential(2) + ' 1 手先と値が違う選択肢=' + differ + ' calls=' + calls);
})().catch(e => { console.log('ERROR ' + e.message); process.exit(1); });
