// 🤖 AI 生成: デッキ検討ページの確認 (画面の表示を、サーバーの応答・カードリスト・deck コマンドの出力・公式ページと比べる)
// 使い方: node deck-ui-check.cjs <playwright-core の場所> <URL 例 http://127.0.0.1:8121> <スクリーンショットの出力先>
//           <samples/cardlist.md> [<server.exe deck の出力を保存したファイル>] [<公式ページの保存先>]
//   公式ページの保存先: <カード番号>\page.html (cardgen.ps1 の -DetailDir と同じ形)。手順は ../SKILL.md
const fs = require('fs');
const path = require('path');
const { chromium } = require(process.argv[2]);
const [baseArg, out, listPath, cliPath, pagesDir] = process.argv.slice(3);
const base = baseArg && baseArg.replace(/\/+$/, '');

const diffs = [];
const tally = {};
function same(group, what, a, b) {
  const t = tally[group] || (tally[group] = { n: 0, same: 0 });
  t.n++;
  if (JSON.stringify(a) === JSON.stringify(b)) t.same++;
  else diffs.push(group + ' ' + what + ': ' + JSON.stringify(a) + ' / ' + JSON.stringify(b));
}

// Markdown の表の 1 行をセルに分ける
const cellsOf = line => line.split('|').slice(1, -1).map(x => x.trim());

