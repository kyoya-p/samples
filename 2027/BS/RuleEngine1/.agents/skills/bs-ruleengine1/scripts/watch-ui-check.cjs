// 🤖 AI 生成: PC 同士の自動進行の表示の確認 (1 対戦を最初から最後まで見て、次の対戦が自動で始まるところまで)
// 使い方: node watch-ui-check.cjs <playwright-core の場所> <URL> <スクリーンショットの出力先>
//   (server.exe serve --mode watch … で起動した状態で。手順は ../SKILL.md)
// 進め方: 配信を 1 件ずつ画面のプログラムに渡し、渡した直後の画面の内容を、その配信と組にして控える (画面の更新は、受け取りの処理の中で終わる)。
//   配信された版をすべて見比べるので、CPU が混んでいて処理が遅れても、見比べる版は減らない。
//   スクリーンショットを撮る場面では、撮り終わるまで続きの配信を渡さずに待たせる (撮っている間に盤面が進まないように)
// 調べること:
//   配信     版が 1 つずつ進む / 1 版ごとに手が 1 つ増える /
//            増えた手は、直前の配信で選ぶ番だった席の、同一局面の印 (repeat) も「上がらない」の印 (noGain) も無い選択肢の中で評価値が最大のもの /
//            noGain は、コアの移動・交換で、評価値が今の局面の評価値 (now) 以下のものにだけ付く / 選ばれたコアの移動・交換は、評価値が now より上がる /
//            1 つの対戦の中で、同じ局面が 2 度現れない (repeat を使わずに、盤面と選択肢の表示名で比べる) /
//            決着の後に次の対戦が自動で始まる / 置き場と同じ名前の数値 (手札など) が、その置き場の札の数と同じ
//   画面     配信と同じ内容 (選択肢と評価値と 2 種類の印、今の局面の評価値、手ごとの評価値の表、番の表示、盤面の札の数) / 操作できる部品が無い / 横にはみ出さない /
//            札の中身 (名前・内容・印・評価値) が札の枠からはみ出さない / 選択肢の行の中身が、行からはみ出さず、重ならない /
//            経過欄の行が、その対戦の配信の出来事 (view.notes。無いルールでは view.note) を起きた順に並べたものと同じ
//   サーバー 操作の要求 (POST /api/game/new と /api/game/choose) を 409 で断る
// スクリーンショット: watch-mid.png (8 手目。それより短い対戦では撮らない) / watch-end.png (決着) / watch-next.png (次の対戦の 1 手目) /
//   watch-repeat.png (同一局面の印の付いた選択肢が初めて出た場面) / watch-repeat-top.png (印の付いた選択肢の評価値が、全体で最大の場面) /
//   watch-repeat-card.png (札の上にも印が出た場面) / watch-nogain.png (「上がらない」の印が初めて出た場面) /
//   watch-nogain-top.png (「上がらない」選択肢の評価値が、PC が選ぶ候補のどれよりも大きい場面)。
//   印の 5 枚は、次の対戦が始まってから 40 秒まで待ち、その場面が無ければ撮らない
// 終了コード: 食い違い・エラーがあれば 1
const fs = require('fs');
const { chromium } = require(process.argv[2]);
const base = (process.argv[3] || '').replace(/\/+$/, '');
const out = process.argv[4];
if (!base || !out) {
  console.log('usage: node watch-ui-check.cjs <playwright-core> <URL> <出力先>');
  process.exit(2);
}

