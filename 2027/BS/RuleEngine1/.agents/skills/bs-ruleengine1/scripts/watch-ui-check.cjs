// 🤖 AI 生成: PC 同士の自動進行の表示の確認 (1 対戦を最初から最後まで見て、次の対戦が自動で始まるところまで)
// 使い方: node watch-ui-check.cjs <playwright-core の場所> <URL> <スクリーンショットの出力先>
//   (server.exe serve --mode watch … で起動した状態で。手順は ../SKILL.md)
// 調べること:
//   配信     版が 1 つずつ進む / 1 版ごとに手が 1 つ増える / 増えた手は、直前の配信で選ぶ番だった席の、評価値が最大の選択肢 /
//            決着の後に次の対戦が自動で始まる / 置き場と同じ名前の数値 (手札など) が、その置き場の札の数と同じ
//   画面     配信と同じ内容 (選択肢と評価値、手ごとの評価値の表、番の表示、盤面の札の数) / 操作できる部品が無い / 横にはみ出さない /
//            札の中身 (名前・内容・印・評価値) が札の枠からはみ出さない /
//            経過欄の行が、その対戦の配信の出来事 (view.notes。無いルールでは view.note) を起きた順に並べたものと同じ
//   サーバー 操作の要求 (POST /api/game/new と /api/game/choose) を 409 で断る
// スクリーンショット: watch-mid.png (8 手目。それより短い対戦では撮らない) / watch-end.png (決着) / watch-next.png (次の対戦の 1 手目)
// 終了コード: 食い違い・エラーがあれば 1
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
// 配信 1 件ぶんの経過欄の行 (web/src/main.kt と同じ決め方: notes があればその全部、無ければ note の 1 行)
const notesOf = s => {
  if (!s.view) return [];
  const all = (s.view.notes || []).map(fmt).filter(x => x !== '');
  return all.length ? all : [fmt(s.view.note)].filter(x => x !== '');
};

const readPage = () => {
  const b = document.body;
  const text = sel => { const e = document.querySelector(sel); return e ? e.textContent : null; };
  return {
    fresh: window.__queue.splice(0),
    last: window.__last,
    dom: {
      game: Number(b.getAttribute('data-game')), version: Number(b.getAttribute('data-version')), cls: b.className,
      title: text('#title'), docTitle: document.title, message: text('#message'), turn: text('#turn'),
      choicesTitle: text('#choices-title'), hint: text('#hint'),
      choices: [...document.querySelectorAll('#choices .choice')].map(c => ({
        label: c.querySelector('.choice-label').textContent,
        value: c.querySelector('.value') ? c.querySelector('.value').textContent : null,
        best: !!c.querySelector('.value.best'),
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
          // 札ごとの文 (名前、内容、印)。評価値は options で比べる
          texts: [...z.querySelectorAll('.card')].map(c => [...c.children].filter(k => !k.classList.contains('value')).map(k => k.textContent)),
          options: [...z.querySelectorAll('.card.option')].map(c => c.querySelector('.value') ? c.querySelector('.value').textContent : null),
        })),
      })),
      log: document.querySelectorAll('#log li').length,
      logLines: [...document.querySelectorAll('#log li')].map(li => li.textContent),
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      // 中身が枠の外に出ている札の数 (子の要素の範囲が、札の範囲から 0.5px より多く出ているもの)
      cardOverflow: [...document.querySelectorAll('.card')].filter(c => {
        const r = c.getBoundingClientRect();
        return [...c.children].some(k => {
          const q = k.getBoundingClientRect();
          return q.top < r.top - 0.5 || q.bottom > r.bottom + 0.5 || q.left < r.left - 0.5 || q.right > r.right + 0.5;
        });
      }).length,
      error: document.querySelector('#error').hidden ? '' : document.querySelector('#error').textContent,
    },
  };
};

