// 🤖 AI 作成 (Claude Fable 5.2): スマホ用カメラページの動作 (撮影・送信・重ね描き・スチル・省電力)
import { token, wsUrl, frameMessage, drawOverlay, el, setText, installErrorReporting } from '/static/common.js';

installErrorReporting('camera-web');

const video = el('video');
const frozen = el('frozen');
const overlay = el('overlay');
const octx = overlay.getContext('2d');
const work = document.createElement('canvas');       // 送信用に縮小する作業用
const thumb = document.createElement('canvas');      // 動きの検出用 (16x16)
thumb.width = 16;
thumb.height = 16;
const tctx = thumb.getContext('2d', { willReadFrequently: true });

const S = {
  ws: null, retry: 0, connected: false, active: true,
  config: { longSide: 960, fps: 10, idleFps: 2, jpegQuality: 0.72, stillLongSide: 4096, maxInFlight: 2 },
  mode: 'live',            // サーバのモード
  frozen: false,           // この端末がスチル画像を表示中
  stream: null, devices: [], deviceIndex: -1, started: false, wantCamera: false,
  seq: 0, encoding: false, inFlight: new Map(),
  sentTimes: [], rtt: null, lastCards: [], lastResultAt: 0,
  lastThumb: null, stillSince: 0, idle: false,
  battery: null, wakeLock: null, timer: null, nextAt: 0,
};

function message(text, showStart = false) {
  el('camMessage').classList.toggle('hidden', !text);
  if (text) el('camMessageText').textContent = text;
  el('btnStart').classList.toggle('hidden', !showStart);
}

function wsSend(obj) {
  if (S.ws && S.ws.readyState === WebSocket.OPEN) S.ws.send(JSON.stringify(obj));
}

// ---------------------------------------------------------------- カメラ

function cameraErrorText(err) {
  switch (err && err.name) {
    case 'NotAllowedError': return 'カメラの使用が許可されていません。ブラウザのサイト設定でカメラを「許可」にしてから、もう一度開始してください。';
    case 'NotFoundError': case 'OverconstrainedError': return '使えるカメラが見つかりません。';
    case 'NotReadableError': return 'カメラをほかのアプリが使用中です。そのアプリを閉じてから、もう一度開始してください。';
    case 'SecurityError': return 'この接続ではカメラを使えません。https:// で始まる URL (QR コード) から開いてください。';
    default: return `カメラを開始できません: ${err && err.message ? err.message : err}`;
  }
}

async function startCamera() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    message('このブラウザではカメラを使えません。https:// の URL (PC の確認 UI に表示される QR コード) から開いてください。', false);
    return;
  }
  S.wantCamera = true;
  stopCamera(false);
  const constraints = { audio: false, video: { width: { ideal: 1920 }, height: { ideal: 1080 } } };
  if (S.deviceIndex >= 0 && S.devices[S.deviceIndex]) constraints.video.deviceId = { exact: S.devices[S.deviceIndex].deviceId };
  else constraints.video.facingMode = { ideal: 'environment' };   // 背面カメラを優先
  try {
    S.stream = await navigator.mediaDevices.getUserMedia(constraints);
  } catch (err) {
    message(cameraErrorText(err), true);
    wsSend({ type: 'log', level: 'error', message: `getUserMedia: ${err && err.name}` });
    return;
  }
  video.srcObject = S.stream;
  try { await video.play(); } catch (e) { /* 自動再生が止められた場合は利用者の操作で再開する */ }
  S.started = true;
  message('');
  el('camControls').classList.remove('hidden');
  try {
    const all = await navigator.mediaDevices.enumerateDevices();
    S.devices = all.filter((d) => d.kind === 'videoinput');
    el('btnSwitch').classList.toggle('hidden', S.devices.length < 2);
    if (S.deviceIndex < 0) {
      const id = S.stream.getVideoTracks()[0].getSettings().deviceId;
      S.deviceIndex = S.devices.findIndex((d) => d.deviceId === id);
    }
  } catch (e) { /* 一覧を取れなくても撮影は続ける */ }
  requestWakeLock();
  schedule();
}

