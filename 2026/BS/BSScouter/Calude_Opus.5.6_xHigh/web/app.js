// 🤖 AI生成 (Claude Opus 5.6): 利用者確認画面
const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
// 🤖 AI 修正 (2026-12-29): 識別不可のカードNo は UNK と表示
const MARK = { confirmed: '★ 人が確定', verified: '◎ 照合一致', identified: '○ 識別', tentative: '△ 要確認', unknown: '？ 識別不可', pending: '… 識別中' };
async function api(path, body, raw) {
  const r = await fetch(path, body === undefined ? {} : { method: 'POST', headers: { 'X-BSS': '1' }, body: raw ? body : JSON.stringify(body) });
  if (r.status === 401) location.replace('/login');
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.status);
  return r;
}
// 🤖 AI 修正 (2026-12-29): 表示モード live (映像) / still (スチル) / file (画像ファイル)。スマホ側スチル撮影の自動反映用に seenShot を保持
let mode = 'live', view = 0, cam = '', stream = '', editing = null, seenShot = {};
function setMode(m) {
  mode = m; stream = ''; $('mode').textContent = { live: 'ライブ', still: 'スチル', file: '画像ファイル' }[m]; $('live').disabled = m === 'live';
  return ++view;
}
function setSrc(url) { const old = $('ov').src; $('ov').src = url; $('ov').hidden = false; $('empty').hidden = true; if (old.startsWith('blob:')) URL.revokeObjectURL(old); }
function pin(blob, cards, text) { setSrc(URL.createObjectURL(blob)); rows(cards, false); $('fmsg').textContent = text; }      // 固定表示。ライブ復帰まで変わらない
const speed = (r) => `${r.count}枚検出 / UNK ${r.cards.filter((c) => !c.no).length}枚 / 検出 ${r.ms.detect}ms / 推論 1枚平均 ${r.ms.identify_per_card}ms / 合計 ${r.ms.total}ms`;

function showStream() {
  const url = cam ? `/api/overlay.mjpeg?cam=${cam}` : '';
  if (mode !== 'live' || url === stream) return;      // 🤖 AI 修正 (2026-12-29)
  stream = url; $('ov').hidden = !url; $('empty').hidden = !!url;
  if (url) setSrc(url + '&_=' + Date.now()); else $('ov').removeAttribute('src');
}
$('ov').addEventListener('error', () => { if (mode === 'live') { stream = ''; } });      // 🤖 AI 修正 (2026-12-29)

// 🤖 AI 追記 (2026-12-31): 一覧を 0.5 秒ごとに作り直していたため、押している間に更新が入ると「訂正」が反応しなかった。押している間と、内容が同じ時は作り直さない
let hold = 0, shown = '';
$('rows').addEventListener('pointerdown', () => { hold = performance.now() + 3000; });
for (const t of ['pointerup', 'pointercancel']) addEventListener(t, () => { if (hold) hold = performance.now() + 300; });
// 🤖 AI 修正 (2026-12-28): 訂正ボタンにフォーカスがある間も一覧を更新し (後から判明したカード名が出ない原因)、フォーカスは同じカードへ戻す。名称が無い時は空欄にせず明示
function rows(cards, editable) {
  const key = JSON.stringify([editable, cards.map((c) => [c.slot, c.track, c.gen, c.no, c.name, c.status, c.sources, c.candidates])]);
  if (editable && (key === shown || performance.now() < hold)) return;
  shown = key;
  const at = document.activeElement?.dataset?.track;
  $('rows').replaceChildren(...cards.map((c) => {
    const tr = el('tr'); tr.append(el('td', c.slot));
    // 🤖 AI 修正 (2026-12-29): 識別不可は UNK
    const n = el('td'); n.append(el('div', c.no || (c.status === 'pending' ? '—' : 'UNK'), 'no'), el('div', c.name || (c.no ? 'カード名 未取得' : ''), c.name ? 'name' : 'sub'));
    if (c.candidates) n.append(el('div', '同名の候補: ' + c.candidates.join(' / '), 'sub'));      // 🤖 AI 追記 (2026-12-31): 題名だけ読めて No が決まらない時
    tr.append(n);
    const s = el('td', null, 'st-' + c.status); s.append(el('div', MARK[c.status]), el('div', c.sources.join(' + '), 'sub')); tr.append(s);
    const b = el('td');
    if (editable) { const x = el('button', '訂正'); x.setAttribute('aria-label', `画像${c.slot} の No を訂正`); x.dataset.track = c.track; x.onclick = () => edit(c); b.append(x); }
    tr.append(b); return tr;
  }));
  if (!cards.length) { const tr = el('tr'); const td = el('td', 'カード未検出', 'sub'); td.colSpan = 4; tr.append(td); $('rows').append(tr); }
  if (at) $('rows').querySelector(`button[data-track="${at}"]`)?.focus({ preventScroll: true });
}
function kpi(items) {
  $('kpi').replaceChildren(...items.map(([k, v, ok, goal]) => { const d = el('div', null, ok === false ? 'miss' : ''); d.append(el('span', k, 'sub'), el('b', v), el('span', goal ? (ok ? '目標内 ' : '目標外 ') + goal : '', 'sub')); return d; }));
}

