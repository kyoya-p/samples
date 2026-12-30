// 🤖 AI 生成: 進行 (rules/bsrule.qnt) の部品「並べ替え」(normSeed / nextRng / rngBelow / shuffle) と、先攻の決め方の確認
// 使い方: node shuffle-check.cjs <URL> [<サーバーと比べる seed の数 (既定 2000)>] [<偏りを調べる seed の数 (既定 200000)>] [--break]
//   <URL> は、進行 rules/bsrule.qnt を serve --mode watch で起動したサーバー。手順は ../SKILL.md
//   局面のデッキの並びは、席ごとの 手札 + デッキ の順で読む (initial は並べ替えたデッキの先頭 4 枚を手札にし、先攻だけ次の 1 枚を手札の後ろに足す)。
//   席ごとのデッキを decks に持つ局面 (2026-12-30 までの雛形の形) も読める
// 調べること:
//   (1) サーバーの POST /api/rule/initial {seed} が返すデッキの並びと先攻の席が、同じ計算をこのスクリプトでやり直した結果と同じ
//       (seed は 0 からの連番、30 ビットの乱数、負の数、2147483648 以上の数)
//   (2) 並びの偏り (このスクリプトの計算で、30 ビットの乱数の seed と、0 からの連番の seed のそれぞれについて)
//       先頭のカードの種類の分布 / デッキの最初のカード (通し番号 0) が並べ替えの後に来る位置の分布 /
//       先頭 4 枚に入る種類ごとの枚数の平均 / 先頭 2 枚が同じ種類になる割合 / 席 0 と席 1 の先頭が同じ通し番号になる割合
//       分布はカイ二乗の値、平均と割合は期待値との差 (標準誤差の何倍か) で見る
//       (連番の seed では、カイ二乗の値が乱数の seed の時より小さく出る = 並びの出方が均等に寄る。2026-12-30 に観測)
// --break は検査そのものの確認用 (このスクリプト側の計算をわざと変える。(1) が食い違いを報告して終了コード 1 になる)
// 終了コード: 食い違いがあるか、偏りの値が下の上限を超えれば 1
const base = (process.argv[2] || '').replace(/\/+$/, '');
const rest = process.argv.slice(3).filter(a => a !== '--break');
const broken = process.argv.includes('--break');
const apiCount = Number(rest[0] || 2000);
const statCount = Number(rest[1] || 200000);
if (!base) {
  console.log('usage: node shuffle-check.cjs <URL> [<比べる seed の数>] [<偏りを調べる seed の数>] [--break]');
  process.exit(2);
}

// rules/bsrule.qnt の部品と同じ計算
const MOD = 2147483648n;
const normSeed = seed => ((BigInt(seed) % MOD) + MOD) % MOD;
const nextRng = r => (r * 1103515245n + 12345n) % MOD;
const rngBelow = (r, n) => Number((r / (broken ? 32768n : 65536n)) % BigInt(n));
const shuffle = (list, rng) => {
  const left = list.slice(), out = [];
  let r = rng;
  for (let k = 0; k < list.length; k++) {
    r = nextRng(r);
    const i = rngBelow(r, left.length);
    out.push(left[i]);
    left.splice(i, 1);
  }
  return { out, rng: r };
};
const initial = (seed, decks) => {
  const d0 = shuffle(decks[0], normSeed(seed));
  const d1 = shuffle(decks[1], d0.rng);
  return [d0.out, d1.out];
};
// 先攻の席 (rules/bsrule.qnt の initial と同じ計算)
const firstSeat = (seed, decks) => {
  const d0 = shuffle(decks[0], normSeed(seed));
  const d1 = shuffle(decks[1], d0.rng);
  return rngBelow(nextRng(d1.rng), 2);
};
// 局面から、席ごとのデッキの並び (並べ替えた直後の順)
const decksOf = st => (Array.isArray(st.decks) ? st.decks : st.players.map(pl => pl.hand.concat(pl.deck)));