function stopCamera(clearWant = true) {
  if (clearWant) S.wantCamera = false;
  if (S.stream) S.stream.getTracks().forEach((t) => t.stop());
  S.stream = null;
  S.started = false;
}

async function requestWakeLock() {
  // 定点撮影中に画面が消えないようにする (ページが隠れると自動で解放される)
  try {
    if ('wakeLock' in navigator && document.visibilityState === 'visible') S.wakeLock = await navigator.wakeLock.request('screen');
  } catch (e) { S.wakeLock = null; }
}

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden') {
    // 画面を閉じたらカメラを止める (電池とプライバシーのため)
    if (S.started) stopCamera(false);
  } else if (S.wantCamera && !S.started) {
    startCamera();
  }
});

// ---------------------------------------------------------------- 送信

function effectiveFps() {
  let fps = S.config.fps;
  if (S.battery && !S.battery.charging && S.battery.level < 0.15) fps = Math.min(fps, 5);   // 電池残量が少ないときは半分に
  if (S.idle) fps = Math.min(fps, S.config.idleFps);                                         // 画面に動きがないときは間引く
  return Math.max(fps, 0.5);
}

function schedule() {
  // 目標の時刻表に合わせて次回を決める (タイマーの遅れを積み上げない)。大きく遅れたときは追いかけず、いまから数え直す
  clearTimeout(S.timer);
  const interval = 1000 / effectiveFps();
  const now = performance.now();
  S.nextAt = (S.nextAt && S.nextAt + interval > now - interval) ? S.nextAt + interval : now + interval;
  S.timer = setTimeout(tick, Math.max(0, S.nextAt - now));
}

function sceneChanged() {
  // 16x16 の縮小画像を前回と比べ、ほぼ同じ状態が 2 秒続いたら「動きなし」とみなす
  tctx.drawImage(work, 0, 0, 16, 16);
  const data = tctx.getImageData(0, 0, 16, 16).data;
  const now = performance.now();
  // 全体の平均の差が大きいか、はっきり変わったマスが 3 個以上あれば「変化あり」(カード 1 枚の出し入れも拾う)
  let changed = true;
  if (S.lastThumb) {
    let sum = 0;
    let cells = 0;
    for (let i = 0; i < data.length; i += 4) {
      const d = Math.abs(data[i + 1] - S.lastThumb[i + 1]);
      sum += d;
      if (d > 16) cells += 1;
    }
    changed = sum / 256 > 2.5 || cells >= 3;
  }
  S.lastThumb = data;
  if (changed) { S.stillSince = now; S.idle = false; } else if (now - S.stillSince > 2000) S.idle = true;
}

function tick() {
  schedule();
  if (!S.started || !S.connected || !S.active || S.mode !== 'live' || S.frozen) return;
  if (document.visibilityState !== 'visible' || S.encoding || !video.videoWidth) return;
  const now = performance.now();
  for (const [seq, t] of S.inFlight) if (now - t > 3000) S.inFlight.delete(seq);   // 返事のないものは諦める
  if (S.inFlight.size >= S.config.maxInFlight) return;                              // サーバが追いつくまで送らない
  if (S.ws.bufferedAmount > 1500000) return;                                        // 回線が詰まっているときも送らない
  const scale = Math.min(1, S.config.longSide / Math.max(video.videoWidth, video.videoHeight));
  const w = Math.round(video.videoWidth * scale);
  const h = Math.round(video.videoHeight * scale);
  if (work.width !== w || work.height !== h) { work.width = w; work.height = h; }
  work.getContext('2d').drawImage(video, 0, 0, w, h);
  sceneChanged();
  S.encoding = true;
  work.toBlob(async (blob) => {
    try {
      if (!blob || !S.connected || S.mode !== 'live') return;
      const seq = ++S.seq;
      S.ws.send(frameMessage('live', seq, await blob.arrayBuffer()));
      S.inFlight.set(seq, performance.now());
      S.sentTimes.push(performance.now());
    } finally { S.encoding = false; }
  }, 'image/jpeg', S.config.jpegQuality);
}