// 画面 (web/src/main.kt の valueText) と同じ丸め方: 小数 2 桁、ちょうど半分は偶数側
const roundHalfEven = x => {
  if (x % 0.5 !== 0) return Math.round(x);
  const fl = Math.floor(x);
  return fl % 2 === 0 ? fl : Math.ceil(x);
};
const f2 = v => { const h = roundHalfEven(v * 100); return Math.floor(h / 100) + '.' + String(h % 100).padStart(2, '0'); };
const fmt = t => (t ? t.nums.reduce((s, n, i) => s.split('{' + i + '}').join(String(n)), t.text) : '');
const near = (a, b) => Math.abs(a - b) < 1e-9;
// PC が選ぶ候補 (サーバーの bestIndex と同じ決め方): 印の無い選択肢。それが 1 つも無ければ、同一局面にならない選択肢
const openOf = s => { const open = s.choices.filter(c => !c.repeat), rising = open.filter(c => !c.noGain); return rising.length ? rising : open; };
// コアの移動・交換の選択肢か (表示名の始まりで見分ける。rules/rule.qnt の describe)
const isMove = label => /^(移動|交換): /.test(fmt(label));
// 局面の内容 (札の番号と並び順、経過、手の記録、評価値は入れない)。選択肢の表示名は、盤面に出ない途中の状態を区別するために入れる
const boardKey = s => JSON.stringify([s.actor, s.view.message, s.view.sides.map(side => [side.name, side.counters,
  side.zones.map(z => [z.name, z.items.map(it => JSON.stringify([it.face, it.label, it.detail, it.tags])).sort()])]),
  s.choices.map(c => fmt(c.desc.label)).sort()]);
// 配信 1 件ぶんの経過欄の行 (web/src/main.kt と同じ決め方: notes があればその全部、無ければ note の 1 行)
const notesOf = s => {
  const all = (s.view.notes || []).map(fmt).filter(x => x !== '');
  return all.length ? all : [fmt(s.view.note)].filter(x => x !== '');
};

// ページの中で動かす: 画面の内容を読む
const readPage = () => {
  const b = document.body;
  const text = sel => { const e = document.querySelector(sel); return e ? e.textContent : null; };
  const inner = (e, sel) => { const k = e.querySelector(sel); return k ? k.textContent : null; };
  const outside = (q, r) => q.top < r.top - 0.5 || q.bottom > r.bottom + 0.5 || q.left < r.left - 0.5 || q.right > r.right + 0.5;
  const overlap = (p, q) => q.left < p.right - 0.5 && p.left < q.right - 0.5 && q.top < p.bottom - 0.5 && p.top < q.bottom - 0.5;
  return {
    game: Number(b.getAttribute('data-game')), version: Number(b.getAttribute('data-version')), cls: b.className,
    title: text('#title'), docTitle: document.title, message: text('#message'), turn: text('#turn'),
    choicesTitle: text('#choices-title'), hint: text('#hint'),
    choices: [...document.querySelectorAll('#choices .choice')].map(c => ({
      label: c.querySelector('.choice-label').textContent, value: inner(c, '.value'), best: !!c.querySelector('.value.best'), repeat: inner(c, '.repeat'), nogain: inner(c, '.nogain'),
    })),
    none: text('#choices .none'),
    movesTitle: text('#moves-title'),
    movesHidden: document.querySelector('#moves-panel').hidden,
    moves: [...document.querySelectorAll('#moves tr')].map(tr => [...tr.children].map(td => td.textContent)),
    operable: document.querySelectorAll('button, input, select, textarea, a[href], [onclick], [tabindex], [contenteditable]').length,
    sides: [...document.querySelectorAll('#board .side')].map(s => ({
      name: s.querySelector('.side-name').textContent,
      counters: [...s.querySelectorAll('.counter')].map(c => [c.querySelector('.counter-name').textContent, c.querySelector('.counter-value').textContent]),
      zones: [...s.querySelectorAll('.zone')].map(z => ({
        name: z.querySelector('.zone-name').textContent,
        cards: z.querySelectorAll('.card').length,
        backs: z.querySelectorAll('.card.back').length,
        // 札ごとの文 (名前、内容、印)。評価値・最大の印・PC が選ばない選択肢の印は options で比べる
        texts: [...z.querySelectorAll('.card')].map(c => [...c.children].filter(k => !['value', 'repeat', 'nogain'].some(x => k.classList.contains(x))).map(k => k.textContent)),
        options: [...z.querySelectorAll('.card.option')].map(c => [inner(c, '.value'), !!c.querySelector('.value.best'), inner(c, '.repeat'), inner(c, '.nogain')]),
        // 選択肢の無い札に付いた、評価値か印の数 (0 のはず)
        stray: ['.value', '.repeat', '.nogain'].reduce((a, k) => a + z.querySelectorAll('.card:not(.option) ' + k).length, 0),
      })),
    })),
    log: document.querySelectorAll('#log li').length,
    logLines: [...document.querySelectorAll('#log li')].map(li => li.textContent),
    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    // 中身が枠の外に出ている札の数 (子の要素の範囲が、札の範囲から 0.5px より多く出ているもの)
    cardOverflow: [...document.querySelectorAll('.card')].filter(c => {
      const r = c.getBoundingClientRect();
      return [...c.children].some(k => outside(k.getBoundingClientRect(), r));
    }).length,
    // 中身が行の外に出ているか、中身どうしが重なっている、選択肢の行の数
    rowOverflow: [...document.querySelectorAll('#choices .choice')].filter(c => {
      const r = c.getBoundingClientRect(), ks = [...c.children].map(k => k.getBoundingClientRect());
      return ks.some((q, i) => outside(q, r) || ks.slice(i + 1).some(p => overlap(p, q)));
    }).length,
    error: document.querySelector('#error').hidden ? '' : document.querySelector('#error').textContent,
  };
};