// 種を決めた乱数 (seed の一覧を毎回同じにするため)
const mulberry32 = a => () => {
  a = (a + 0x6D2B79F5) | 0;
  let t = Math.imul(a ^ (a >>> 15), 1 | a);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};

// 接続に失敗した時は、間を置いて 3 回までやり直す (やり直した回数は最後に出力する)
let retries = 0;
const post = async (path, body) => {
  for (let attempt = 0; ; attempt++) {
    try {
      const res = await fetch(base + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      if (!res.ok) throw new Error(path + ' -> ' + res.status + ' ' + (await res.text()).slice(0, 200));
      return await res.json();
    } catch (e) {
      if (!(e instanceof TypeError) || attempt >= 3) throw new Error(e + (e.cause ? ' (' + (e.cause.code || e.cause) + ')' : ''));
      retries++;
      await new Promise(r => setTimeout(r, 200));
    }
  }
};

(async () => {
  let bad = 0;
  // 並べ替える前の並び (通し番号の順) は、サーバーが返したデッキを id の順に並べて作る
  const first = await post('/api/rule/initial', { seed: 0 });
  const st0 = first.state;
  if (!st0 || !(Array.isArray(st0.decks) || (Array.isArray(st0.players) && st0.players.every(pl => Array.isArray(pl.hand) && Array.isArray(pl.deck))))) {
    console.log('FAIL 応答の局面に、席ごとのデッキ (players の hand と deck、または decks) が無い');
    process.exit(1);
  }
  const hasFirst = typeof st0.first === 'number';
  const decks = decksOf(st0).map(d => d.slice().sort((a, b) => a.id - b.id));
  const size = decks[0].length;
  const kinds = Math.max(...decks[0].map(c => c.kind));
  const copies = Array.from({ length: kinds + 1 }, (_, k) => decks[0].filter(c => c.kind === k).length);
  console.log('デッキ: 席 0 が ' + size + ' 枚 (種類 ' + kinds + ')、席 1 が ' + decks[1].length + ' 枚' + (broken ? '  [--break: スクリプト側の計算を変えてある]' : ''));

  // (1) サーバーとの突き合わせ
  const rnd = mulberry32(12345);
  const seeds = [];
  for (let i = 0; i < Math.floor(apiCount / 2); i++) seeds.push(i);
  while (seeds.length < apiCount - 8) seeds.push(Math.floor(rnd() * 1073741824));
  seeds.push(-1, -7, -2147483649, 2147483648, 2147483649, 4294967296, 1073741823, 9007199254740991);
  let same = 0, differ = 0, firstSame = 0, firstDiffer = 0;
  const firstCount = [0, 0];
  for (const seed of seeds) {
    const state = (await post('/api/rule/initial', { seed })).state;
    const got = decksOf(state);
    const want = initial(seed, decks);
    if (hasFirst) {
      if (state.first === firstSeat(seed, decks)) firstSame++; else firstDiffer++;
      firstCount[state.first]++;
    }
    if (JSON.stringify(got) === JSON.stringify(want)) same++;
    else {
      differ++;
      if (differ <= 3) console.log('  食い違い seed=' + seed + ' サーバー ' + JSON.stringify(got[0].slice(0, 6).map(c => c.id)) + ' / スクリプト ' + JSON.stringify(want[0].slice(0, 6).map(c => c.id)));
    }
  }
  console.log('CHECK サーバーとの突き合わせ: ' + same + ' / ' + seeds.length + ' 件一致 (連番 ' + Math.floor(apiCount / 2) + ' 件、乱数、負の数と 2147483648 以上の数 8 件を含む)' +
    (retries > 0 ? '  接続のやり直し ' + retries + ' 回' : ''));
  if (differ > 0) bad++;
  if (hasFirst) {
    console.log('CHECK 先攻の席: ' + firstSame + ' / ' + seeds.length + ' 件一致 (サーバーの結果は 席 0 が ' + firstCount[0] + ' 件、席 1 が ' + firstCount[1] + ' 件)');
    if (firstDiffer > 0) bad++;
  }

  // (2) 偏り
  const chi2 = (counts, expected) => counts.reduce((s, c, i) => (expected[i] > 0 ? s + (c - expected[i]) ** 2 / expected[i] : s), 0);
  const stats = (label, seedAt) => {
    const firstKind = Array(kinds + 1).fill(0);
    const posOfZero = Array(size).fill(0);
    const topKind = Array(kinds + 1).fill(0);
    let sameIndex = 0, sameKind = 0;
    for (let n = 0; n < statCount; n++) {
      const [d0, d1] = initial(seedAt(n), decks);
      firstKind[d0[0].kind]++;
      if (d0[0].kind === d0[1].kind) sameKind++;
      posOfZero[d0.findIndex(c => c.id === decks[0][0].id)]++;
      for (let i = 0; i < 4; i++) topKind[d0[i].kind]++;
      if (d0[0].id - decks[0][0].id === d1[0].id - decks[1][0].id) sameIndex++;
    }
    const cFirst = chi2(firstKind, copies.map(c => statCount * c / size));
    const cPos = chi2(posOfZero, Array(size).fill(statCount / size));
    // 先頭 4 枚に入る種類 k の枚数: 期待値 4 * 枚数 / size、分散は超幾何分布
    let worstZ = 0;
    for (let k = 1; k <= kinds; k++) {
      const p = copies[k] / size;
      const variance = 4 * p * (1 - p) * (size - 4) / (size - 1);
      const z = Math.abs(topKind[k] / statCount - 4 * p) / Math.sqrt(variance / statCount);
      if (z > worstZ) worstZ = z;
    }
    const pSame = 1 / size;
    const zSame = Math.abs(sameIndex / statCount - pSame) / Math.sqrt(pSame * (1 - pSame) / statCount);
    // 先頭 2 枚が同じ種類になる確率: Σ 枚数 × (枚数 - 1) / (size × (size - 1))
    const pKind = copies.reduce((s, c) => s + c * (c - 1), 0) / (size * (size - 1));
    const zKind = Math.abs(sameKind / statCount - pKind) / Math.sqrt(pKind * (1 - pKind) / statCount);
    // 上限: カイ二乗は有意水準 0.1% の値 (自由度 14 で 36.12、自由度 39 で 72.06)、差は標準誤差の 4 倍
    const limitFirst = kinds - 1 === 14 ? 36.12 : (kinds - 1) * 3;
    const limitPos = size - 1 === 39 ? 72.06 : (size - 1) * 2;
    const ok = cFirst <= limitFirst && cPos <= limitPos && worstZ <= 4 && zSame <= 4 && zKind <= 4;
    console.log('CHECK 偏り (' + label + ' ' + statCount + ' 件): 先頭の種類 カイ二乗 ' + cFirst.toFixed(2) + ' (上限 ' + limitFirst + ') / 位置 カイ二乗 ' + cPos.toFixed(2) +
      ' (上限 ' + limitPos + ') / 先頭 4 枚の平均の差 最大 ' + worstZ.toFixed(2) + ' 倍 / 先頭 2 枚が同じ種類の割合の差 ' + zKind.toFixed(2) +
      ' 倍 / 先頭が同じ番号の割合の差 ' + zSame.toFixed(2) + ' 倍 (上限 4) → ' + (ok ? 'ok' : 'NG'));
    if (!ok) bad++;
  };
  const rnd2 = mulberry32(777);
  stats('乱数の seed', () => Math.floor(rnd2() * 1073741824));
  stats('連番の seed', n => n);
  process.exit(bad > 0 ? 1 : 0);
})().catch(e => { console.log('FAIL ' + e); process.exit(1); });