// 🤖 AI 追記 (2026-12-31): 受信が止まっていたか。サーバは 60 秒の途絶や、画面側の凍結 (背景のタブ・スリープ) で映像を閉じ、画面側には通知が来ないため、再開時に映像をつなぎ直す
let silent = false, last = Date.now();
async function tick() {
  if (Date.now() - last > 10000) stream = '';
  last = Date.now();
  try {
    const s = await (await api('/api/state')).json();
    const ids = Object.keys(s.cameras);
    if ([...$('cam').options].map((o) => o.value).join() !== ids.join()) { $('cam').replaceChildren(...ids.map((i) => new Option(i, i))); if (ids.includes(cam)) $('cam').value = cam; }
    cam = $('cam').value; $('shot').disabled = !cam || busy;      // 🤖 AI 修正 (2026-12-29)
    const c = s.cameras[cam], off = !c || c.age_s > 5;
    if (silent && !off) stream = '';
    silent = off; showStream();
    $('conn').textContent = !c ? 'カメラ待機中' : c.age_s > 5 ? `受信停止 ${Math.round(c.age_s)}秒` : '受信中';
    // 🤖 AI 追記 (2026-12-29): スマホ側の「スチル」ボタン押下結果がサーバへ届いたら PC Web 画面にも自動表示する
    if (c && c.shot && !busy) {
      const prev = seenShot[cam];
      if (prev === undefined) {
        seenShot[cam] = c.shot.at;      // 🤖 AI 修正 (2026-12-31): 番号はサーバの再起動で 1 に戻り、以後のスチルが表示されなかったため時刻で比べる
        if (Date.now() / 1000 - c.shot.at < 15) showRemoteShot(c.shot);
      } else if (c.shot.at > prev) {
        seenShot[cam] = c.shot.at;
        showRemoteShot(c.shot);
      }
    } else if (c && seenShot[cam] === undefined) {
      seenShot[cam] = 0;
    }
    // 🤖 AI 修正 (2026-12-29): スチル・画像ファイルの表示中は更新しない
    if (mode === 'live') rows(c ? c.cards : [], true);
    if (mode === 'live') {
      const m = s.metrics.stages_ms, T = s.targets, g = (k) => (m[k] ? m[k].p50 : null);
      const f = c && c.age_s < 5 ? c.fps_processed : 0;
      kpi([['ライブ検出', f.toFixed(1) + ' fps', c ? f >= T.fps : undefined, c && `≥ ${T.fps} fps`],
        ['検出 (中央値)', g('detect') == null ? '—' : g('detect') + ' ms'],
        ['推論 / カード1枚', g('identify') == null ? '—' : g('identify') + ' ms', g('identify') == null ? undefined : g('identify') <= T.infer_ms, g('identify') != null && `≤ ${T.infer_ms} ms`],
        ['サーバ使用メモリ', s.resources.rss_mb + ' MB'], ['LLM', s.llm.loaded ? `稼働 ${s.llm.rss_mb} MB` : '停止']]);
    }
  } catch (e) { silent = true; $('conn').textContent = 'サーバ応答なし: ' + e.message; }
}
async function findings() {
  try {
    const d = await (await api('/api/diag')).json();
    $('find').replaceChildren(...(d.findings.length ? d.findings.map((f) => el('li', f.message, f.severity === 'info' ? '' : 'warn')) : [el('li', '所見なし', 'sub')]));
  } catch (e) { $('find').replaceChildren(el('li', e.message, 'sub')); }
}
async function models() {
  const m = await (await api('/api/models')).json();
  $('model').replaceChildren(...m.profiles.map((p) => { const o = new Option(p.label + (p.available ? '' : ` — ${p.note}`), p.id, false, p.active); o.disabled = !p.available; return o; }));
}
$('model').onchange = async () => { try { await api('/api/model', { id: $('model').value }); } catch (e) { $('conn').textContent = e.message; } models(); };
const FROM = { phone_still: 'スマホのスチル撮影', still: '端末の高解像度静止画' };      // 🤖 AI 追記 (2026-12-31): スチルの出所の表示名
// 🤖 AI 追記 (2026-12-29): スマホ側スチル結果を PC Web 画面へ固定表示
async function showRemoteShot(sh) {
  const my = setMode('still');
  $('fmsg').textContent = 'スチル画像を取得中…';
  try {
    const b = await (await api(sh.image)).blob();
    if (my === view) {
      pin(b, sh.cards, `${FROM[sh.source] || '直近の映像フレーム'} ${sh.size.join('×')} / ${speed(sh)}`);
    }
  } catch (e) { if (my === view) $('fmsg').textContent = 'スチル取得失敗: ' + e.message; }
}
// 🤖 AI 追記 (2026-12-29): スチル撮影。結果が届くまで押した時の画面で止め、届いたら撮影画像と認識結果を固定表示する
let busy = false;
$('shot').onclick = async () => {
  const c = cam, my = setMode('still'); busy = $('shot').disabled = true;
  setSrc(`/api/overlay.jpg?cam=${c}&_=${Date.now()}`); $('fmsg').textContent = '撮影・認識中…';
  try {
    const r = await (await api('/api/shot', { cam: c })).json(), b = await (await api(r.image)).blob();
    seenShot[c] = Math.max(seenShot[c] || 0, r.at || 0);
    if (my === view) pin(b, r.cards, `${FROM[r.source] || '直近の映像フレーム (端末の静止画なし)'} ${r.size.join('×')} / ${speed(r)}`);
  } catch (e) { if (my === view) $('fmsg').textContent = 'スチル失敗: ' + e.message; }
  busy = false; $('shot').disabled = !cam;
};
$('cam').onchange = () => { setMode('live'); $('fmsg').textContent = ''; tick(); };
$('live').onclick = () => { setMode('live'); $('fmsg').textContent = ''; $('file').value = ''; tick(); };
$('file').onchange = async () => {
  const f = $('file').files[0]; if (!f) return;
  const my = setMode('file'); $('fmsg').textContent = '認識中…';      // 🤖 AI 修正 (2026-12-29)
  try {
    const r = await (await api('/api/recognize', f, true)).json();
    const o = await (await api('/api/recognize/overlay', f, true)).blob();
    if (my === view) pin(o, r.cards, speed(r));      // 🤖 AI 修正 (2026-12-29)
  } catch (e) { if (my === view) $('fmsg').textContent = '失敗: ' + e.message; }
};
function edit(c) { editing = { ...c, cam }; $('dt').textContent = `画像${c.slot} の No を訂正`; $('dn').value = c.no || ''; $('dname').value = c.name || ''; $('dm').textContent = ''; $('nos').replaceChildren(...(c.candidates || []).map((n) => new Option(c.name, n))); $('dlg').showModal(); $('dn').select(); lookup(); }
// 🤖 AI 修正 (2026-12-28): No から公式名を自動表示。公式名が無い No だけ手入力を受け付け、訂正と一緒に保存する
async function lookup() {
  const no = $('dn').value.trim().toUpperCase(); if (no.length < 3) return;
  const r = await (await api('/api/catalog?q=' + encodeURIComponent(no))).json(); if (no !== $('dn').value.trim().toUpperCase()) return;
  $('nos').replaceChildren(...r.items.slice(0, 30).map((i) => new Option(i.name, i.no)));
  const hit = r.items.find((i) => i.no === no);
  if (hit?.name) $('dname').value = hit.name; else if (no !== editing.no) $('dname').value = '';
}
$('dn').oninput = lookup;
$('df').onsubmit = async (e) => {
  if (e.submitter && e.submitter.value === 'no') return;
  e.preventDefault();
  try { await api('/api/correct', { cam: editing.cam, track: editing.track, gen: editing.gen, no: $('dn').value, name: $('dname').value }); $('dlg').close(); tick(); } catch (x) { $('dm').textContent = x.message; }
};
$('vf').onsubmit = async (e) => {
  e.preventDefault();
  const b = $('vf').querySelector('button'); b.disabled = true; $('vm').textContent = '記録中…';      // 🤖 AI 追記 (2026-12-31): 「不合格」は画像の保存で時間がかかり、もう一度押すと 2 件記録された
  try { const r = await (await api('/api/verdict', { result: new FormData($('vf')).get('v'), comment: $('vc').value })).json(); $('vm').textContent = `${r.t} 記録済み`; $('vf').reset(); } catch (x) { $('vm').textContent = x.message; }
  b.disabled = false;
};
async function pair() {
  try {
    const ip = $('ip').value, q = ip ? 'ip=' + ip + '&' : '', p = await (await api('/api/pairing?' + q)).json();
    if (!$('ip').options.length) { $('ip').replaceChildren(...p.ips.map((i) => new Option(i, i))); $('ip').hidden = p.ips.length < 2; }
    $('pairbox').replaceChildren(...[['web', 'スマホのブラウザ (証明書の警告を承認)'], ['app', 'Android App (App 導入後)']].map(([k, t]) => { const d = el('div'), i = el('img', null, 'qr'); i.src = `/api/pairing?${q}qr=${k}`; i.alt = t + ' の QR コード'; d.append(i, el('div', t, 'sub')); return d; }));
  } catch (e) { $('pairbox').textContent = e.message; }
}
$('pair').onclick = pair; $('ip').onchange = pair;
// 🤖 AI 追記 (2026-12-30): Fable 参考 — 手動診断スナップショット保存ボタン結線 + 画面起動時に接続 QR を自動表示
if ($('snapbtn')) {
  $('snapbtn').onclick = async () => {
    $('snapmsg').textContent = '保存中…';
    try {
      const r = await (await api('/api/diag/snapshot', { cam: cam || '', note: 'manual_ui' })).json();
      $('snapmsg').textContent = `保存済: ${r.file || 'snapshot'}`;
    } catch (e) { $('snapmsg').textContent = '保存失敗: ' + e.message; }
  };
}
models(); tick(); findings(); pair(); setInterval(tick, 500); setInterval(findings, 4000);