// ---------------------------------------------------------------- スチル

function captureStill() {
  if (!S.started || !video.videoWidth) return;
  const scale = Math.min(1, S.config.stillLongSide / Math.max(video.videoWidth, video.videoHeight));
  const c = document.createElement('canvas');
  c.width = Math.round(video.videoWidth * scale);
  c.height = Math.round(video.videoHeight * scale);
  c.getContext('2d').drawImage(video, 0, 0, c.width, c.height);
  c.toBlob(async (blob) => {
    if (!blob) return;
    if (frozen.src.startsWith('blob:')) URL.revokeObjectURL(frozen.src);
    frozen.src = URL.createObjectURL(blob);
    setFrozen(true);
    S.lastCards = [];
    drawCards();
    if (S.connected) S.ws.send(frameMessage('still', ++S.seq, await blob.arrayBuffer()));
  }, 'image/jpeg', 0.92);
}

function setFrozen(on) {
  S.frozen = on;
  frozen.classList.toggle('hidden', !on);
  video.classList.toggle('hidden', on);
  el('btnStill').classList.toggle('hidden', on);
  el('btnLive').classList.toggle('hidden', !on);
  if (!on) { S.lastCards = []; S.inFlight.clear(); drawCards(); }
}

el('btnStill').addEventListener('click', captureStill);
el('btnLive').addEventListener('click', () => { setFrozen(false); wsSend({ type: 'mode', mode: 'live' }); });
el('btnStart').addEventListener('click', startCamera);
el('btnSwitch').addEventListener('click', () => {
  if (S.devices.length < 2) return;
  S.deviceIndex = (S.deviceIndex + 1) % S.devices.length;
  startCamera();
});

// ---------------------------------------------------------------- 重ね描き

function drawCards() {
  const target = S.frozen ? frozen : video;
  const rect = target.getBoundingClientRect();
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = Math.max(1, Math.round(rect.width * dpr));
  const h = Math.max(1, Math.round(rect.height * dpr));
  if (overlay.width !== w || overlay.height !== h) { overlay.width = w; overlay.height = h; }
  octx.clearRect(0, 0, w, h);
  if (S.lastCards.length) drawOverlay(octx, S.lastCards, w, h, { fontScale: 1.15 });
}
window.addEventListener('resize', drawCards);
frozen.addEventListener('load', drawCards);

// ---------------------------------------------------------------- サーバとの通信

function applyState(msg) {
  if (msg.camera) Object.assign(S.config, msg.camera);
  const before = S.mode;
  S.mode = msg.mode;
  setText('hudMode', `${msg.mode === 'still' ? 'スチル' : 'ライブ'} / ${msg.spec}`);
  if (msg.mode === 'live' && before === 'still' && S.frozen) setFrozen(false);   // PC 側でライブへ戻された
  if (msg.mode === 'still' && !S.frozen) {
    // PC 側でスチルにした場合 (画像ファイルや最後のライブ画像): 送信を止め、戻るボタンを出す
    el('btnStill').classList.add('hidden');
    el('btnLive').classList.remove('hidden');
  } else if (msg.mode === 'live' && !S.frozen) {
    el('btnStill').classList.remove('hidden');
    el('btnLive').classList.add('hidden');
  }
}

