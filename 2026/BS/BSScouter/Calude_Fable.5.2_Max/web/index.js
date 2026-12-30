// 🤖 AI 作成 (Claude Fable 5.2): 利用者確認 UI の動作 (映像と認識結果の表示・操作・合否判定・診断)
import { api, wsUrl, parseBinary, drawOverlay, cardLabel, el, setText, installErrorReporting, reportClient } from '/static/common.js';

installErrorReporting('viewer');

const canvas = el('view');
const ctx = canvas.getContext('2d');
const state = {
  server: null,        // サーバの状態 (welcome / state)
  bitmap: null,        // 表示中の画像
  head: null,          // 表示中の認識結果
  wrong: new Set(),    // 合否判定で「誤」とした行
  decoding: false,
  pendingFrame: null,  // 画像の展開中に届いた最新フレーム (古いものは捨てる)
  shown: [],           // 表示した時刻 (表示 fps 用)
  ws: null,
  retry: 0,
  early: {},           // スチル画像の表示より先に届いた更新 (stillId ごと)
};

function finishStill() {
  state.head.cards.forEach((c) => { c.pending = []; });
  renderCards();
  notice('スチルの認識が完了しました', 'ok');
}

function earlyFor(stillId) {
  if (!state.early[stillId]) state.early[stillId] = { updates: {}, done: false };
  return state.early[stillId];
}

// ---------------------------------------------------------------- 描画

function redraw() {
  if (!state.bitmap) return;
  if (canvas.width !== state.bitmap.width || canvas.height !== state.bitmap.height) {
    canvas.width = state.bitmap.width;
    canvas.height = state.bitmap.height;
  }
  ctx.drawImage(state.bitmap, 0, 0);
  if (state.head) drawOverlay(ctx, state.head.cards || [], canvas.width, canvas.height, { numbered: true, wrong: state.wrong });
}

async function showFrame(head, jpeg) {
  if (state.decoding) { state.pendingFrame = { head, jpeg }; return; }
  state.decoding = true;
  try {
    const bitmap = await createImageBitmap(jpeg);
    if (state.bitmap && state.bitmap.close) state.bitmap.close();
    state.bitmap = bitmap;
    if (!state.head || state.head.type !== head.type || state.head.stillId !== head.stillId) state.wrong.clear();
    state.head = head;
    if (head.type === 'still') {
      // 画像の展開中に届いていた更新 (重い認識の結果・完了通知) をここで反映する
      const early = state.early[head.stillId];
      if (early) {
        Object.entries(early.updates).forEach(([i, card]) => { if (head.cards[i]) head.cards[i] = card; });
        if (early.done) finishStill();
        delete state.early[head.stillId];
      }
    }
    el('placeholder').classList.add('hidden');
    redraw();
    renderCards();
    renderMetrics(head);
    const now = performance.now();
    state.shown.push(now);
    while (state.shown.length && now - state.shown[0] > 3000) state.shown.shift();
  } catch (e) {
    reportClient('error', 'viewer', '画像を表示できません', String(e));
  } finally {
    state.decoding = false;
    const next = state.pendingFrame;
    state.pendingFrame = null;
    if (next) showFrame(next.head, next.jpeg);
  }
}

function renderMetrics(head) {
  const t = head.timing || {};
  if (head.type === 'frame') {
    setText('mFps', head.fps != null ? head.fps.toFixed(1) : '-');
    const total = head.totalMs || {};
    setText('mTotal', total.p50 != null ? `${total.p50.toFixed(0)} (95%: ${total.p95.toFixed(0)})` : (t.totalMs || 0).toFixed(0));
  } else {
    setText('mTotal', `${(t.totalMs || 0).toFixed(0)} (スチル)`);
  }
  setText('mDetect', t.detectMs != null ? t.detectMs.toFixed(0) : '-');
  setText('mIdentify', t.identifyMs != null ? t.identifyMs.toFixed(0) : '-');
  setText('mCards', String((head.cards || []).length));
}

setInterval(() => {
  const now = performance.now();
  const recent = state.shown.filter((t) => now - t <= 2000);
  setText('mView', recent.length >= 2 ? ((recent.length - 1) / ((recent[recent.length - 1] - recent[0]) / 1000)).toFixed(1) : '-');
}, 1000);

