// 🤖 AI 作成 (Claude Fable 5.2): 確認 UI とカメラページの共通部品 (認証つき通信・メッセージの解釈・重ね描き)

// 接続トークン: QR の URL では # 以降に入っている (サーバへ送られず、記録に残らない)。
// 取り出したらアドレス欄から消し、このタブの間だけ保持する。
const fragment = new URLSearchParams(location.hash.slice(1));
if (fragment.get('token')) {
  sessionStorage.setItem('bscs_token', fragment.get('token'));
  history.replaceState(null, '', location.pathname + location.search);
}
export const token = sessionStorage.getItem('bscs_token') || '';

export async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (token) headers.set('Authorization', `Bearer ${token}`);
  let body = options.body;
  if (options.json !== undefined) {
    headers.set('Content-Type', 'application/json');
    body = JSON.stringify(options.json);
  }
  const resp = await fetch(path, { method: options.method || 'GET', headers, body, cache: 'no-store' });
  if (options.raw) return resp;
  let data = null;
  try { data = await resp.json(); } catch (e) { data = null; }
  if (!resp.ok) {
    const err = new Error((data && data.error) || `HTTP ${resp.status}`);
    err.status = resp.status;
    throw err;
  }
  return data;
}

export function wsUrl(role, params = {}) {
  const u = new URL('/ws', location.href);
  u.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  u.searchParams.set('role', role);
  if (token) u.searchParams.set('token', token);
  for (const [k, v] of Object.entries(params)) u.searchParams.set(k, v);
  return u.toString();
}

// サーバ → 確認 UI の画像つきメッセージ: [JSON の長さ 4 バイト][JSON][JPEG]
export function parseBinary(buffer) {
  const view = new DataView(buffer);
  const n = view.getUint32(0);
  const head = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, n)));
  const jpeg = new Blob([new Uint8Array(buffer, 4 + n)], { type: 'image/jpeg' });
  return { head, jpeg };
}

// カメラ → サーバのフレーム: [種別 1 バイト 'F'/'S'][連番 4 バイト][撮影時刻 ms 8 バイト][JPEG]
export function frameMessage(kind, seq, jpegBuffer) {
  const out = new Uint8Array(13 + jpegBuffer.byteLength);
  const view = new DataView(out.buffer);
  view.setUint8(0, kind === 'still' ? 0x53 : 0x46);
  view.setUint32(1, seq >>> 0);
  view.setBigUint64(5, BigInt(Date.now()));
  out.set(new Uint8Array(jpegBuffer), 13);
  return out.buffer;
}

const COLORS = { confirmed: '#2ee59d', pending: '#ffd24a', unknown: '#ff7a59' };

export function cardLabel(card) {
  if (card.state === 'confirmed') return [card.cardNo, card.name || ''];
  const guess = card.guess || (card.candidates && card.candidates[0] && card.candidates[0].cardNo);
  if (card.state === 'pending') return ['UNK', guess ? `照合中 (${guess}?)` : '照合中'];
  return ['UNK', (card.pending && card.pending.length) ? '読み取り中' : ''];
}

// 認識結果を画像の上へ描く。quad は 0〜1 に正規化した 4 点 (左上から時計回り)。
export function drawOverlay(ctx, cards, width, height, options = {}) {
  const scale = Math.max(width, height) / 960;
  const font = Math.max(12, Math.round(17 * scale * (options.fontScale || 1)));
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.textBaseline = 'top';
  cards.forEach((card, index) => {
    const q = card.quad;
    if (!q || q.length !== 4) return;
    const color = COLORS[card.state] || COLORS.unknown;
    ctx.beginPath();
    q.forEach(([x, y], i) => (i ? ctx.lineTo(x * width, y * height) : ctx.moveTo(x * width, y * height)));
    ctx.closePath();
    ctx.lineWidth = Math.max(2, 3 * scale);
    ctx.setLineDash(card.state === 'confirmed' ? [] : [8 * scale, 6 * scale]);
    ctx.strokeStyle = color;
    ctx.stroke();
    if (options.wrong && options.wrong.has(index)) {
      ctx.fillStyle = 'rgba(255, 60, 60, 0.25)';
      ctx.fill();
    }
    ctx.setLineDash([]);
    const [line1, line2] = cardLabel(card);
    const lines = [options.numbered ? `${index + 1}. ${line1}` : line1];
    if (line2) lines.push(line2);
    // ラベルはカードの幅に収まるよう文字を縮める (長いカード名が隣のカードや枠にかぶらないように)
    const family = '"Yu Gothic UI", "Noto Sans JP", "Hiragino Sans", sans-serif';
    const xs = q.map((p) => p[0] * width);
    const limit = Math.max(Math.max(...xs) - Math.min(...xs) - 6, 48);
    let size = font;
    ctx.font = `bold ${size}px ${family}`;
    let textW = Math.max(...lines.map((t) => ctx.measureText(t).width));
    if (textW + size * 0.7 > limit) {
      size = Math.max(10, Math.floor(size * limit / (textW + size * 0.7)));
      ctx.font = `bold ${size}px ${family}`;
      textW = Math.max(...lines.map((t) => ctx.measureText(t).width));
    }
    const boxW = textW + size * 0.7;
    const boxH = lines.length * size * 1.25 + size * 0.3;
    // ラベルはカードの中央に置く (隣のカードと重ならず、画面外にも出にくい)
    const cx = q.reduce((s, p) => s + p[0], 0) / 4 * width;
    const cy = q.reduce((s, p) => s + p[1], 0) / 4 * height;
    const bx = Math.min(Math.max(cx - boxW / 2, 2), Math.max(width - boxW - 2, 2));
    const by = Math.min(Math.max(cy - boxH / 2, 2), Math.max(height - boxH - 2, 2));
    ctx.fillStyle = 'rgba(8, 12, 20, 0.78)';
    ctx.fillRect(bx, by, boxW, boxH);
    ctx.strokeStyle = color;
    ctx.lineWidth = Math.max(1, 1.5 * scale);
    ctx.strokeRect(bx, by, boxW, boxH);
    ctx.fillStyle = color;
    lines.forEach((t, i) => ctx.fillText(t, bx + size * 0.35, by + size * 0.25 + i * size * 1.25));
  });
  ctx.restore();
}

export function reportClient(level, source, message, detail = '') {
  api('/api/diag/client-log', { method: 'POST', json: { level, source, message: String(message), detail: String(detail) } })
    .catch(() => {});
}

export function installErrorReporting(source) {
  window.addEventListener('error', (e) => reportClient('error', source, e.message, `${e.filename}:${e.lineno}`));
  window.addEventListener('unhandledrejection', (e) => reportClient('error', source, String(e.reason && e.reason.message || e.reason)));
}

export function el(id) { return document.getElementById(id); }

export function setText(id, text) {
  const node = el(id);
  if (node && node.textContent !== String(text)) node.textContent = String(text);
}