function connect() {
  const device = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '';
  const ws = new WebSocket(wsUrl('camera', { app: 'web', device }));
  ws.binaryType = 'arraybuffer';
  S.ws = ws;
  ws.onopen = () => {
    S.connected = true;
    S.retry = 0;
    S.active = true;
    S.inFlight.clear();
    el('hudConn').className = 'ok';
    setText('hudConn', '接続中');
    wsSend({ type: 'hello', app: 'web', device: navigator.userAgent.slice(0, 110), version: '0.1.0' });
  };
  ws.onmessage = (ev) => {
    if (typeof ev.data !== 'string') return;
    const msg = JSON.parse(ev.data);
    if (msg.type === 'welcome' || msg.type === 'state') applyState(msg);
    else if (msg.type === 'result') {
      if (msg.mode === 'live') {
        const sent = S.inFlight.get(msg.seq);
        if (sent !== undefined) S.rtt = performance.now() - sent;
        for (const seq of S.inFlight.keys()) if (seq <= msg.seq) S.inFlight.delete(seq);
        if (S.frozen) return;
      } else if (!S.frozen) {
        // この端末が撮っていないスチル (PC で指定した画像ファイルなど) の枠は、映像の上に重ねない
        S.lastCards = [];
        drawCards();
        setText('hudCards', 'PC でスチルを表示中');
        return;
      }
      S.lastCards = msg.cards || [];
      S.lastResultAt = performance.now();
      drawCards();
      const known = S.lastCards.filter((c) => c.state === 'confirmed').length;
      setText('hudCards', `カード ${S.lastCards.length} 枚 (確定 ${known})`);
    } else if (msg.type === 'stillUpdate') {
      if (S.lastCards[msg.index]) { S.lastCards[msg.index] = msg.card; drawCards(); }
    } else if (msg.type === 'command' && msg.action === 'still') {
      captureStill();   // PC のスチルボタン
    } else if (msg.type === 'control') {
      if (msg.active !== undefined) {
        S.active = !!msg.active;
        setText('hudConn', S.active ? '接続中' : '待機中 (別のカメラが送信中)');
      }
    } else if (msg.type === 'notice') {
      setText('hudCards', msg.message);
    }
  };
  ws.onclose = (ev) => {
    S.connected = false;
    el('hudConn').className = 'bad';
    setText('hudConn', ev.code === 1006 && !token ? '未接続 (QR コードから開いてください)' : '未接続 (再接続中)');
    S.retry = Math.min(S.retry + 1, 8);
    setTimeout(connect, 500 * S.retry);
  };
}

// ---------------------------------------------------------------- 状態の表示と報告

setInterval(() => {
  const now = performance.now();
  S.sentTimes = S.sentTimes.filter((t) => now - t <= 3000);
  const fps = S.sentTimes.length >= 2 ? (S.sentTimes.length - 1) / ((S.sentTimes[S.sentTimes.length - 1] - S.sentTimes[0]) / 1000) : 0;
  setText('hudFps', `送信 ${fps.toFixed(1)} fps${S.idle ? ' (省電力)' : ''}`);
  setText('hudRtt', S.rtt != null ? `往復 ${Math.round(S.rtt)} ms` : '往復 - ms');
  if (S.battery) setText('hudPower', `電池 ${Math.round(S.battery.level * 100)}%${S.battery.charging ? '⚡' : ''}`);
  if (now - S.lastResultAt > 1500 && S.lastCards.length && !S.frozen) { S.lastCards = []; drawCards(); }
  wsSend({
    type: 'status', sendFps: Math.round(fps * 10) / 10, rttMs: S.rtt != null ? Math.round(S.rtt) : null, idle: S.idle,
    visible: document.visibilityState === 'visible', width: video.videoWidth, height: video.videoHeight,
    battery: S.battery ? S.battery.level : null, charging: S.battery ? S.battery.charging : null,
    frozen: S.frozen, inFlight: S.inFlight.size,
  });
}, 2000);

if (navigator.getBattery) navigator.getBattery().then((b) => { S.battery = b; }).catch(() => {});

if (!window.isSecureContext) {
  message('この接続ではカメラを使えません。PC の確認 UI に表示される QR コード (https://…) から開いてください。', false);
} else {
  message('カード認識サーバへカメラ映像を送ります。映像は同じ LAN 内の PC だけに送られ、外部には送信されません。', true);
}
connect();
