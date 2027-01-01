// 🤖 AI生成 (Claude Opus 5.6): 定点カメラ送信。応答の interval_ms / want_still / command に従う
const $ = (id) => document.getElementById(id);
const COLOR = { confirmed: '#28aa3c', verified: '#28aa3c', identified: '#1478c8', tentative: '#c86e00', unknown: '#d21e1e', pending: '#6e6e6e' };
const v = $('v'), o = $('o'), work = document.createElement('canvas');
let cam = localStorage.getItem('cam') || 'web-' + Math.random().toString(36).slice(2, 7);
localStorage.setItem('cam', cam);
// 🤖 AI 修正 (2026-12-29): 画質の既定 0.8 → 0.7。実機スナップショット6件で、960px・画質70 の認識数は 1920px・画質80 と同じ、容量は約 1/4
let running = false, stream = null, lock = null, quality = 0.7, torch = false, stat = { capture_ms: 0, encode_ms: 0, rtt_ms: 0, sent: 0, dropped: 0 }, errors = [], fps = 0, sentAt = [];
// 🤖 AI 追記 (2026-12-29): 撮影モードと並行送信の状態。view は表示の世代 (古い結果で今の表示を上書きしない)
const MAX_INFLIGHT = 3;                                   // 応答を待たずに送るフレーム数の上限
let mode = 'live', view = 0, taking = null, shooting = 0, session = 0, seq = 0, drawn = 0, inflight = 0, wake = null, wait = 100, fail = 0, hold = 0;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {                                            // QR の #t= を Cookie に交換
  const t = new URLSearchParams(location.hash.slice(1)).get('t');
  if (t) { history.replaceState(null, '', location.pathname); const r = await fetch('/api/login', { method: 'POST', body: JSON.stringify({ token: t }) }); if (!r.ok) $('msg').textContent = '接続トークンが無効。QR を再表示して読み直す。'; }
})();
// 🤖 AI 修正 (2026-12-29): スチル表示中は、裏で続くライブ送信の文言で結果の文言を消さない
const say = (m) => { if (mode === 'live') $('msg').textContent = m; };
const err = (m) => { errors.push(m); say(m); };
const post = (path, body, ms = 15000) => fetch(path, { method: 'POST', headers: { 'X-BSS': '1' }, body, signal: AbortSignal.timeout(ms) });

async function start() {
  if (!navigator.mediaDevices) { err('カメラ不可: https の URL で開く'); return; }
  if ($('go').disabled) return;
  $('go').disabled = true;                                // 🤖 AI 修正 (2026-12-31): 起動中にもう一度押すと、1 つ目のカメラが「停止」後も動き続けた
  try { await open(); } finally { $('go').disabled = false; }
}
async function open() {
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 }, frameRate: { ideal: 15, max: 30 } } });
  } catch (e) { err(e.name === 'NotAllowedError' ? 'カメラの使用が未許可。ブラウザの設定で許可する。' : 'カメラ起動失敗: ' + e.name); return; }
  v.srcObject = stream; await v.play();
  const track = stream.getVideoTracks()[0], cap = track.getCapabilities?.() || {};
  track.onended = () => { if (running && stream?.getVideoTracks()[0] === track) { stop(); err('カメラが使えなくなった。「開始」で再開。'); } };      // 🤖 AI 追記 (2026-12-31): 止まったカメラの最後の画像を送り続けていた
  $('torch').hidden = !cap.torch;
  running = true; $('go').textContent = '停止'; keepAwake(); loop(++session);      // 🤖 AI 修正 (2026-12-29): 停止直後の再開で送信ループが二重にならないよう番号で区別
}
// 🤖 AI 修正 (2026-12-29): 停止時はスチル表示も解除
function stop() { running = false; session++; setMode('live'); stream?.getTracks().forEach((t) => t.stop()); lock?.release?.(); $('go').textContent = '開始'; $('msg').textContent = '停止中'; o.getContext('2d').clearRect(0, 0, o.width, o.height); }
async function keepAwake() { try { const l = await navigator.wakeLock?.request('screen'); if (running) lock = l; else l?.release(); } catch { /* 非対応端末 */ } }
document.addEventListener('visibilitychange', () => { if (running && !document.hidden) keepAwake(); });