function renderCards() {
  const body = el('cardRows');
  const cards = (state.head && state.head.cards) || [];
  const kind = state.head && state.head.type === 'still' ? 'スチル' : 'ライブ';
  setText('resultInfo', state.head ? `(${kind} / ${state.head.spec} / ${cards.length} 枚)` : '');
  // ライブでは毎フレーム作り直さず、内容が変わったときだけ書き換える (チェックの操作を妨げない)
  const signature = JSON.stringify(cards.map((c) => [c.id, c.cardNo, c.state, Math.round((c.score || 0) * 20), c.reason, (c.pending || []).join()]))
    + [...state.wrong].join();
  if (body.dataset.sig === signature) return;
  body.dataset.sig = signature;
  body.replaceChildren();
  if (!cards.length) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 5;
    td.className = 'muted';
    td.textContent = 'カードが検出されていません';
    tr.append(td);
    body.append(tr);
    return;
  }
  cards.forEach((card, i) => {
    const tr = document.createElement('tr');
    tr.className = card.state;
    const [no, sub] = cardLabel(card);
    const cells = [String(i + 1), no, card.state === 'confirmed' ? card.name : sub, (card.score || 0).toFixed(2)];
    cells.forEach((text, k) => {
      const td = document.createElement('td');
      td.textContent = text;
      if (k === 1) td.className = 'no';
      if (k === 2) {
        const note = [];
        if (card.state === 'confirmed' && card.rule) note.push({ image: '画像', name: 'カード名', number: 'カード番号' }[card.rule] || card.rule);
        if (card.reason) note.push(card.reason);
        if (card.pending && card.pending.length) note.push(`${card.pending.join(', ')} 実行中`);
        if (note.length) {
          const div = document.createElement('div');
          div.className = 'reason';
          div.textContent = note.join(' / ');
          td.append(div);
        }
      }
      tr.append(td);
    });
    const td = document.createElement('td');
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.checked = state.wrong.has(i);
    box.title = 'このカードの結果を誤りとする';
    box.addEventListener('change', () => {
      if (box.checked) state.wrong.add(i); else state.wrong.delete(i);
      if (box.checked) el('vFail').checked = true;
      updateVerdictButton();
      redraw();
    });
    td.append(box);
    tr.append(td);
    body.append(tr);
  });
}

// ---------------------------------------------------------------- サーバの状態

function applyState(s) {
  state.server = s;
  el('badgeServer').className = 'badge on';
  setText('badgeServer', `サーバ接続 v${s.version}`);
  el('badgeCamera').className = `badge ${s.cameras > 0 ? 'on' : 'off'}`;
  setText('badgeCamera', s.cameras > 0 ? `カメラ接続 ${s.cameras} 台` : 'カメラ未接続');
  el('badgeMode').className = `badge ${s.mode === 'still' ? 'still' : ''}`;
  setText('badgeMode', s.mode === 'still' ? 'スチル表示中' : 'ライブ');
  setText('badgeSpec', `仕様: ${s.spec}`);
  el('btnLive').classList.toggle('active', s.mode === 'live');
  el('btnStill').classList.toggle('active', s.mode === 'still');
  setText('tFps', s.targets.fps);
  setText('tMs', s.targets.inferenceMs);
  const select = el('specSelect');
  if (select.options.length !== s.specs.length) {
    select.replaceChildren(...s.specs.map((spec) => {
      const o = document.createElement('option');
      o.value = spec.key;
      o.textContent = `${spec.key} — ${spec.label}`;
      o.title = spec.description;
      return o;
    }));
  }
  if (!select.disabled) select.value = s.spec;
  el('saveImages').checked = !!s.saveImages;
  if (s.specNote) notice(s.specNote, 'warn');
}

function notice(text, level = 'muted') {
  const n = el('notice');
  n.className = level;
  n.textContent = text;
}

// ---------------------------------------------------------------- WebSocket

function connect() {
  const ws = new WebSocket(wsUrl('viewer'));
  ws.binaryType = 'arraybuffer';
  state.ws = ws;
  ws.onopen = () => { state.retry = 0; };
  ws.onmessage = (ev) => {
    if (typeof ev.data !== 'string') {
      const { head, jpeg } = parseBinary(ev.data);
      showFrame(head, jpeg);
      return;
    }
    const msg = JSON.parse(ev.data);
    if (msg.type === 'welcome' || msg.type === 'state') applyState(msg);
    else if (msg.type === 'stillUpdate') {
      if (state.head && state.head.stillId === msg.stillId) {
        if (state.head.cards[msg.index]) {
          state.head.cards[msg.index] = msg.card;
          redraw();
          renderCards();
        }
      } else earlyFor(msg.stillId).updates[msg.index] = msg.card;
    } else if (msg.type === 'stillDone') {
      if (state.head && state.head.stillId === msg.stillId) finishStill();
      else earlyFor(msg.stillId).done = true;
    } else if (msg.type === 'verdict') {
      addVerdictHistory(msg.item);
      renderVerdictStats(msg.stats);
    } else if (msg.type === 'notice') notice(msg.message, msg.level === 'error' ? 'bad' : 'warn');
  };
  ws.onclose = () => {
    el('badgeServer').className = 'badge off';
    setText('badgeServer', 'サーバ未接続 (再接続中)');
    state.retry = Math.min(state.retry + 1, 6);
    setTimeout(connect, 500 * state.retry);
  };
}