(async () => {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1200, height: 900 } });
  const errors = [];
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', e => errors.push(String(e)));
  await page.goto(base + '/');
  await page.waitForSelector('#board .side');
  // 画面とは別に、同じ配信を受け取って控える
  await page.evaluate(() => {
    window.__queue = [];
    window.__last = null;
    const es = new EventSource('/api/events');
    es.onmessage = e => { const s = JSON.parse(e.data); window.__queue.push(s); window.__last = s; };
  });

  const stat = {
    snaps: 0, steps: 0, gaps: 0, shapeBad: 0, moves: 0, moveBad: 0, zoneCounts: 0, zoneCountBad: 0, hiddenItems: 0,
    dom: 0, domItems: 0, domBad: 0, domSkipped: 0, operableMax: 0, overflowMax: 0, cardOverflowMax: 0, restarts: 0,
    logChecks: 0, logBad: 0, multiNotes: 0, lasting: 0,
  };
  // 見ている対戦 (target) の、最初の配信からの出来事の行
  const expectedLog = [];
  const notes = [];
  const note = m => { if (notes.length < 8) notes.push(m); };
  let prev = null, target = null, result = null, overAt = null, restartMs = null, probes = null;
  let midShot = false, endShot = false, mid = null, end = null, next = null;

  const post = async (path, body) => {
    const r = await fetch(base + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    return r.status;
  };

  const checkSnapshot = s => {
    stat.snaps++;
    if (s.watch !== true || s.seat !== -1) { stat.shapeBad++; note('配信に watch: true / seat: -1 が無い (version ' + s.version + ')'); }
    if (!s.over && s.choices.length === 0) { stat.shapeBad++; note('決着前なのに選択肢が無い (version ' + s.version + ')'); }
    if (s.over && s.choices.length !== 0) { stat.shapeBad++; note('決着後に選択肢がある (version ' + s.version + ')'); }
    for (const c of s.choices) if (typeof c.value !== 'number' || c.value < 0 || c.value > 1) { stat.shapeBad++; note('選択肢の評価値が 0〜1 でない'); }
    for (const m of s.moves) if (typeof m.value !== 'number' || m.value < 0 || m.value > 1 || fmt(m.label) === '') { stat.shapeBad++; note('手の記録の値か表示名が無い'); }
    for (const side of (s.view ? s.view.sides : [])) {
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
        if (s.moves.length !== prev.moves.length + 1) {
          stat.moveBad++; note('手の数が 1 つ増えていない: ' + prev.moves.length + ' → ' + s.moves.length);
        } else {
          stat.moves++;
          const m = s.moves[s.moves.length - 1];
          const max = Math.max(...prev.choices.map(c => c.value));
          const ok = m.seat === prev.actor && near(m.value, max) &&
            prev.choices.some(c => near(c.value, max) && fmt(c.desc.label) === fmt(m.label)) &&
            JSON.stringify(s.moves.slice(0, -1)) === JSON.stringify(prev.moves);
          if (!ok) { stat.moveBad++; note('手 ' + s.moves.length + ' が、直前の配信の最大の選択肢と違う: ' + JSON.stringify(m)); }
        }
      } else if (s.game === prev.game + 1) {
        stat.restarts++;
        if (s.moves.length !== 0) { stat.moveBad++; note('新しい対戦の最初に手の記録が残っている'); }
        if (!prev.over) { stat.shapeBad++; note('決着の前に次の対戦が始まった'); }
      } else {
        stat.shapeBad++; note('対戦の番号が飛んだ: ' + prev.game + ' → ' + s.game);
      }
    }
    prev = s;
  };

  // 画面と配信 s を見比べる。食い違いの説明の一覧を返す
  const compareDom = (d, s) => {
    const diffs = [];
    let items = 0;
    const same = (what, got, want) => { items++; if (got !== want) diffs.push(what + ': 画面 ' + JSON.stringify(got) + ' / 配信 ' + JSON.stringify(want)); };
    const sides = s.view.sides;
    const name = i => (i >= 0 && i < sides.length ? sides[i].name : '席 ' + i);
    same('body の印', d.cls, 'watch');
    same('題名', d.title, s.view.title + ' (PC 同士の自動進行)');
    same('ウィンドウの題名', d.docTitle, s.view.title + ' (PC 同士の自動進行)');
    same('メッセージ', d.message, fmt(s.view.message));
    same('番の表示', d.turn, s.over
      ? (s.winner < 0 ? '引き分け' : name(s.winner) + ' の勝ち') + '。次の対戦は自動で始まる'
      : name(s.actor) + ' (PC) が選択中…');
    same('選択肢の見出し', d.choicesTitle, s.over ? '選択肢' : '選択肢 (' + name(s.actor) + ')');
    same('選択肢の数', d.choices.length, s.choices.length);
    const top = s.choices.length ? f2(Math.max(...s.choices.map(c => c.value))) : null;
    s.choices.forEach((c, i) => {
      const got = d.choices[i] || {};
      same('選択肢 ' + i + ' の表示名', got.label, fmt(c.desc.label));
      same('選択肢 ' + i + ' の評価値', got.value, f2(c.value));
      same('選択肢 ' + i + ' の最大の印', got.best, f2(c.value) === top);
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
        same('側 ' + i + ' ' + z.name + ' の札の数', gz.cards, z.items.length);
        same('側 ' + i + ' ' + z.name + ' の裏向きの数', gz.backs, z.items.filter(it => !it.face).length);
        const texts = z.items.map(it => (it.face ? [fmt(it.label)].concat(fmt(it.detail) === '' ? [] : [fmt(it.detail)]).concat(it.tags) : []));
        same('側 ' + i + ' ' + z.name + ' の札の文', JSON.stringify(gz.texts), JSON.stringify(texts));
        if (z.name === '続いている効果') stat.lasting += z.items.length;
        // 選択肢が 1 件だけ対応する表向きの札には、印と評価値が出る
        const want = z.items.filter(it => it.face && it.id >= 0).map(it => s.choices.filter(c => c.desc.item === it.id))
          .filter(cs => cs.length === 1).map(cs => f2(cs[0].value));
        same('側 ' + i + ' ' + z.name + ' の選べる札', JSON.stringify(gz.options), JSON.stringify(want));
      });
    });
    same('エラーの表示', d.error, s.error ? 'ルールの評価でエラー: ' + s.error : '');
    stat.dom++;
    stat.domItems += items;
    stat.domBad += diffs.length;
    for (const m of diffs) note('画面: ' + m);
  };

  const deadline = Date.now() + 300000;
  let done = false;
  while (Date.now() < deadline && !done) {
    const r = await page.evaluate(readPage);
    for (const s of r.fresh) {
      checkSnapshot(s);
      if (target === null && s.moves.length === 0 && !s.over) target = s.game;
      if (target !== null && s.game === target) {
        const lines = notesOf(s);
        if (lines.length >= 2) stat.multiNotes++;
        expectedLog.push(...lines);
      }
      if (target !== null && s.game === target && s.over && !result) {
        result = { game: s.game, moves: s.moves.length, winner: s.winner, log: 0 };
        overAt = Date.now();
      }
      if (result && s.game === target + 1 && restartMs === null) restartMs = Date.now() - overAt;
    }
    const d = r.dom;
    if (d.operable > stat.operableMax) stat.operableMax = d.operable;
    if (d.overflow > stat.overflowMax) stat.overflowMax = d.overflow;
    if (d.cardOverflow > stat.cardOverflowMax) stat.cardOverflowMax = d.cardOverflow;
    const inSync = r.last && d.version === r.last.version && d.game === r.last.game;
    if (inSync) compareDom(d, r.last); else stat.domSkipped++;
    if (inSync && target !== null && r.last.game === target) {
      stat.logChecks++;
      if (JSON.stringify(d.logLines) !== JSON.stringify(expectedLog)) {
        stat.logBad++;
        note('経過欄: 画面 ' + d.logLines.length + ' 行 / 配信の出来事 ' + expectedLog.length + ' 行 (version ' + r.last.version + ')');
      }
      if (!probes && r.last.moves.length >= 1 && !r.last.over) {
        probes = {
          newGame: await post('/api/game/new', {}),
          choose: await post('/api/game/choose', { version: r.last.version, index: 0 }),
          ruleInitial: await post('/api/rule/initial', { seed: 1 }),
        };
      }
      if (!midShot && r.last.moves.length >= 8) {
        await page.screenshot({ path: out + '/watch-mid.png', fullPage: true });
        midShot = true;
        mid = d;
      }
      if (!endShot && r.last.over) {
        await page.screenshot({ path: out + '/watch-end.png', fullPage: true });
        endShot = true;
        end = d;
        result.log = d.log;
      }
    }
    if (inSync && restartMs !== null && r.last.game === target + 1 && r.last.moves.length >= 1) {
      await page.screenshot({ path: out + '/watch-next.png', fullPage: true });
      next = d;
      done = true;
    }
    if (!done) await page.waitForTimeout(40);
  }

  const brief = d => d && ({
    title: d.title, docTitle: d.docTitle, message: d.message, turn: d.turn, choicesTitle: d.choicesTitle,
    choices: d.choices.map(c => c.label + ' = ' + c.value + (c.best ? ' *' : '')), movesTitle: d.movesTitle,
    moves: d.moves.length, lastMove: d.moves[d.moves.length - 1], hint: d.hint, log: d.log,
    sides: d.sides.map(s => s.name + ' ' + s.counters.map(c => c.join(' ')).join(' / ') + ' | ' + s.zones.map(z => z.name + ' ' + z.cards + ' 枚 (裏 ' + z.backs + ')').join(' / ')),
  });
  console.log('MID ' + JSON.stringify(brief(mid)));
  console.log('END ' + JSON.stringify(brief(end)));
  console.log('NEXT ' + JSON.stringify(brief(next)));
  console.log('RESULT ' + JSON.stringify(result));
  console.log('CHECK 配信: ' + stat.snaps + ' 件、版の進み ' + (stat.steps - stat.gaps) + ' / ' + stat.steps + ' 件が 1 つずつ、形の誤り ' + stat.shapeBad);
  console.log('CHECK 手の記録 (選ぶ番だった席の、評価値が最大の選択肢): ' + (stat.moves - (stat.moveBad > stat.moves ? stat.moves : stat.moveBad)) + ' / ' + stat.moves + ' 件一致、誤り ' + stat.moveBad);
  console.log('CHECK 置き場と同じ名前の数値 = 札の数: ' + (stat.zoneCounts - stat.zoneCountBad) + ' / ' + stat.zoneCounts + ' 件一致、配信の裏向きの札 ' + stat.hiddenItems + ' 枚');
  console.log('CHECK 画面=配信: ' + stat.dom + ' 回 ' + (stat.domItems - stat.domBad) + ' / ' + stat.domItems + ' 件一致 (配信と画面の版が違って見送り ' + stat.domSkipped + ' 回)');
  console.log('CHECK 経過欄=配信の出来事: ' + (stat.logChecks - stat.logBad) + ' / ' + stat.logChecks + ' 回一致 (決着時 ' + expectedLog.length + ' 行。出来事が 2 つ以上あった手 ' + stat.multiNotes + ' 回)');
  console.log('CHECK 札の文 (名前・内容・印) も「画面=配信」に含む。「続いている効果」の札を見比べた数: ' + stat.lasting);
  console.log('CHECK 操作できる部品 (最大): ' + stat.operableMax + '、横のはみ出し (最大): ' + stat.overflowMax + '、中身が枠の外に出た札 (最大): ' + stat.cardOverflowMax);
  console.log('CHECK 操作の要求: ' + JSON.stringify(probes) + ' (期待 newGame 409 / choose 409 / ruleInitial 200)');
  console.log('CHECK 次の対戦の自動開始: ' + (restartMs === null ? 'なし' : '決着から ' + restartMs + ' ms 後') + ' (見た対戦の切り替わり ' + stat.restarts + ' 回)');
  if (notes.length) console.log('NOTES ' + JSON.stringify(notes, null, 1));
  console.log('ERRORS ' + JSON.stringify(errors));
  await browser.close();
  console.log('CLOSED');
  const ok = result && result.moves > 0 && restartMs !== null && stat.gaps === 0 && stat.shapeBad === 0 && stat.moveBad === 0 &&
    stat.zoneCountBad === 0 && stat.dom > 0 && stat.domBad === 0 && stat.operableMax === 0 && stat.overflowMax <= 0 && stat.cardOverflowMax === 0 &&
    stat.logChecks > 0 && stat.logBad === 0 &&
    probes && probes.newGame === 409 && probes.choose === 409 && probes.ruleInitial === 200 && endShot && errors.length === 0;
  if (!ok) process.exit(1);
})().catch(e => { console.log('FAIL ' + e); process.exit(1); });