// ページの中で動かす (画面のプログラムより先): 配信を 1 件ずつ渡して、直後の画面と組にする。撮る場面では __resume が呼ばれるまで続きを渡さない
const install = () => {
  const waiting = [];
  const left = new Set(['mid', 'end', 'next', 'repeat', 'repeat-top', 'repeat-card', 'nogain', 'nogain-top']);
  let target = null;
  window.__pairs = [];
  window.__scenes = null;
  const scenesOf = s => {
    if (target === null && s.moves.length === 0 && !s.over) target = s.game;
    const marked = s.choices.filter(c => c.repeat), open = s.choices.filter(c => !c.repeat);
    const ids = s.view ? s.view.sides.flatMap(d => d.zones.flatMap(z => z.items.filter(it => it.face && it.id >= 0).map(it => it.id))) : [];
    const on = {
      mid: s.game === target && !s.over && s.moves.length >= 8,
      end: s.game === target && s.over,
      next: target !== null && s.game === target + 1 && s.moves.length >= 1,
      repeat: marked.length > 0,
      'repeat-top': marked.length > 0 && Math.max(...marked.map(c => c.value)) > Math.max(...open.map(c => c.value)),
      'repeat-card': ids.some(id => { const cs = s.choices.filter(c => c.desc.item === id); return cs.length === 1 && cs[0].repeat; }),
      nogain: open.some(c => c.noGain),
      'nogain-top': open.some(c => c.noGain) && Math.max(...open.filter(c => c.noGain).map(c => c.value)) > Math.max(...open.filter(c => !c.noGain).map(c => c.value)),
    };
    return [...left].filter(name => on[name]);
  };
  const pump = () => {
    while (window.__scenes === null && waiting.length) {
      const { at, e, fn } = waiting.shift();
      fn(e);
      const s = JSON.parse(e.data);
      window.__pairs.push({ at, s, dom: window.__read() });
      const names = scenesOf(s);
      if (names.length) { names.forEach(n => left.delete(n)); window.__scenes = names; }
    }
  };
  window.__resume = () => { window.__scenes = null; pump(); };
  const Real = window.EventSource;
  window.EventSource = function (url) {
    const es = new Real(url), add = es.addEventListener.bind(es);
    es.addEventListener = (type, fn) => add(type, type !== 'message' ? fn : e => { waiting.push({ at: Date.now(), e, fn }); pump(); });
    return es;
  };
};

