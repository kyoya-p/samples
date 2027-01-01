// 🤖 AI 生成: 画面の動作確認 (1 対戦を最後まで操作し、表示内容・評価値の表示・エラーの有無を出力)
// 使い方: node ui-check.cjs <playwright-core の場所> <スクリーンショットの出力先> [<URL。省略時 http://127.0.0.1:8120>]
//   (server.exe serve --rules … で、人と PC の対戦サーバーを起動した状態で。手順は ../SKILL.md)
// 押すもの: 「上がらない」の印の付いた選択肢と、同一局面の印の付いた選択肢を、出た時に 1 回ずつ押す (人は選べることの確認)。ほかは札か、先頭の選択肢
// 終了コード: 評価値・最大の値の色付け・2 種類の印が配信と違う、画面のエラー、決着しない、のどれかがあれば 1
const { chromium } = require(process.argv[2]);
(async () => {
  const out = process.argv[3];
  const base = (process.argv[4] || 'http://127.0.0.1:8120').replace(/\/+$/, '');
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  const errors = [];
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', e => errors.push(String(e)));
  await page.goto(base + '/');
  await page.waitForSelector('#board .side');
  await page.click('#new');
  await page.waitForTimeout(600);
  await page.screenshot({ path: out + '/ui-start.png', fullPage: true });
  const info = () => page.evaluate(() => ({
    title: document.querySelector('#title').textContent,
    message: document.querySelector('#message').textContent,
    turn: document.querySelector('#turn').textContent,
    conn: document.querySelector('#conn').textContent,
    sides: [...document.querySelectorAll('#board .side')].map(s => ({
      name: s.querySelector('.side-name').textContent,
      counters: [...s.querySelectorAll('.counter')].map(c => c.textContent),
      zones: [...s.querySelectorAll('.zone')].map(z => ({
        name: z.querySelector('.zone-name').textContent,
        cards: z.querySelectorAll('.card').length,
        backs: z.querySelectorAll('.card.back').length,
        clickable: z.querySelectorAll('button.card').length,
        texts: [...z.querySelectorAll('.card:not(.back)')].slice(0, 3).map(c => c.textContent),
      })),
    })),
    choices: [...document.querySelectorAll('#choices button')].map(b => b.querySelector('.choice-label').textContent + ' = ' + (b.querySelector('.value') ? b.querySelector('.value').textContent : '(値なし)')),
    best: document.querySelectorAll('#choices .value.best').length,
    cardValues: [...document.querySelectorAll('button.card .value')].map(v => v.textContent),
    hint: (document.querySelector('.hint') || {}).textContent,
    log: document.querySelectorAll('#log li').length,
    error: document.querySelector('#error').hidden ? '' : document.querySelector('#error').textContent,
  }));
  // 画面の評価値が、サーバーが配信した値 (小数 2 桁に丸めたもの) と同じかを調べる
  const dataCheck = async label => {
    const r = await page.evaluate(() => new Promise((res, rej) => {
      const es = new EventSource('/api/events');
      es.onmessage = e => {
        es.close();
        const snap = JSON.parse(e.data);
        const f = v => { const h = Math.round(v * 100); return Math.floor(h / 100) + '.' + String(h % 100).padStart(2, '0'); };
        const want = snap.choices.map(c => f(c.value));
        const shown = [...document.querySelectorAll('#choices button')].map(b => b.querySelector('.value') ? b.querySelector('.value').textContent : null);
        // PC が選ぶ候補 (サーバーの bestIndex と同じ): 印の無いもの。無ければ、同一局面でないもの
        const open = snap.choices.map((c, i) => i).filter(i => !snap.choices[i].repeat), rising = open.filter(i => !snap.choices[i].noGain);
        const pool = rising.length ? rising : open, top = want.filter((w, i) => pool.includes(i)).sort().pop();
        const buttons = [...document.querySelectorAll('#choices button')];
        res({
          choices: want.length, same: want.filter((w, i) => w === shown[i]).length,
          bestShown: [...document.querySelectorAll('#choices button')].map(b => !!b.querySelector('.value.best')).join(','),
          bestWant: want.map((w, i) => pool.includes(i) && w === top).join(','),
          nogainShown: buttons.map(b => !!b.querySelector('.nogain')).join(','),
          nogainWant: snap.choices.map(c => c.noGain === true).join(','),
          repeatShown: [...document.querySelectorAll('#choices button')].map(b => !!b.querySelector('.repeat')).join(','),
          repeatWant: snap.choices.map(c => c.repeat === true).join(','),
          raw: snap.choices.map(c => c.value).slice(0, 3),
        });
      };
      setTimeout(() => rej('timeout'), 5000);
    }));
    data.checks++; data.choices += r.choices; data.same += r.same; if (r.bestShown !== r.bestWant) data.bestDiffer++;
    data.repeats += r.repeatWant.split(',').filter(x => x === 'true').length; if (r.repeatShown !== r.repeatWant) data.repeatDiffer++;
    data.nogains += r.nogainWant.split(',').filter(x => x === 'true').length; if (r.nogainShown !== r.nogainWant) data.nogainDiffer++;
    if (label) console.log('DATA ' + label + ' ' + JSON.stringify(r));
  };
  const data = { checks: 0, choices: 0, same: 0, bestDiffer: 0, repeats: 0, repeatDiffer: 0, repeatClicks: 0, nogains: 0, nogainDiffer: 0, nogainClicks: 0 };
  console.log('START ' + JSON.stringify(await info()));
  let moves = 0, cardClicks = 0, midShot = false;
  const stat = { buttons: 0, values: 0, bad: 0 };
  const deadline = Date.now() + 240000;
  const done = t => /勝ち|引き分け/.test(t);
  while (Date.now() < deadline) {
    const turn = await page.textContent('#turn');
    if (done(turn)) break;
    if (turn === 'あなたの番') {
      const before = await page.evaluate(() => document.querySelectorAll('#log li').length);
      const vs = await page.evaluate(() => ({ n: document.querySelectorAll('#choices button').length, v: [...document.querySelectorAll('#choices button .value')].map(x => x.textContent) }));
      stat.buttons += vs.n; stat.values += vs.v.length; stat.bad += vs.v.filter(x => !/^[01]\.\d\d$/.test(x)).length;
      if (moves === 0 || moves === 9) {
        const i = await info();
        console.log('MYTURN moves=' + moves + ' choices=' + JSON.stringify(i.choices) + ' best=' + i.best + ' cardValues=' + JSON.stringify(i.cardValues));
      }
      await dataCheck(moves === 0 ? 'first' : '');
      const card = await page.$('button.card');
      const marked = data.repeatClicks === 0 ? await page.$('#choices button:has(.repeat)') : null;
      const flat = data.nogainClicks === 0 ? await page.$('#choices button:has(.nogain)') : null;
      if (flat) { await flat.click(); data.nogainClicks++; } else if (marked) { await marked.click(); data.repeatClicks++; } else if (card && moves % 3 === 0) { await card.click(); cardClicks++; } else { await page.click('#choices button'); }
      moves++;
      await page.waitForFunction(
        n => document.querySelectorAll('#log li').length > n || /勝ち|引き分け/.test(document.querySelector('#turn').textContent),
        before, { timeout: 15000 });
      if (!midShot && moves >= 8) {
        await page.screenshot({ path: out + '/ui-mid.png', fullPage: true });
        midShot = true;
        console.log('MID ' + JSON.stringify(await info()));

      }
    } else {
      await page.waitForTimeout(100);
    }
  }
  await page.screenshot({ path: out + '/ui-end.png', fullPage: true });
  console.log('VALUES ' + JSON.stringify(stat) + ' DATASUM ' + JSON.stringify(data));
  console.log('END moves=' + moves + ' cardClicks=' + cardClicks + ' ' + JSON.stringify(await info()));
  await page.click('#new');
  await page.waitForFunction(() => !/勝ち|引き分け/.test(document.querySelector('#turn').textContent), null, { timeout: 5000 });
  const again = await info();
  console.log('NEWGAME turn=' + again.turn + ' log=' + again.log);
  console.log('ERRORS ' + JSON.stringify(errors));
  await browser.close();
  console.log('CLOSED');
  const ng = data.same !== data.choices || data.bestDiffer || data.repeatDiffer || data.nogainDiffer || errors.length || Date.now() >= deadline;
  console.log(ng ? 'NG' : 'OK');
  if (ng) process.exit(1);
})().catch(e => { console.log('FAIL ' + e); process.exit(1); });