// 🤖 AI 修正 (2026-12-29): 並行する静止画の切り出しがライブ用の canvas を書き換えないよう、描画先を選べるようにした
function grab(side, q, c = work) {
  const s = Math.min(1, side / Math.max(v.videoWidth, v.videoHeight));
  c.width = Math.round(v.videoWidth * s); c.height = Math.round(v.videoHeight * s);
  c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
  return new Promise((r) => c.toBlob(r, 'image/jpeg', q));
}
// 🤖 AI 修正 (2026-12-29): 静止画はライブ送信と並行して撮る (従来は1回ごとにライブが 2〜5 秒止まっていた)。撮影は同時に1枚だけ
async function capture() {
  let b = null;
  try { if (window.ImageCapture) b = await Promise.race([new ImageCapture(stream.getVideoTracks()[0]).takePhoto(), sleep(8000)]); } catch { /* 非対応なら映像から切り出す */ }
  return b && b.type === 'image/jpeg' ? b : grab(3840, 0.92, document.createElement('canvas'));
}
// 🤖 AI 修正 (2026-12-29): スマホ手動スチル(manual=1)を自動静止画と区別し、PC Web確認画面へ自動連動させる
// 🤖 AI 修正 (2026-12-31): 順番を待つのは撮影だけにした。自動静止画の認識 (1.5〜20 秒) が終わるまで次を撮れず、「スチル」を押した時の画像にならなかった
async function shoot(id, taken, manual = false) {         // id: PC 画面のスチル要求の番号。0 = 自動・この画面のボタン
  shooting++;
  try {
    const p = (taking || Promise.resolve()).then(capture); taking = p.catch(() => {});
    const b = await p; taken?.(b);
    const r = await post(`/api/still?cam=${cam}&shot=${id}${manual ? '&manual=1' : ''}`, b, 60000);
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return await r.json();
  } finally { shooting--; }
}
// 🤖 AI 追記 (2026-12-29): スチルモード。押した時の画像で表示を止め、その画像の認識結果を重ねる。ライブ送信は続ける (PC 画面のライブは止まらない)
function setMode(m) {
  mode = m; view++; last = null; $('mode').textContent = m === 'still' ? 'スチル' : 'ライブ'; $('p').hidden = $('back').hidden = m !== 'still'; $('snap').disabled = false;
  o.getContext('2d').clearRect(0, 0, o.width, o.height);
  if (m === 'live' && $('p').src) { URL.revokeObjectURL($('p').src); $('p').removeAttribute('src'); }
  return view;
}
async function freeze() {
  if (!running) { say('「開始」でカメラを起動してから撮影。'); return; }
  const my = setMode('still'), tell = (m) => { if (my === view) $('msg').textContent = m; };
  const show = (b) => { if (b && my === view) { const old = $('p').src; $('p').src = URL.createObjectURL(b); if (old) URL.revokeObjectURL(old); } };
  $('snap').disabled = true; tell('撮影中…');
  try {
    show(await grab(1920, 0.8, document.createElement('canvas')));
    const j = await shoot(0, (b) => { show(b); tell('認識中…'); }, true);
    if (my === view) draw(j);
    tell(`${j.count} 枚 / UNK ${j.cards.filter((c) => !c.no).length} 枚 / 認識 ${Math.round(j.ms.total)} ms` + (j.cards.some((c) => !c.quad) ? ' / 枠の表示には認識App の再起動が必要' : ''));
  } catch (e) { errors.push('スチル失敗: ' + e.message); tell('スチル失敗: ' + e.message); }
  if (my === view) $('snap').disabled = false;
}
async function setTorch(on) { try { await stream.getVideoTracks()[0].applyConstraints({ advanced: [{ torch: on }] }); torch = on; } catch (e) { err('ライト不可: ' + e.name); } }