(async () => {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1200, height: 900 } });
  const errors = [];
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', e => errors.push(String(e)));
  await page.addInitScript({ content: 'window.__read = ' + readPage + ';\n(' + install + ')();' });
  await page.goto(base + '/');

  const stat = {
    snaps: 0, steps: 0, gaps: 0, shapeBad: 0, moves: 0, moveBad: 0, zoneCounts: 0, zoneCountBad: 0, hiddenItems: 0,
    dom: 0, domItems: 0, domBad: 0, operableMax: 0, overflowMax: 0, cardOverflowMax: 0, rowOverflowMax: 0, restarts: 0,
    logBad: 0, multiNotes: 0, lasting: 0,
    markedSnaps: 0, markedRows: 0, markedCards: 0, markedHigher: 0, unclear: 0, boardAgain: 0,
    gainBad: 0, flatRows: 0, flatCards: 0, riseRows: 0, flatHigher: 0, coreMoves: 0, coreMoveBad: 0,
  };
  // その対戦でこれまでに現れた局面と、最初に受け取った配信からの出来事の行
  let boards = new Set(), expectedLog = [];
  const notes = [];
  const note = m => { if (notes.length < 8) notes.push(m); };
  let prev = null, target = null, result = null, overAt = null, restartMs = null, probes = null, lastDom = null;

  const post = async (path, body) => {
    const r = await fetch(base + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    return r.status;
  };

  const checkSnapshot = s => {
    const bad = m => { stat.shapeBad++; note(m + ' (version ' + s.version + ')'); };
    stat.snaps++;
    if (s.watch !== true || s.seat !== -1) bad('配信に watch: true / seat: -1 が無い');
    if (!s.over && s.choices.length === 0) bad('決着前なのに選択肢が無い');
    if (s.over && s.choices.length !== 0) bad('決着後に選択肢がある');
    for (const c of s.choices) {
      if (typeof c.value !== 'number' || c.value < 0 || c.value > 1) bad('選択肢の評価値が 0〜1 でない');
      if (typeof c.repeat !== 'boolean') bad('選択肢に同一局面の印 repeat (true / false) が無い');
      // 「上がらない」の印
      if (isMove(c.desc.label)) { if (c.noGain) stat.flatRows++; else stat.riseRows++; }
      if (c.noGain !== (isMove(c.desc.label) && c.value <= s.now + 1e-12)) { stat.gainBad++; note('noGain の誤り (version ' + s.version + '): ' + JSON.stringify(c) + ' 今 ' + s.now); }
    }
    if (s.choices.length ? !(typeof s.now === 'number' && s.now >= 0 && s.now <= 1) : s.now !== null) bad('今の局面の評価値 now が 0〜1 でない (選択肢が無い時は null)');
    if (s.choices.length && s.choices.every(c => c.repeat || c.noGain)) bad('PC が選べる選択肢 (印の無いもの) が無い');
    if (s.choices.some(c => c.repeat)) stat.markedSnaps++;
    for (const m of s.moves) if (typeof m.value !== 'number' || m.value < 0 || m.value > 1 || fmt(m.label) === '') bad('手の記録の値か表示名が無い');
    const key = boardKey(s);
    if (boards.has(key)) { stat.boardAgain++; note('同じ局面が 2 度現れた (version ' + s.version + ')'); }
    boards.add(key);
    for (const side of s.view.sides) {
      for (const z of side.zones) {
        stat.hiddenItems += z.items.filter(it => !it.face).length;
        const counter = side.counters.find(c => c.name === z.name);
        if (counter) {
          stat.zoneCounts++;
          if (counter.value !== z.items.length) { stat.zoneCountBad++; note(side.name + ' の ' + z.name + ': 数値 ' + counter.value + ' / 札 ' + z.items.length); }
        }
      }
    }
    if (prev) {
      if (s.game === prev.game) {
        stat.steps++;
        if (s.version !== prev.version + 1) { stat.gaps++; note('版が飛んだ: ' + prev.version + ' → ' + s.version); }
        stat.moves++;
        const m = s.moves[s.moves.length - 1];
        const max = Math.max(...openOf(prev).map(c => c.value));
        const like = c => near(c.value, max) && fmt(c.desc.label) === fmt(m.label);
        if (prev.choices.some(c => c.repeat && c.value > max + 1e-9)) stat.markedHigher++;
        if (prev.choices.some(c => c.noGain && !c.repeat && c.value > max + 1e-9)) stat.flatHigher++;
        if (m && isMove(m.label)) { stat.coreMoves++; if (!(m.value > prev.now)) { stat.coreMoveBad++; note('評価値が上がらないコアの移動が選ばれた: ' + JSON.stringify(m) + ' 今 ' + prev.now); } }
        if (s.moves.length !== prev.moves.length + 1) {
          stat.moveBad++; note('手の数が 1 つ増えていない: ' + prev.moves.length + ' → ' + s.moves.length);
        } else if (m.seat !== prev.actor || !near(m.value, max) || !openOf(prev).some(like) ||
          JSON.stringify(s.moves.slice(0, -1)) !== JSON.stringify(prev.moves)) {
          stat.moveBad++; note('手 ' + s.moves.length + ' が、直前の配信の、印の無い選択肢の最大と違う: ' + JSON.stringify(m));
        } else if (prev.choices.some(c => (c.repeat || c.noGain) && like(c))) stat.unclear++;
      } else if (s.game === prev.game + 1) {
        stat.restarts++;
        if (s.moves.length !== 0) { stat.moveBad++; note('新しい対戦の最初に手の記録が残っている'); }
        if (!prev.over) bad('決着の前に次の対戦が始まった');
      } else {
        bad('対戦の番号が飛んだ: ' + prev.game + ' → ' + s.game);
      }
    }
    prev = s;
  };

  // 画面 d と配信 s を見比べる
  const compareDom = (d, s) => {
    const diffs = [];
    let items = 0;
    const same = (what, got, want) => { items++; if (got !== want) diffs.push(what + ': 画面 ' + JSON.stringify(got) + ' / 配信 ' + JSON.stringify(want)); };
    const sides = s.view.sides;
    const name = i => (i >= 0 && i < sides.length ? sides[i].name : '席 ' + i);
    same('対戦と版', d.game + ' / ' + d.version, s.game + ' / ' + s.version);
    same('body の印', d.cls, 'watch');
    same('題名', d.title, s.view.title + ' (PC 同士の自動進行)');
    same('ウィンドウの題名', d.docTitle, s.view.title + ' (PC 同士の自動進行)');
    same('メッセージ', d.message, fmt(s.view.message));
    same('番の表示', d.turn, s.over
      ? (s.winner < 0 ? '引き分け' : name(s.winner) + ' の勝ち') + '。次の対戦は自動で始まる'
      : name(s.actor) + ' (PC) が選択中…');
    same('選択肢の見出し', d.choicesTitle, s.over ? '選択肢' : '選択肢 (' + name(s.actor) + '、今の局面の評価値 ' + f2(s.now) + ')');
    same('説明に、PC が選ばない選択肢の印の説明がある', d.hint.includes('「同一局面」') && d.hint.includes('「上がらない」'), true);
    same('選択肢の数', d.choices.length, s.choices.length);
    // 最大の印は、PC が選ぶ候補だけで決める
    const open = openOf(s), top = s.choices.length ? f2(Math.max(...open.map(c => c.value))) : null;
    const mark = c => (c.repeat ? '同一局面' : null), flat = c => (c.noGain ? '上がらない' : null);
    const isBest = c => open.includes(c) && f2(c.value) === top;
    s.choices.forEach((c, i) => {
      const got = d.choices[i] || {};
      same('選択肢 ' + i + ' の表示名', got.label, fmt(c.desc.label));
      same('選択肢 ' + i + ' の評価値', got.value, f2(c.value));
      same('選択肢 ' + i + ' の最大の印', got.best, isBest(c));
      same('選択肢 ' + i + ' の同一局面の印', got.repeat, mark(c));
      same('選択肢 ' + i + ' の「上がらない」の印', got.nogain, flat(c));
      if (c.repeat) stat.markedRows++;
    });
    if (s.choices.length === 0) same('選択肢なしの表示', d.none, s.over ? '対戦終了' : '選択肢なし');
    same('手の表の表示', d.movesHidden, false);
    same('手の表の見出し', d.movesTitle, '手ごとの評価値 (対戦 ' + s.game + ')');
    same('手の表の行数', d.moves.length, s.moves.length);
    s.moves.forEach((m, i) => same('手 ' + (i + 1), JSON.stringify(d.moves[i]), JSON.stringify([String(i + 1), name(m.seat), fmt(m.label), f2(m.value)])));
    same('側の数', d.sides.length, sides.length);
    sides.forEach((side, i) => {
      const got = d.sides[i] || { counters: [], zones: [] };
      same('側 ' + i + ' の名前', got.name, side.name + ' (PC)');
      same('側 ' + i + ' の数値', JSON.stringify(got.counters), JSON.stringify(side.counters.map(c => [c.name, String(c.value)])));
      same('側 ' + i + ' の置き場の数', got.zones.length, side.zones.length);
      side.zones.forEach((z, k) => {
        const gz = got.zones[k] || {};
        const what = '側 ' + i + ' ' + z.name;
        same(what + ' の札の数', gz.cards, z.items.length);
        same(what + ' の裏向きの数', gz.backs, z.items.filter(it => !it.face).length);
        const texts = z.items.map(it => (it.face ? [fmt(it.label)].concat(fmt(it.detail) === '' ? [] : [fmt(it.detail)]).concat(it.tags) : []));
        same(what + ' の札の文', JSON.stringify(gz.texts), JSON.stringify(texts));
        if (z.name === '続いている効果') stat.lasting += z.items.length;
        // 選択肢が 1 件だけ対応する表向きの札には、枠の印と、評価値・最大の印・PC が選ばない選択肢の印が出る。ほかの札には出ない
        const only = z.items.filter(it => it.face && it.id >= 0).map(it => s.choices.filter(c => c.desc.item === it.id)).filter(cs => cs.length === 1).map(cs => cs[0]);
        same(what + ' の選べる札', JSON.stringify(gz.options), JSON.stringify(only.map(c => [f2(c.value), isBest(c), mark(c), flat(c)])));
        same(what + ' の選べない札の印', gz.stray, 0);
        stat.markedCards += only.filter(c => c.repeat).length;
        stat.flatCards += only.filter(c => c.noGain).length;
      });
    });
    same('エラーの表示', d.error, s.error ? 'ルールの評価でエラー: ' + s.error : '');
    stat.dom++;
    stat.domItems += items;
    stat.domBad += diffs.length;
    for (const m of diffs) note('画面 (version ' + s.version + '): ' + m);
  };

  // 配信 1 件と、渡した直後の画面を調べる
  const take = ({ at, s, dom }) => {
    if (!s.view) {
      if (prev) { stat.shapeBad++; note('盤面の無い配信 (version ' + s.version + ')'); }
      return;
    }
    if (!prev || prev.game !== s.game) { boards = new Set(); expectedLog = []; }
    checkSnapshot(s);
    compareDom(dom, s);
    const lines = notesOf(s);
    if (lines.length >= 2) stat.multiNotes++;
    expectedLog.push(...lines);
    if (JSON.stringify(dom.logLines) !== JSON.stringify(expectedLog)) {
      stat.logBad++;
      note('経過欄: 画面 ' + dom.logLines.length + ' 行 / 配信の出来事 ' + expectedLog.length + ' 行 (version ' + s.version + ')');
    }
    for (const k of ['operable', 'overflow', 'cardOverflow', 'rowOverflow']) if (dom[k] > stat[k + 'Max']) stat[k + 'Max'] = dom[k];
    if (target === null && s.moves.length === 0 && !s.over) target = s.game;
    if (s.game === target && s.over) {
      result = { game: s.game, moves: s.moves.length, winner: s.winner, log: dom.log };
      overAt = at;
    }
    if (result && restartMs === null && s.game === target + 1) restartMs = at - overAt;
    lastDom = dom;
  };

  // 撮った場面 → その時の画面の内容
  const shots = {};
  const marks = ['repeat', 'repeat-top', 'repeat-card', 'nogain', 'nogain-top'];
  const deadline = Date.now() + 300000;
  let nextAt = null;
  while (Date.now() < deadline) {
    const r = await page.evaluate(() => ({ pairs: window.__pairs.splice(0), scenes: window.__scenes }));
    r.pairs.forEach(take);
    if (r.scenes) {
      const file = n => out + '/watch-' + n + '.png';
      await page.screenshot({ path: file(r.scenes[0]), fullPage: true });
      r.scenes.forEach((n, i) => { if (i > 0) fs.copyFileSync(file(r.scenes[0]), file(n)); shots[n] = lastDom; });
      await page.evaluate(() => window.__resume());
    }
    if (!probes && target !== null && prev.moves.length >= 1) {
      probes = {
        newGame: await post('/api/game/new', {}),
        choose: await post('/api/game/choose', { version: prev.version, index: 0 }),
        ruleInitial: await post('/api/rule/initial', { seed: 1 }),
      };
    }
    if (shots.next && nextAt === null) nextAt = Date.now();
    if (nextAt !== null && (marks.every(n => shots[n]) || Date.now() - nextAt > 40000)) break;
    if (!r.scenes && r.pairs.length === 0) await page.waitForTimeout(40);
  }

  const brief = d => d && ({
    title: d.title, docTitle: d.docTitle, message: d.message, turn: d.turn, choicesTitle: d.choicesTitle,
    choices: d.choices.map(c => c.label + ' = ' + c.value + (c.best ? ' *' : '') + (c.repeat ? ' [' + c.repeat + ']' : '') + (c.nogain ? ' [' + c.nogain + ']' : '')), movesTitle: d.movesTitle,
    moves: d.moves.length, lastMove: d.moves[d.moves.length - 1], hint: d.hint, log: d.log,
    sides: d.sides.map(s => s.name + ' ' + s.counters.map(c => c.join(' ')).join(' / ') + ' | ' + s.zones.map(z => z.name + ' ' + z.cards + ' 枚 (裏 ' + z.backs + ')').join(' / ')),
  });
  for (const n of ['mid', 'end', 'next', ...marks]) console.log(n.toUpperCase() + ' ' + JSON.stringify(brief(shots[n]) || null));
  const yes = n => (shots[n] ? 'あり' : 'なし');
  console.log('RESULT ' + JSON.stringify(result));
  console.log('CHECK 配信: ' + stat.snaps + ' 件、版の進み ' + (stat.steps - stat.gaps) + ' / ' + stat.steps + ' 件が 1 つずつ、形の誤り ' + stat.shapeBad);
  console.log('CHECK 手の記録 (選ぶ番だった席の、印の無い選択肢の中で評価値が最大のもの): ' + (stat.moves - Math.min(stat.moves, stat.moveBad)) + ' / ' + stat.moves + ' 件一致、誤り ' + stat.moveBad);
  console.log('CHECK 同一局面の印: ' + stat.markedSnaps + ' 版にあり、画面で見比べた印は選択肢の行 ' + stat.markedRows + ' 件・札の上 ' + stat.markedCards + ' 件。印の付いた選択肢の評価値が全体で最大だったのに選ばれなかった手 ' +
    stat.markedHigher + ' 回、印のある選択肢と表示名も評価値も同じで見分けられない手 ' + stat.unclear + ' 回');
  console.log('CHECK 「上がらない」の印: 誤り ' + stat.gainBad + ' 件 (コアの移動・交換のうち、上がらないもの ' + stat.flatRows + ' 件、上がるもの ' + stat.riseRows + ' 件)。札の上に出た印 ' + stat.flatCards +
    ' 件。評価値が候補より大きいのに選ばれなかった手 ' + stat.flatHigher + ' 回');
  console.log('CHECK 選ばれたコアの移動・交換: ' + stat.coreMoves + ' 回、うち評価値が今の局面より上がらないもの ' + stat.coreMoveBad + ' 回');
  console.log('CHECK 同じ局面が 2 度現れた回数 (1 対戦の中): ' + stat.boardAgain + ' / ' + stat.snaps + ' 版');
  console.log('CHECK 印の場面のスクリーンショット: 初めての印 ' + yes('repeat') + '、評価値が全体で最大 ' + yes('repeat-top') + '、札の上 ' + yes('repeat-card') + '、上がらない ' + yes('nogain') + '、上がらないものが候補より大きい ' + yes('nogain-top'));
  console.log('CHECK 置き場と同じ名前の数値 = 札の数: ' + (stat.zoneCounts - stat.zoneCountBad) + ' / ' + stat.zoneCounts + ' 件一致、配信の裏向きの札 ' + stat.hiddenItems + ' 枚');
  console.log('CHECK 画面=配信: ' + stat.dom + ' / ' + stat.snaps + ' 版で ' + (stat.domItems - stat.domBad) + ' / ' + stat.domItems + ' 件一致');
  console.log('CHECK 経過欄=配信の出来事: ' + (stat.dom - stat.logBad) + ' / ' + stat.dom + ' 版一致 (決着時 ' + (result ? result.log : 0) + ' 行。出来事が 2 つ以上あった手 ' + stat.multiNotes + ' 回)');
  console.log('CHECK 札の文 (名前・内容・印) も「画面=配信」に含む。「続いている効果」の札を見比べた数: ' + stat.lasting);
  console.log('CHECK 操作できる部品 (最大): ' + stat.operableMax + '、横のはみ出し (最大): ' + stat.overflowMax + '、中身が枠の外に出た札 (最大): ' + stat.cardOverflowMax +
    '、中身が外に出たか重なった選択肢の行 (最大): ' + stat.rowOverflowMax);
  console.log('CHECK 操作の要求: ' + JSON.stringify(probes) + ' (期待 newGame 409 / choose 409 / ruleInitial 200)');
  console.log('CHECK 次の対戦の自動開始: ' + (restartMs === null ? 'なし' : '決着から ' + restartMs + ' ms 後') + ' (見た対戦の切り替わり ' + stat.restarts + ' 回)');
  if (notes.length) console.log('NOTES ' + JSON.stringify(notes, null, 1));
  console.log('ERRORS ' + JSON.stringify(errors));
  await browser.close();
  console.log('CLOSED');
  // 満たしていない条件を並べ、1 つでもあれば終了コード 1
  const need = [
    [result && result.moves > 0 && shots.end, '1 対戦を決着まで見ていない'],
    [restartMs !== null && shots.next, '次の対戦が始まるのを見ていない'],
    [stat.gaps === 0 && stat.shapeBad === 0, '配信の版か形の誤り'],
    [stat.moveBad === 0, '手の記録の誤り'],
    [stat.gainBad === 0 && stat.coreMoveBad === 0, '「上がらない」の印か、選ばれたコアの移動の誤り'],
    [stat.flatRows > 0 && stat.riseRows > 0, '上がらないコアの移動か、上がるコアの移動を、1 つも調べていない'],
    [stat.boardAgain === 0, '同じ局面が 2 度現れた'],
    [stat.zoneCountBad === 0, '置き場の数値と札の数の違い'],
    [stat.dom > 0 && stat.domBad === 0, '画面と配信の違い'],
    [stat.logBad === 0, '経過欄と配信の違い'],
    [stat.operableMax === 0, '操作できる部品がある'],
    [stat.overflowMax <= 0 && stat.cardOverflowMax === 0 && stat.rowOverflowMax === 0, 'はみ出しか重なり'],
    [probes && probes.newGame === 409 && probes.choose === 409 && probes.ruleInitial === 200, '操作の要求への応答が期待と違う'],
    [errors.length === 0, '画面のエラー'],
  ];
  const failed = need.filter(([ok]) => !ok).map(([, what]) => what);
  console.log(failed.length ? 'NG ' + failed.join(' / ') : 'OK');
  if (failed.length) process.exit(1);
})().catch(e => { console.log('FAIL ' + e); process.exit(1); });