// ---------------------------------------------------------------- 操作

el('btnLive').addEventListener('click', async () => {
  try { await api('/api/live', { method: 'POST' }); notice('ライブへ戻しました'); } catch (e) { notice(e.message, 'bad'); }
});

el('btnStill').addEventListener('click', async () => {
  try {
    const out = await api('/api/still', { method: 'POST' });
    notice(out.source === 'camera' ? 'カメラへ静止画を要求しました' : '最後のライブ画像をスチルにしました');
  } catch (e) { notice(e.message, 'bad'); }
});

el('fileInput').addEventListener('change', async (ev) => {
  const file = ev.target.files[0];
  if (!file) return;
  try {
    await api('/api/still', { method: 'POST', body: file, headers: { 'Content-Type': 'application/octet-stream' } });
    notice(`${file.name} をスチルとして認識中`);
  } catch (e) { notice(e.message, 'bad'); }
  ev.target.value = '';
});

el('specSelect').addEventListener('change', async (ev) => {
  const select = ev.target;
  const key = select.value;
  select.disabled = true;
  notice(`モデル仕様を ${key} へ切り替え中…`);
  try {
    const out = await api('/api/config', { method: 'POST', json: { spec: key } });
    notice(`モデル仕様 ${key} に切り替えました (読み込み ${Math.round(out.loadMs)} ms)`, 'ok');
  } catch (e) {
    notice(`切り替えできません: ${e.message}`, 'bad');
    if (state.server) select.value = state.server.spec;
  } finally {
    select.disabled = false;
  }
});

el('saveImages').addEventListener('change', async (ev) => {
  try { await api('/api/config', { method: 'POST', json: { saveImages: ev.target.checked } }); } catch (e) { notice(e.message, 'bad'); }
});

// ---------------------------------------------------------------- 合否判定

function updateVerdictButton() {
  el('btnVerdict').disabled = !(el('vPass').checked || el('vFail').checked) || !state.head;
}
el('vPass').addEventListener('change', updateVerdictButton);
el('vFail').addEventListener('change', updateVerdictButton);

function renderVerdictStats(stats) {
  if (stats) setText('verdictStats', `累計: 合格 ${stats.pass} / 不合格 ${stats.fail}`);
}

function addVerdictHistory(item, prepend = true) {
  const li = document.createElement('li');
  const mark = document.createElement('b');
  mark.className = item.verdict === 'pass' ? 'ok' : 'bad';
  mark.textContent = item.verdict === 'pass' ? '合格' : '不合格';
  const cards = (item.cards || []).map((c) => c.cardNo).join(', ');
  li.append(mark, ` ${item.ts.slice(11, 19)} [${item.target}/${item.spec}] ${item.comment || '(コメントなし)'} — ${cards}`);
  if (prepend) el('verdictHistory').prepend(li); else el('verdictHistory').append(li);
}

el('btnVerdict').addEventListener('click', async () => {
  const verdict = el('vPass').checked ? 'pass' : 'fail';
  el('btnVerdict').disabled = true;
  try {
    const out = await api('/api/verdict', { method: 'POST', json: { verdict, comment: el('vComment').value, wrongCards: [...state.wrong] } });
    setText('verdictMsg', `記録しました (#${out.item.id}, スナップショット ${out.item.snapshot})`);
    el('verdictMsg').className = 'ok';
    el('vPass').checked = false;
    el('vFail').checked = false;
    el('vComment').value = '';
    state.wrong.clear();
    el('cardRows').dataset.sig = '';
    renderCards();
    redraw();
    refreshDiag();
  } catch (e) {
    setText('verdictMsg', `記録できません: ${e.message}`);
    el('verdictMsg').className = 'bad';
  }
  updateVerdictButton();
});

// ---------------------------------------------------------------- 接続 QR