// 🤖 AI 修正 (2026-12-29): 応答を待たずに次を送る (従来は 符号化 + 往復 の合計が1フレームの時間)。間隔はサーバ指示の interval_ms、未応答は MAX_INFLIGHT まで
async function loop(my) {
  let next = performance.now();
  while (my === session) {
    const d = Math.max(next, hold) - performance.now(); if (d > 0) await sleep(d);
    while (my === session && inflight >= MAX_INFLIGHT) await new Promise((r) => { wake = r; });
    if (my !== session) return;
    next = Math.max(next + wait, performance.now());
    const off = stream.getVideoTracks()[0]?.muted;         // 🤖 AI 追記 (2026-12-31): OS がカメラを一時停止している間は、同じ画像を送らない
    if (document.hidden || !v.videoWidth || off) { if (off) say('カメラ映像の一時停止中'); await sleep(300); continue; }
    const a = performance.now(), b = await grab(+$('w').value, quality);
    if (b && my === session) send(b, performance.now() - a, my);
  }
}
async function send(b, enc, my) {
  const n = ++seq, t = performance.now(); inflight++;
  try {
    const r = await post(`/api/frame?cam=${cam}&still_ok=1`, b);
    if (my !== session) return;
    if (r.status === 401 || r.status === 403) { stop(); err('接続が無効。QR を読み直す。'); return; }
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const j = await r.json(), e = performance.now();
    if (my !== session) return;
    stat.encode_ms = enc; stat.rtt_ms = e - t; stat.sent++; fail = 0; wait = j.interval_ms;
    if (j.dropped) stat.dropped++; else sentAt.push(e);   // fps は認識されたフレームだけで数える
    sentAt = sentAt.filter((x) => e - x < 5000); fps = sentAt.length > 1 ? (sentAt.length - 1) * 1000 / (e - sentAt[0]) : 0;
    if (mode === 'live' && n > drawn) { drawn = n; draw(j); }      // 追い越された古い応答は描かない
    say(`${fps.toFixed(1)} fps / ${j.cards.length} 枚 / 往復 ${Math.round(stat.rtt_ms)} ms` + (j.throttle ? ` / 抑制中 (${j.throttle})` : ''));
    if (j.command.width) $('w').value = [960, 1280, 1920].find((x) => x >= j.command.width) || 1920;
    if (j.command.quality) quality = j.command.quality / 100;
    if ('torch' in j.command) setTorch(j.command.torch);
    if (j.shot || (j.want_still && !shooting)) shoot(j.shot || 0).catch((x) => err('静止画送信失敗: ' + x.message));
  } catch (e) {
    if (my !== session) return;
    if (performance.now() >= hold) { fail++; hold = performance.now() + Math.min(8000, 500 * 2 ** fail); }      // 同時に失敗した分は1回と数える
    err('送信失敗: ' + e.message + '。再試行中');
  } finally { inflight--; wake?.(); wake = null; }
}
// 🤖 AI 修正 (2026-12-28): カードが並んでも No・カード名が隠れないよう、幅を隣との間隔に収めて折り返し、重なる分は上下へずらす (overlay.py と同じ規則)
const NO_HEAD = 'ーぁぃぅぇぉっゃゅょァィゥェォッャュョ・、。）」』';
function wrap(g, text, limit) {
  const lines = [''];
  for (const ch of text) {
    const last = lines.length - 1;
    if (lines[last] && g.measureText(lines[last] + ch).width > limit) {
      let head = '';
      while (lines[last].length > 1 && NO_HEAD.includes((head + ch)[0])) { head = lines[last].slice(-1) + head; lines[last] = lines[last].slice(0, -1); }
      lines.push(head + ch);
    } else lines[last] += ch;
  }
  return lines.map((x) => x.trim());
}
function labels(g, cards, W, H, R) {                       // cards: [{p: 四隅, t: No の行, sub: カード名}] → 位置と文字サイズ
  const span = (p, k) => Math.max(...p.map((q) => q[k])) - Math.min(...p.map((q) => q[k]));
  const mid = cards.map(({ p }) => [0, 1].map((k) => p.reduce((a, q) => a + q[k], 0) / 4)), done = [];
  const out = cards.map(({ p, t, sub }, i) => {
    const wid = span(p, 0), hgt = span(p, 1), [cx, cy] = mid[i];
    const gaps = mid.filter((m, k) => k !== i && Math.abs(m[1] - cy) < 0.6 * hgt).map((m) => Math.abs(m[0] - cx)).filter((d) => d > 0.5 * wid);
    const limit = Math.max(60 * R, Math.min(1.7 * wid, ...gaps.map((d) => d - 4 * R), Math.max(2 * Math.min(cx, W - cx), wid)));
    let f = Math.max(15 * R, Math.min(W, H) / 28); const pad = f / 2, font = (w, px) => { g.font = `${w} ${px}px system-ui`; };
    for (font(700, f); f > 10 * R && g.measureText(t).width + pad > limit; font(700, f)) f -= R / 2;
    const w1 = g.measureText(t).width, n = Math.max(11 * R, f * 0.82); font(600, n);
    const lines = sub ? wrap(g, sub, Math.max(limit - pad, n * 2)) : [];
    return { t, lines, f, n, cx, cy, w: Math.max(w1, ...lines.map((x) => g.measureText(x).width)) + pad, h: f * 1.4 + lines.length * n * 1.25 };
  });
  for (const b of [...out].sort((a, c) => a.cy - c.cy || a.cx - c.cx)) {
    b.x = Math.min(Math.max(b.cx - b.w / 2, 0), Math.max(0, W - b.w));
    const y0 = Math.min(Math.max(b.cy - b.h / 2, 0), Math.max(0, H - b.h)), near = done.filter((d) => b.x < d.x + d.w && d.x < b.x + b.w);
    const ys = [y0, ...near.flatMap((d) => [d.y + d.h + 1, d.y - b.h - 1]).filter((y) => y >= 0 && y <= H - b.h)];
    const free = ys.filter((y) => !near.some((d) => y < d.y + d.h && d.y < y + b.h));
    b.y = (free.length ? free : [y0]).reduce((a, y) => (Math.abs(y - y0) < Math.abs(a - y0) ? y : a)); done.push(b);
  }
  return out;
}
let last = null;                                          // 🤖 AI 追記 (2026-12-31): スチル表示中に端末を回すと、枠の位置が画像とずれたままになった
addEventListener('resize', () => { if (last && running) draw(last); });
function draw(j) {
  if (!j.size) return;
  last = j;
  const g = o.getContext('2d'), R = devicePixelRatio || 1, W = o.width = innerWidth * R, H = o.height = innerHeight * R;
  const s = Math.min(W / j.size[0], H / j.size[1]), ox = (W - j.size[0] * s) / 2, oy = (H - j.size[1] * s) / 2;
  g.lineWidth = 3 * R; g.textBaseline = 'middle'; g.textAlign = 'center';
  // 🤖 AI 修正 (2026-12-29): 識別不可は UNK 表示
  const items = j.cards.filter((c) => c.quad).map((c) => ({ p: c.quad.map(([x, y]) => [x * s + ox, y * s + oy]), color: COLOR[c.status],
    t: `${c.slot}  ${c.no || (c.status === 'pending' ? '識別中' : 'UNK')}`, sub: c.name || '' }));      // 🤖 AI 修正 (2026-12-31): UNK でも題名が読めていれば表示
  for (const { p, color } of items) { g.strokeStyle = color; g.beginPath(); p.forEach((q, i) => (i ? g.lineTo(...q) : g.moveTo(...q))); g.closePath(); g.stroke(); }
  labels(g, items, W, H, R).forEach((b, i) => {
    const x = b.x + b.w / 2; g.fillStyle = items[i].color; g.fillRect(b.x, b.y, b.w, b.h); g.fillStyle = '#fff';
    g.font = `700 ${b.f}px system-ui`; g.fillText(b.t, x, b.y + b.f * 0.7);
    g.font = `600 ${b.n}px system-ui`; b.lines.forEach((l, k) => g.fillText(l, x, b.y + b.f * 1.3 + b.n * 1.25 * (k + 0.5)));
  });
}
async function telemetry() {
  if (!running) return;
  const b = await navigator.getBattery?.().catch(() => null), st = stream.getVideoTracks()[0]?.getSettings?.() || {};
  const body = { kind: 'web', os: navigator.userAgent.slice(0, 110), fps: +fps.toFixed(1), encode_ms: +stat.encode_ms.toFixed(1), rtt_ms: +stat.rtt_ms.toFixed(1), dropped: stat.dropped, width: st.width, height: st.height, torch, errors: errors.splice(0) };
  if (b) { body.battery = Math.round(b.level * 100); body.charging = b.charging; }
  post('/api/telemetry?cam=' + cam, JSON.stringify(body)).catch(() => {});
}
setInterval(telemetry, 5000);
$('go').onclick = () => (running ? stop() : start()); $('torch').onclick = () => setTorch(!torch); $('snap').onclick = freeze; $('back').onclick = () => { setMode('live'); say('ライブ復帰'); };      // 🤖 AI 修正 (2026-12-29)