// samples/cardlist.md の 2 つの表 (スピリット / マジック) を読む
function readCardList(file) {
  const rows = [];
  let type = '', head = null;
  for (const line of fs.readFileSync(file, 'utf8').split(/\r?\n/)) {
    const h = line.match(/^## (\S+) \((\d+) 枚\)/);
    if (h) { type = h[1]; head = null; continue; }
    if (!line.startsWith('|')) { head = null; continue; }
    const c = cellsOf(line);
    if (!head) { head = c; continue; }
    if (/^-+:?$/.test(c[0])) continue;
    const get = name => { const i = head.findIndex(x => x.startsWith(name)); return i < 0 ? null : c[i]; };
    const bp = get('BP');
    rows.push({
      type, cost: get('コスト'), name: get('カード名'), number: get('カード番号'), color: get('色'), copies: get('枚数'),
      levels: bp === null ? [] : [...bp.matchAll(/(\d+) \(コア (\d+)\)/g)].map(m => [m[1], m[2]]),
    });
  }
  return rows;
}

// server.exe deck の出力 (Markdown) を、見出しごとの表にする
function readCli(file) {
  const tables = {};
  let title = null;
  for (const line of fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '').split(/\r?\n/)) {
    const h = line.match(/^## (.+)$/);
    if (h) { title = h[1]; tables[title] = []; continue; }
    if (title && line.startsWith('|') && !/^\|-/.test(line)) tables[title].push(cellsOf(line));
  }
  return tables;
}

// 公式ページの HTML から文字を取り出す (cardgen.ps1 の Plain と同じ扱い)
function plain(html) {
  let x = html.replace(/<img[^>]*ico_soulcore\.png[^>]*>/g, '（ソウルコア）').replace(/<[^>]+>/g, '');
  x = x.replace(/&#(\d+);/g, (_, n) => String.fromCodePoint(Number(n))).replace(/&#x([0-9a-fA-F]+);/g, (_, n) => String.fromCodePoint(parseInt(n, 16)))
    .replace(/&nbsp;/g, ' ').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
  return x.replace(/\s+/g, ' ').trim();
}
function field(html, term) {
  const i = html.indexOf('<dt class="detailColListTerm">' + term + '</dt>');
  if (i < 0) throw new Error('項目なし: ' + term);
  return html.substring(i, html.indexOf('</dl>', i));
}
function readOfficial(dir, number) {
  const h = fs.readFileSync(path.join(dir, number, 'page.html'), 'utf8');
  const orNone = l => (l.length ? l.join('・') : 'なし');
  const family = plain(field(h, '系統').replace(/^.*?<\/dt>/s, ''));
  const levels = [...field(h, 'BP/コア').matchAll(/<div class="bpCoreItem[^"]*">(.*?)<\/div>/gs)].map(m => {
    const lv = m[1].match(/alt="LV(\d+)"/)[1];
    const bp = plain(m[1].match(/<span class="bpCoreVal">(.*?)<\/span>/s)[1]);
    const core = plain(m[1].match(/<span class="bpCoreLevel">(.*?)<\/span>/s)[1]);
    return 'Lv' + lv + ' BP ' + bp + ' (コア ' + core + ')';
  });
  const notes = [...field(h, '能力・効果').matchAll(/<p class="text">(.*?)<\/p>/gs)].map(m => {
    const parts = m[1].split(/<br\s*\/?>/).map(plain).filter(x => x !== '');
    // 《継召》《ソウルマジック：色》は、説明の文をデータに入れていないので、先頭の部分だけ比べる
    if (parts[0] === '《継召》' || /^《ソウルマジック：.》$/.test(parts[0])) return parts[0];
    return parts.join('').replace(/［/g, '[').replace(/］/g, ']');
  });
  return {
    'カード名': plain(h.match(/<h2 class="cardName">(.*?)<\/h2>/s)[1]),
    'カード番号': h.match(/<p class="cardNum">\s*([^<\s]+)/)[1],
    'カード種類': plain(field(h, 'カテゴリー').replace(/^.*?<\/dt>/s, '')),
    'コスト': plain(field(h, 'コスト').replace(/^.*?<\/dt>/s, '')),
    '色': orNone([...field(h, '属性').matchAll(/attributeItem [a-z]+">([^<]*)</g)].map(m => m[1])),
    '軽減シンボル': orNone([...field(h, '軽減コスト').matchAll(/<img[^>]*alt="([^"]*)"/g)].map(m => m[1])),
    '系統': family === '' || family === '-' ? 'なし' : family,
    'Lv と BP (必要なコア)': levels.length ? levels.join(' / ') : 'なし',
    notes,
  };
}

(async () => {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1320, height: 900 } });
  const errors = [];
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', e => errors.push(String(e)));
  page.on('requestfailed', r => errors.push('requestfailed ' + r.url()));
  page.on('response', r => { if (r.status() >= 400) errors.push('HTTP ' + r.status() + ' ' + r.url()); });
  await page.goto(base + '/');
  await page.waitForSelector('#deck-cards tbody tr');
  const api = await page.evaluate(() => fetch('/api/deck').then(r => r.json()));
  const dom = await page.evaluate(() => {
    const cards = document.querySelector('#deck-cards');
    const rows = [];
    for (const tr of cards.querySelectorAll('tbody tr')) {
      if (tr.classList.contains('card-row')) rows.push({ cells: [...tr.children].map(td => td.textContent), notes: [] });
      else rows[rows.length - 1].notes = [...tr.querySelectorAll('.note')].map(n => n.textContent);
    }
    return {
      url: location.pathname, docTitle: document.title, title: document.querySelector('#deck-title').textContent,
      summary: document.querySelector('#deck-summary').textContent,
      error: document.querySelector('#error').hidden ? '' : document.querySelector('#error').textContent,
      cards: { title: cards.querySelector('h2').textContent, head: [...cards.querySelectorAll('thead th')].map(x => x.textContent), rows },
      tables: [...document.querySelectorAll('.deck-grid section.panel')].map(s => ({
        title: s.querySelector('h2').textContent,
        head: [...s.querySelectorAll('thead th')].map(x => x.textContent),
        rows: [...s.querySelectorAll('tbody tr')].map(tr => [...tr.children].map(c => c.textContent)),
      })),
      buttons: document.querySelectorAll('button, input, select, a[href]').length,
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    };
  });
  await page.screenshot({ path: path.join(out, 'deck.png'), fullPage: true });
  console.log('PAGE ' + JSON.stringify({ url: dom.url, docTitle: dom.docTitle, title: dom.title, summary: dom.summary, error: dom.error, 操作できる部品: dom.buttons, 横のはみ出し: dom.overflow }));

  // 1. 画面とサーバーの応答
  same('画面=応答', 'title', dom.title, api.title);
  same('画面=応答', 'cards.title', dom.cards.title, api.cards.title);
  same('画面=応答', 'cards.columns', dom.cards.head, api.cards.columns);
  same('画面=応答', 'cards.rows の数', dom.cards.rows.length, api.cards.rows.length);
  api.cards.rows.forEach((r, i) => {
    same('画面=応答', 'cards[' + i + '].cells', (dom.cards.rows[i] || {}).cells, r.cells);
    same('画面=応答', 'cards[' + i + '].notes', (dom.cards.rows[i] || {}).notes, r.notes);
  });
  const wantTables = api.tables.map(t => ({ title: t.title, head: t.columns, rows: t.rows.map(r => [r.label, ...r.values.map(String)]) }))
    .concat([{ title: api.draws.title, head: api.draws.columns, rows: api.draws.rows.map(r => [r.label, String(r.count), r.percent]) }]);
  same('画面=応答', '表の数', dom.tables.length, wantTables.length);
  wantTables.forEach((t, i) => same('画面=応答', '表 ' + t.title, dom.tables[i], t));

  // 2. デッキの枚数
  const col = name => api.cards.columns.indexOf(name);
  const copies = api.cards.rows.reduce((a, r) => a + Number(r.cells[col('枚数')]), 0);
  console.log('CARDS ' + JSON.stringify({ 種類: api.cards.rows.length, 枚数の合計: copies, size: api.size, hand: api.hand, 効果などの行: api.cards.rows.reduce((a, r) => a + r.notes.length, 0) }));
  same('枚数', '合計 = size', copies, api.size);

  // 3. カードリスト (samples/cardlist.md)
  const list = readCardList(listPath);
  same('画面=カードリスト', '種類の数', api.cards.rows.length, list.length);
  list.forEach((c, i) => {
    const r = (api.cards.rows[i] || { cells: [] }).cells;
    const lv = [...String(r[col('Lv と BP (必要なコア)')]).matchAll(/Lv\d+ BP (\d+) \(コア (\d+)/g)].map(m => [m[1], m[2]]);
    same('画面=カードリスト', c.number,
      { type: r[col('カード種類')], cost: r[col('コスト')], name: r[col('カード名')], number: r[col('カード番号')], color: r[col('色')], copies: r[col('枚数')], levels: lv }, c);
  });

  // 4. deck コマンドの出力
  if (cliPath) {
    const cli = readCli(cliPath);
    for (const t of wantTables) {
      const rows = cli[t.title];
      same('画面=コマンド', '表 ' + t.title, rows ? { head: rows[0], rows: rows.slice(1) } : null, { head: t.head, rows: t.rows });
    }
  }

  // 5. 公式ページ (シンボルは公式ページに欄が無いので比べない)
  if (pagesDir) {
    for (const r of api.cards.rows) {
      const number = r.cells[col('カード番号')];
      const o = readOfficial(pagesDir, number);
      for (const k of Object.keys(o)) {
        if (k === 'notes') continue;
        same('画面=公式 (項目)', number + ' ' + k, r.cells[col(k)], o[k]);
      }
      same('画面=公式 (効果の行の数)', number, r.notes.length, o.notes.length);
      o.notes.forEach((n, i) => same('画面=公式 (効果の行)', number + ' [' + (i + 1) + ']', r.notes[i], n));
    }
  }

  for (const g of Object.keys(tally)) console.log('CHECK ' + g + ': ' + tally[g].same + ' / ' + tally[g].n + ' 件一致');
  for (const d of diffs) console.log('DIFF ' + d);
  console.log('ERRORS ' + JSON.stringify(errors));
  await browser.close();
  console.log('CLOSED');
  if (diffs.length || errors.length) process.exit(1);
})().catch(e => { console.log('FAIL ' + (e && e.stack || e)); process.exit(1); });