async function showQr(address) {
  const resp = await api(`/api/qr.svg?address=${encodeURIComponent(address)}`, { raw: true });
  if (!resp.ok) return;
  const old = el('qrImage').src;
  el('qrImage').src = URL.createObjectURL(await resp.blob());
  if (old.startsWith('blob:')) URL.revokeObjectURL(old);
}

async function loadConnect() {
  try {
    const info = await api('/api/connect');
    const select = el('addrSelect');
    select.replaceChildren(...info.urls.map((u) => {
      const o = document.createElement('option');
      o.value = u.address;
      o.textContent = u.address;
      o.dataset.url = u.url;
      return o;
    }));
    const update = () => {
      const o = select.selectedOptions[0];
      if (!o) { setText('connectUrl', 'LAN のアドレスが見つかりません'); return; }
      // 画面にはトークンを伏せた URL を出す (QR には入っている)
      setText('connectUrl', o.dataset.url.replace(/token=[^&]+/, 'token=…').replace(/fp=.+$/, 'fp=…'));
      showQr(o.value);
    };
    select.addEventListener('change', update);
    update();
  } catch (e) {
    setText('connectUrl', `接続情報を取得できません: ${e.message}`);
  }
}

// ---------------------------------------------------------------- 診断

async function openAuthed(path) {
  const resp = await api(path, { raw: true });
  const blob = await resp.blob();
  window.open(URL.createObjectURL(blob), '_blank', 'noopener');
}

async function refreshDiag() {
  if (document.visibilityState !== 'visible') return;
  try {
    const s = await api('/api/diag/summary');
    const c = s.counters;
    setText('dFrames', `${c.framesReceived} / ${c.framesProcessed} / ${c.framesDropped}`);
    setText('dCards', `${c.cardsConfirmed} / ${c.cardsPending} / ${c.cardsUnknown}`);
    setText('dUnk', c.unknownRate == null ? '-' : `${(c.unknownRate * 100).toFixed(1)} %`);
    setText('dSnaps', `${s.snapshots.count} 件 (ピン留め ${s.snapshots.pinned})`);
    setText('dErrors', String(c.errors));
    setText('dMem', s.system.rssMb != null ? `${s.system.rssMb} MB` : '-');
    // PC の混み具合: fps が落ちたとき、原因がこのサーバか、同じ PC のほかの処理かを見分ける
    const load = s.system.load;
    setText('dCpu', load ? `${load.busyPct}% / ${load.ownPct}% / ${load.othersPct}%${load.othersPct >= 50 ? ' (ほかの処理で混雑)' : ''}` : '-');
    const cam = (s.clients || []).find((x) => x.role === 'camera');
    if (cam) {
      const st = cam.status || {};
      const battery = st.battery != null ? ` 電池 ${Math.round(st.battery * 100)}%${st.charging ? ' (充電中)' : ''}` : '';
      const thermal = st.thermal ? ` 温度 ${st.thermal}` : '';
      setText('dDevice', `${cam.app || 'camera'} 送信 ${st.sendFps != null ? st.sendFps : '-'} fps${battery}${thermal}`);
    } else setText('dDevice', '-');
    renderVerdictStats(s.verdicts);
    const snaps = await api('/api/diag/snapshots?limit=8');
    el('snapList').replaceChildren(...snaps.snapshots.map((b) => {
      const li = document.createElement('li');
      const text = document.createElement('span');
      text.textContent = `${b.ts.slice(11, 19)} ${b.reason} (${b.cards} 枚, UNK ${b.unknown})`;
      const open = document.createElement('button');
      open.type = 'button';
      open.textContent = '内訳';
      open.addEventListener('click', () => openAuthed(`/api/diag/snapshots/${b.id}`));
      li.append(text, open);
      return li;
    }));
  } catch (e) { /* 次の周期で再試行 */ }
}

el('btnReport').addEventListener('click', () => openAuthed('/api/diag/report.md'));
el('btnSnap').addEventListener('click', async () => {
  try { const out = await api('/api/diag/snapshot', { method: 'POST', json: { note: '確認 UI から手動保存' } }); notice(`保存しました: ${out.id}`, 'ok'); refreshDiag(); } catch (e) { notice(e.message, 'bad'); }
});

async function loadVerdicts() {
  try {
    const out = await api('/api/verdicts?limit=20');
    out.items.forEach((item) => addVerdictHistory(item, false));
    renderVerdictStats(out.stats);
  } catch (e) { /* 表示だけなので無視 */ }
}

connect();
loadConnect();
loadVerdicts();
refreshDiag();
setInterval(refreshDiag, 3000);
