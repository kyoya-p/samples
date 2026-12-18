// 🤖 AI: ファイル全体 AI 生成 (2026-12-01 ユーザー指示「最初から作り直して」b: 全機能を新規に書き直す)。
// 画面 (共有ダイアログ / 右クリックしたタブ) を一覧に追加し、全画面を横並びに合成して音声付きで webm に録画する。
//
// 構成
// - 状態 state: idle (何もしていない) / starting (開始処理中) / armed (自動開始の待機中) / recording (録画中) / stopping (保存中)。
//   ボタンの有効・無効は render() が state だけから決める。どの処理も run() で包み、失敗しても state を整合した値に戻す。
// - 映像: 各画面の映像フレームを MediaStreamTrackProcessor で受け取り、Mixer が Worker のタイマー (ticker.js) で一定 fps で
//   横並びに描き、MediaStreamTrackGenerator の映像トラックにする (録画ページが裏のタブでも間引かれない。静止画面でもフレームが途切れない)。
//   🤖 2026-12-18: 画面が 1 つのときはキャンバスに描かず、画素をコピーしたバッファから毎回フレームを作る (Mixer.grab / draw)。画面の変化量の計算は Worker (framediff.js)。
// - 音声: 音声トラックが 1 本ならそのまま、複数なら AudioContext で 1 本に混ぜる。マイクは常に取得して混ぜる (2026-12-18)。
// - 録画: 1 本の MediaRecorder (キーフレーム 2 秒ごと) を WebmCutter に通す。待機中は直前 10 秒をメモリに残し、録画開始時にファイル先頭へ。
//   分割はキーフレーム位置で書き出し先を切り替え、前ファイルの末尾 10 秒分を新ファイルの先頭へ重複 (オーバーラップ) させる (MediaRecorder を作り直さないので、つなぎ目で音声が欠けない)。
// - 保存: 記憶済みのフォルダ (File System Access) に逐次書き込む。書き込み許可がない間はメモリにため、「📁 保存を許可」か停止のクリックで許可を得て書き出す。
//   最後まで許可が得られない場合はブラウザのダウンロードで保存する (録画データを失わない)。
// - 自動録画: tick (Worker 50ms) で音量・画面の変化量を見て、どちらかがしきい値以上の状態が合わせて 1 秒続くと待機 (armed) から開始。
//   無音かつ静止 30 秒で自動停止し、自動開始を ON にして待機へ戻る。手動停止では自動開始を OFF (2026-12-03 / 12-04 ユーザー指示)。
"use strict";
const $ = (id) => document.getElementById(id);
// 🤖 AI: 2026-12-18 追記は末尾に足すだけ (毎回全文を作り直さない)。長時間の自動録画で増え続けないよう LOG_MAX 件で古い順に捨てる
const LOG_MAX = 1000;
const log = (m) => {
  const el = $("log");
  el.append(`[${new Date().toLocaleTimeString()}] ${m}\n`);
  while (el.childNodes.length > LOG_MAX) el.firstChild.remove();
  el.scrollTop = el.scrollHeight;
};
const errText = (e) => `${e?.name || "Error"}: ${e?.message || e}`;
const pref = {
  get(k, def) { try { const v = localStorage.getItem(`chrome-recorder.${k}`); return v === null ? def : v; } catch { return def; } },
  set(k, v) { try { localStorage.setItem(`chrome-recorder.${k}`, String(v)); } catch {} },
};
const KEY_MS = 2000;   // 録画のキーフレーム間隔 = 先読みの切り捨て・分割の単位 (2026-11-27 ユーザー指示 2 秒)
const PRE_MS = 10000;  // 自動開始の待機中に残す長さ
const OVERLAP_MS = 10000; // 分割時に前ファイルと重複させる長さ (手動分割・自動分割とも)
const fps = () => Math.min(60, Math.max(1, Number($("fps").value) || 10));
const rotateMs = () => Math.max(0, Number($("rotate").value) || 0) * 60 * 1000; // 自動分割 (分、0 = なし)

// ---------- タイマー (Worker) ----------
class Ticker {
  constructor(ms, fn) { this.w = new Worker("ticker.js"); this.w.onmessage = fn; this.w.postMessage(ms); }
  stop() { this.w.terminate(); }
}

// ---------- 保存フォルダ (ハンドルを IndexedDB に記憶) ----------
function idb(mode, fn) {
  return new Promise((res, rej) => {
    const o = indexedDB.open("chrome-recorder", 1);
    o.onupgradeneeded = () => o.result.createObjectStore("kv");
    o.onerror = () => rej(o.error);
    o.onsuccess = () => {
      const tx = o.result.transaction("kv", mode), r = fn(tx.objectStore("kv"));
      tx.oncomplete = () => res(r?.result); tx.onerror = () => rej(tx.error);
    };
  });
}
const loadDir = () => idb("readonly", (s) => s.get("dir"));
const RW = { mode: "readwrite" };
async function showDir() { const v = await loadDir().catch(() => null); $("dir").textContent = v ? v.dir.name : "未設定"; }
async function pickDir() {
  const dir = await window.showDirectoryPicker({ id: "chrome-recorder", mode: "readwrite", startIn: "downloads" });
  await idb("readwrite", (s) => s.put({ dir }, "dir"));
  await showDir(); log(`保存フォルダ: ${dir.name}`);
  return dir;
}
// 書き込みできる保存フォルダを返す。無理なら null (例外は出さない)。
// interactive=true (クリック直後) のときだけ、フォルダ選択・許可の確認を出す (クリックなしでは出せないため)
async function folder(interactive) {
  const v = await loadDir().catch(() => null);
  if (!v) {
    if (!interactive) return null;
    try { return await pickDir(); } catch (e) { log(`保存フォルダを選べませんでした: ${errText(e)}`); return null; }
  }
  try { if ((await v.dir.queryPermission(RW)) === "granted") return v.dir; } catch {}
  if (!interactive) return null;
  log(`保存フォルダ「${v.dir.name}」への書き込み許可を確認中 (ブラウザの確認に「許可」で応答してください)`);
  try { if ((await v.dir.requestPermission(RW)) === "granted") return v.dir; } catch (e) { log(`許可の確認に失敗: ${errText(e)}`); }
  log("保存フォルダへの書き込みが許可されませんでした");
  return null;
}
const clicked = () => !!navigator.userActivation?.isActive;
$("chdir").onclick = () => pickDir().catch((e) => log(`エラー: ${errText(e)}`));

// ---------- ファイル ----------
const z2 = (n) => String(n).padStart(2, "0");
function baseName(suffix = "") {
  const d = new Date();
  return `rec_${d.getFullYear()}${z2(d.getMonth() + 1)}${z2(d.getDate())}_${z2(d.getHours())}${z2(d.getMinutes())}${z2(d.getSeconds())}${suffix}`;
}
async function uniqueName(dir, suffix) {
  const base = baseName(suffix);
  for (let i = 1; ; i++) { // 同じ秒に分割した場合は _2, _3… を付ける
    const name = i === 1 ? `${base}.webm` : `${base}_${i}.webm`;
    try { await dir.getFileHandle(name); } catch (e) { if (e.name === "NotFoundError") return name; throw e; }
  }
}
// 逐次書き込みのファイル。close() で確定 (0 バイトなら削除)
async function openFile(dir, suffix) {
  const name = await uniqueName(dir, suffix);
  const w = await (await dir.getFileHandle(name, { create: true })).createWritable();
  // 🤖 AI: 2026-12-18 書き込みをまとめる。WebmCutter はブロック (映像 1 フレーム / 音声 1 パケット) ごとに write() を呼ぶため、
  // そのまま書くと毎秒 16〜26 回のファイル書き込みになっていた (計測)。同じ処理の中で渡された分を 1 回の書き込みにする
  let chain = Promise.resolve(), bytes = 0, err = null, parts = [];
  const flush = () => {
    if (!parts.length) return;
    const blob = new Blob(parts); parts = [];
    chain = chain.then(() => w.write(blob)).catch((e) => { err ??= e; });
  };
  return {
    name, dir,
    write(u8) { if (!u8.length) return; bytes += u8.length; if (!parts.length) queueMicrotask(flush); parts.push(u8); },
    async close() {
      flush(); await chain;
      try { await w.close(); } catch (e) { err ??= e; }
      if (err) log(`エラー: 書き込み ${name}: ${errText(err)}`);
      if (!bytes) { try { await dir.removeEntry(name); } catch {} log(`空のため削除: ${name}`); }
      else log(`保存完了: ${name} (${bytes} bytes)`);
      return bytes;
    },
  };
}
function downloadBlob(parts, name) { // 保存フォルダが使えないときの代わり (ブラウザのダウンロード)
  const url = URL.createObjectURL(new Blob(parts, { type: "video/webm" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 120000);
  log(`ダウンロードで保存: ${name} (${parts.reduce((n, p) => n + p.length, 0)} bytes、ブラウザのダウンロード先)`);
}

// ---------- 画面 (ソース) ----------
const sources = []; // { id, name, stream, tabId, frame, reader, meter, change, prev, playCtx }
let seq = 0;
const live = (s) => s.stream.getVideoTracks().some((t) => t.readyState === "live");
const liveSources = () => sources.filter(live);
function audioHint(surface) {
  return surface === "window" ? "ウィンドウの共有では音声が付きません。音声が必要なら「画面全体」か「タブ」を選び、音声の共有をオンにしてください"
    : "共有ダイアログで音声の共有をオンにしてください";
}
function addSource(stream, tabId = null, title = "") {
  const s = { id: ++seq, name: `screen${seq}`, stream, tabId, title, frame: null, change: 0 };
  sources.push(s);
  const v = stream.getVideoTracks()[0];
  // 映像フレームを受け取り続け、最新の 1 枚だけ持つ (合成・動き判定に使う)
  const vt = v.clone(); s.vclone = vt;
  s.reader = new MediaStreamTrackProcessor({ track: vt }).readable.getReader();
  s.firstFrame = new Promise((res) => {
    (async () => {
      try {
        for (;;) {
          const { value, done } = await s.reader.read(); if (done) break;
          s.frame?.close(); s.frame = value; res();
        }
      } catch {}
      res();
    })();
  });
  attachMeter(s);
  stream.getTracks().forEach((t) => t.addEventListener("ended", () => { if (sources.includes(s) && !live(s)) removeSource(s, "共有が終了"); }));
  const surface = v?.getSettings().displaySurface;
  log(`画面を追加: ${s.name} (${tabId ? "tab" : surface}) video=${stream.getVideoTracks().length} audio=${stream.getAudioTracks().length}`);
  if (!stream.getAudioTracks().length) log(`警告: ${s.name} は音声なし。${audioHint(surface)}`);
  return s;
}
function removeSource(s, why = "削除") {
  const i = sources.indexOf(s); if (i < 0) return;
  sources.splice(i, 1);
  detachMeter(s); differ.postMessage({ drop: s.id });
  try { s.reader.cancel(); } catch {}
  s.vclone.stop(); s.frame?.close(); s.frame = null;
  s.stream.getTracks().forEach((t) => t.stop());
  s.playCtx?.close();
  log(`画面を削除: ${s.name} (${why})`);
  sourcesChanged();
}
// 一覧が変わったときの処理 (状態ごと)
function sourcesChanged() {
  render();
  // 🤖 AI: 2026-12-09 自動開始 ON のまま画面なしで待っている場合 (拡張アイコンから開いた等) は、画面が追加されたら待機へ
  if (state === "idle") run("画面の合成", async () => { await rebuildMixer(); if ($("autoStart").checked && state === "idle" && liveSources().length) await arm(); });
  else if (state === "armed") run("待機のやり直し", async () => { disarmRec(); await rebuildMixer(); if (liveSources().length) await arm(); else { $("autoStart").checked = false; setState("idle"); log("自動録画: 解除 (画面なし)"); } });
  else if (state === "recording" && !liveSources().length) { log("録画中の画面がなくなったため停止"); run("停止", () => stopRecording(false)); }
  // 録画中に一部を削除した場合は、その場所を黒で録画し続ける
}
function renderSources() {
  const ul = $("sources"); ul.textContent = "";
  const el = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls, textContent: text });
  for (const s of sources) {
    const li = document.createElement("li"), v = s.stream.getVideoTracks()[0];
    const mk = (cls) => { const m = el("span", `meter ${cls}`, ""), i = el("i", "", ""); m.appendChild(i); return [m, i]; };
    const [am, ai] = mk("a"), [vm, vi] = mk("v");
    s.meterEl = s.stream.getAudioTracks().length ? ai : null; am.hidden = !s.meterEl; s.changeEl = vi;
    const meters = el("span", "meters", ""); meters.append(am, vm);
    li.append(el("span", "name", s.name), el("span", "meta", `${s.tabId ? "tab" : v?.getSettings().displaySurface ?? ""} · ${s.title || v?.label || ""}`), meters,
      el("span", "badge", s.stream.getAudioTracks().length ? "音声あり" : "音声なし"));
    const x = el("button", "ghost", "×");
    x.title = "削除 (共有を終了)"; x.setAttribute("aria-label", `${s.name} を削除`);
    x.onclick = () => removeSource(s); // 🤖 AI: いつでも削除できる (録画中はその場所が黒になる。最後の 1 つなら停止して保存)
    li.appendChild(x); ul.appendChild(li);
  }
}

// ---------- 画面の取得 ----------
const displayMedia = () => navigator.mediaDevices.getDisplayMedia({
  video: { frameRate: fps(), displaySurface: "monitor" }, // 共有ダイアログで「画面全体」を初期選択
  audio: true, systemAudio: "include",
});
// 右クリックしたタブを共有ダイアログなしで取得 (tabCapture)。取得中は元のタブが消音になるため、ここで再生して聞こえるようにする
async function captureTab(tabId) {
  const id = await chrome.tabCapture.getMediaStreamId({ targetTabId: tabId });
  const src = { chromeMediaSource: "tab", chromeMediaSourceId: id };
  const t = await chrome.tabs.get(tabId), r = devicePixelRatio || 1; // 録画サイズ = タブの表示サイズ (指定しないと上限値まで拡大される)
  const stream = await navigator.mediaDevices.getUserMedia({
    video: { mandatory: { ...src, maxFrameRate: fps(), maxWidth: Math.round(t.width * r), maxHeight: Math.round(t.height * r) } },
    audio: { mandatory: src },
  });
  let playCtx = null;
  if (stream.getAudioTracks().length) {
    playCtx = new AudioContext();
    playCtx.createMediaStreamSource(stream).connect(playCtx.destination);
    playCtx.resume().catch(() => {});
    setTimeout(() => { if (playCtx.state !== "running") log("注意: タブの音をこのページで再生できていません (録音には影響なし)。録画ページを一度クリックすると再生されます"); }, 1500);
  }
  return { stream, playCtx, title: t.title };
}
// 🤖 AI: 2026-12-18 ユーザー要望「自分のマイクの声が録音されない」→ 同日指示「マイクのチェック不要。常時マイクを拾え」:
// 録画ページを開いたらマイク (getUserMedia) を取得し、常に画面の音声と混ぜて録音する。取得できなければログに出して画面の音声だけで続ける
let mic = null; // { stream, meter, meterEl }
async function openMic() {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const t = stream.getAudioTracks()[0];
  mic = { stream, meterEl: $("micMeter").firstElementChild };
  mctx ??= new AudioContext(); mctx.resume().catch(() => {});
  if (!master) { master = mctx.createAnalyser(); master.fftSize = 1024; masterBuf = new Float32Array(1024); }
  const src = mctx.createMediaStreamSource(stream), an = mctx.createAnalyser(); an.fftSize = 1024;
  src.connect(an); src.connect(master); // 音量グラフ・自動開始/停止の判定にも入る
  mic.meter = { src, an, buf: new Float32Array(1024) };
  t.addEventListener("ended", () => {
    if (mic?.stream !== stream) return;
    src.disconnect(); mic = null; $("micBox").classList.add("off");
    log("警告: マイクが使えなくなりました (デバイスの切断など)。録画ページを開き直すと再取得します");
    if (state !== "recording") sourcesChanged();
  });
  $("micBox").classList.remove("off");
  log(`マイク: ${t.label || "既定のマイク"}`);
  sourcesChanged(); // 待機中・停止中は合成 (音声) を作り直す
}
// 録画開始前の合成で待つ (開いた直後の右クリック録画などでマイクが間に合わないことを防ぐ。許可の確認中は最大 3 秒)
const micReady = new Promise((res) => setTimeout(res, 0)).then(() => openMic()).catch((e) => {
  $("micBox").classList.add("off");
  log(`警告: マイクを取得できません (${errText(e)})。画面の音声だけを録音します。マイクの許可はアドレスバーのアイコンまたはサイトの設定で変更`);
});
$("addScreen").onclick = () => run("画面の追加", async () => {
  const stream = await displayMedia();
  // 🤖 AI: 2026-12-18 同じ画面を 2 回追加すると両方の映像が止まる (Edge 158 で確認: 同じ「画面全体」を 2 回共有すると、受け取るフレームが 3 秒間 1 枚のまま更新されない。
  // 変更前のコードでも同じ。別々のタブ 2 つでは止まらない) ため、追加済みの画面は追加しない。同じかどうかは映像トラックの名前 (例 screen:0:0) で見る
  const label = stream.getVideoTracks()[0]?.label;
  if (label && sources.some((s) => live(s) && s.stream.getVideoTracks()[0]?.label === label)) {
    stream.getTracks().forEach((t) => t.stop());
    log(`追加済みの画面です (${label})。同じ画面を 2 回共有すると映像が止まるため、追加しません`);
    return;
  }
  addSource(stream); sourcesChanged();
});

// ---------- 合成 (Mixer) ----------
class Mixer {
  static async create(list) {
    const m = new Mixer();
    await Promise.all(list.map((s) => Promise.race([s.firstFrame, new Promise((r) => setTimeout(r, 3000))])));
    m.slots = list.map((s) => {
      const st = s.stream.getVideoTracks()[0]?.getSettings() || {};
      const w = s.frame?.displayWidth || st.width || 1280, h = s.frame?.displayHeight || st.height || 720;
      return { s, w, h };
    });
    const W = m.slots.reduce((n, x) => n + x.w, 0), H = Math.max(...m.slots.map((x) => x.h));
    m.canvas = new OffscreenCanvas(W, H); m.g = m.canvas.getContext("2d");
    m.gen = new MediaStreamTrackGenerator({ kind: "video" }); m.writer = m.gen.writable.getWriter();
    m.draw(); m.ticker = new Ticker(1000 / fps(), () => m.draw());
    // 音声: 1 本ならそのまま、複数なら混ぜる
    const audios = [...list.flatMap((s) => s.stream.getAudioTracks()), ...(mic ? mic.stream.getAudioTracks() : [])].filter((t) => t.readyState === "live"); // 🤖 AI: マイクも混ぜる
    m.mic = mic;
    let audio = audios[0] || null;
    if (audios.length > 1) {
      m.ac = new AudioContext(); const dest = m.ac.createMediaStreamDestination();
      audios.forEach((t) => m.ac.createMediaStreamSource(new MediaStream([t])).connect(dest));
      await Promise.race([m.ac.resume(), new Promise((r) => setTimeout(r, 1000))]);
      if (m.ac.state === "running") audio = dest.stream.getAudioTracks()[0];
      else log(`警告: 音声を混ぜられません (AudioContext=${m.ac.state})。${list.find((s) => s.stream.getAudioTracks()[0] === audios[0])?.name ?? "マイク"} の音声だけ録音します`);
    }
    m.stream = new MediaStream(audio ? [m.gen, audio] : [m.gen]);
    m.list = list;
    $("preview").srcObject = new MediaStream([m.gen]); $("preview").hidden = false;
    log(`合成: ${list.map((s) => s.name).join(", ")} (${W}x${H}, ${fps()} fps, 音声 ${audios.length ? (audios.length > 1 && audio !== audios[0] ? `${audios.length} 本を合成` : "1 本") : "なし"}${m.mic ? "、マイク含む" : ""})`);
    return m;
  }
  // 🤖 AI: 2026-12-18 画面が 1 つで大きさが枠と同じなら、キャンバスに描かない (direct)。新しいフレームが来たときだけ画素を自前のバッファへコピーし (grab)、
  // 毎回そのバッファから VideoFrame を作って渡す。画面が複数・大きさが変わった・画面を削除した (黒) 場合は従来どおりキャンバスに描く (paint)。
  // 計測 (Edge 158、1920x1080・I420、1 枚あたり): キャンバスに描いて作る 11〜24ms / バッファから作る 2.0〜2.3ms。
  // 採用しなかった方法 (実験、5〜6 秒・10 fps):
  // - 元のフレームを時刻だけ変えて渡す (0.05ms): 画面が静止して同じフレームが続くと MediaRecorder がほとんど捨てる (48 枚渡して 11 枚・キーフレーム 1)。
  //   キーフレームが来ず、ファイルの書き出し開始・分割が止まった。バッファから作ったフレームの複製でも同じ (58 枚渡して 11 枚)
  // - 動いているときは元のフレーム、静止中はキャンバス: 形式 (I420 / RGBA) が切り替わるたびに録画側が作り直しになる (40 枚渡して 33 枚・キーフレーム 12、最大間隔 524ms)
  // 全部を同じ作り方にすると 56 枚渡して 56 枚・キーフレーム 3 (2 秒ごと)
  soloFrame() {
    if (this.noDirect || this.slots.length !== 1) return null;
    const { s, w, h } = this.slots[0], f = sources.includes(s) ? s.frame : null;
    return f && f.displayWidth === w && f.displayHeight === h ? f : null;
  }
  async grab(f) { // フレームの画素を自前のバッファ (pix) へコピー。読み取り中に元のフレームが閉じられてもよいよう複製してから読む
    const c = f.clone();
    try {
      const size = c.allocationSize();
      if (!this.pix || this.pix.length !== size) this.pix = new Uint8Array(size);
      const layout = await c.copyTo(this.pix);
      this.pixInit = { format: c.format, codedWidth: c.codedWidth, codedHeight: c.codedHeight, layout, visibleRect: c.visibleRect, displayWidth: c.displayWidth, displayHeight: c.displayHeight, colorSpace: c.colorSpace };
      this.grabbed = f;
    } finally { c.close(); }
  }
  paint() { // 全画面をキャンバスに横並びで描く
    const g = this.g; let x = 0;
    g.fillStyle = "#000"; g.fillRect(0, 0, this.canvas.width, this.canvas.height);
    for (const { s, w, h } of this.slots) {
      const f = sources.includes(s) ? s.frame : null;
      if (f) { try { const k = Math.min(w / f.displayWidth, h / f.displayHeight); g.drawImage(f, x, 0, f.displayWidth * k, f.displayHeight * k); } catch {} }
      x += w;
    }
  }
  draw() {
    const solo = this.soloFrame(); this.direct = !!solo;
    if (!solo) this.paint();
    if (this.busy) return; // 前のフレームの受け渡しが終わっていなければ 1 回飛ばす
    this.busy = true;
    (async () => {
      let vf;
      if (solo) {
        try {
          if (solo !== this.grabbed) await this.grab(solo);
          vf = new VideoFrame(this.pix, { ...this.pixInit, timestamp: Math.round(performance.now() * 1000) });
          this.fails = 0;
        } catch (e) { // 画素を読めない形式などが 3 回続いたら、以後はキャンバスに描く
          if (sources.includes(this.slots[0].s) && (this.fails = (this.fails || 0) + 1) >= 3) { this.noDirect = true; log(`映像を直接読めないため、キャンバス経由で録画します (${errText(e)})`); }
          return;
        }
      } else vf = new VideoFrame(this.canvas, { timestamp: Math.round(performance.now() * 1000) });
      try { await this.writer.write(vf); } finally { vf.close(); }
    })().catch(() => {}).finally(() => { this.busy = false; });
  }
  stop() {
    this.ticker.stop();
    try { this.writer.close(); } catch {}
    this.gen.stop(); this.ac?.close();
  }
}
let mixer = null, mixerSeq = 0;
async function rebuildMixer() {
  const my = ++mixerSeq;
  mixer?.stop(); mixer = null; $("preview").srcObject = null; $("preview").hidden = true;
  const list = liveSources(); if (!list.length) return;
  const m = await Mixer.create(list);
  if (my !== mixerSeq) { m.stop(); return; } // 作成中に作り直しが始まった
  mixer = m;
}
let micWaited = false; // 🤖 AI: 待つのは最初の 1 回だけ (許可の確認に答えないままでも、2 回目以降の開始を 3 秒遅らせない)
async function ensureMixer() {
  if (!micWaited) { await Promise.race([micReady, new Promise((r) => setTimeout(r, 3000))]); micWaited = true; }
  const list = liveSources();
  if (!mixer || mixer.mic !== mic || mixer.list.length !== list.length || mixer.list.some((s, i) => s !== list[i])) await rebuildMixer();
  if (!mixer) throw new DOMException("共有中の画面がありません", "NotFoundError");
}

// ---------- 録画 (1 本の MediaRecorder + WebmCutter) ----------
class Recording {
  constructor(stream, keepMs, overlapMs = OVERLAP_MS) {
    this.cut = new WebmCutter(); this.cut.keepMs = keepMs; this.cut.overlapMs = overlapMs;
    const mime = ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm"].find((x) => MediaRecorder.isTypeSupported(x));
    this.mr = new MediaRecorder(stream, { mimeType: mime, videoKeyFrameIntervalDuration: KEY_MS }); // 🤖 AI: videoKeyFrameIntervalDuration は W3C MediaStream Recording 仕様のオプション (Firefox / WebKit は未実装)
    this.chain = Promise.resolve(); this.file = null;
    this.mr.ondataavailable = (e) => {
      if (!e.data.size) return;
      this.chain = this.chain.then(async () => this.cut.push(new Uint8Array(await e.data.arrayBuffer())))
        .catch((err) => log(`エラー: 録画データ: ${errText(err)}`));
    };
    this.stopped = new Promise((r) => { this.mr.onstop = r; });
    this.mr.start(1000);
    this.mime = mime;
  }
  span() { return this.cut.span(); }
  keepAll() { this.cut.keepMs = Infinity; }
  attach(file) { this.file = file; this.chain = this.chain.then(() => { this.cut.open((u8) => file.write(u8)); }); return this.chain; }
  // 次のキーフレームから file へ切り替え、前のファイルを返す
  async split(file) {
    await this.chain;
    this.splitPending = true;
    const old = await Promise.race([this.cut.cut((u8) => file.write(u8)), this.stopped.then(() => undefined)]);
    this.splitPending = false;
    if (old === undefined) return undefined; // 切り替え前に停止した
    const prev = this.file; this.file = file; return prev;
  }
  async stop() {
    // 🤖 AI: 2026-12-18 分割の切り替え待ち中に停止したら、先に切り替えを取り消す。取り消さないと、停止時の最後のデータにキーフレームがあった場合に
    // 新しいファイルへ切り替わり、閉じかけのファイルへ書こうとして失敗していた (ログ「Cannot write to a closing writable stream」を確認)
    if (this.splitPending) this.cut.cancelCut();
    if (this.mr.state !== "inactive") { try { this.mr.requestData(); } catch {} this.mr.stop(); }
    await this.stopped; await this.chain; this.cut.cancelCut();
  }
  discard() { this.mr.ondataavailable = null; if (this.mr.state !== "inactive") this.mr.stop(); }
  bufferParts() { const parts = []; this.cut.open((u8) => parts.push(u8)); return parts; } // 停止後、書き出していない分を取り出す
}

// ---------- 状態と画面表示 ----------
let state = "idle"; // idle | starting | armed | recording | stopping
let rec = null;     // Recording (armed / recording)
let sess = null;    // 録画中 { auto, armTime, t0, pending, splitting, quiet, file }
let armTime = null, cancelStart = false;
function setState(s) { state = s; render(); }
function render() {
  const st = $("start"), sp = $("stop");
  const recOn = state === "recording";
  let label = '<span class="rec-mark">&#x23FA;&#xFE0E;</span> 録画', title = "録画開始";
  if (state === "starting") { label = "開始中…"; title = "開始処理中 (停止で取り消し)"; }
  else if (state === "stopping") { label = "保存中…"; title = "保存中"; }
  else if (recOn && sess?.pending) { label = "📁 保存を許可"; title = "保存フォルダへの書き込みを許可して、録画データを保存する"; }
  else if (recOn) { label = '<span class="rec-mark">&#x23FA;&#xFE0E;</span> 分割'; title = "ここまでを保存し、新しいファイルで録画を続ける"; }
  else if (state === "armed") title = "待機中のバッファから録画開始";
  st.innerHTML = label; st.title = title; st.setAttribute("aria-label", title);
  st.disabled = state === "starting" || state === "stopping" || (recOn && !!sess?.splitting);
  st.classList.toggle("primary", !recOn || !!sess?.pending); st.classList.toggle("split", recOn && !sess?.pending);
  sp.disabled = !(state === "starting" || state === "armed" || recOn);
  sp.title = state === "starting" ? "開始を取り消す" : state === "armed" ? "自動録画の待機を解除" : "停止して保存";
  $("addScreen").disabled = !(state === "idle" || state === "armed");
  $("fps").disabled = $("rotate").disabled = !(state === "idle" || state === "armed");
  renderSources(); renderStatus();
}
function renderStatus() {
  const st = $("status"); let text = "";
  if (state === "recording" && sess) { const s = Math.floor((Date.now() - sess.t0) / 1000); text = `REC ${z2(Math.floor(s / 60))}:${z2(s % 60)}`; }
  else if (state === "armed") text = "待機中";
  else if (state === "stopping") text = "保存中…";
  else if (state === "starting") text = "開始中…";
  st.textContent = text; st.classList.toggle("on", state === "recording");
  document.title = text ? `${text} | Chrome Rec` : "Chrome Rec";
  setFavicon(state === "recording");
}
function setFavicon(rec) { // 録画中だけファビコンを赤丸に
  let link = document.querySelector("link[rel=icon]");
  if (rec === !!link?.dataset.rec) return;
  link?.remove(); link = document.createElement("link"); link.rel = "icon";
  if (rec) {
    const c = document.createElement("canvas"); c.width = c.height = 32;
    const g = c.getContext("2d"); g.fillStyle = "#e00"; g.beginPath(); g.arc(16, 16, 13, 0, Math.PI * 2); g.fill();
    link.href = c.toDataURL("image/png"); link.dataset.rec = "1";
  } else link.href = "data:,";
  document.head.appendChild(link);
}
// 処理の実行: エラーはログへ。10 秒たっても終わらなければどこで止まっているかをログに出す
let busyCount = 0;
async function run(label, fn) {
  busyCount++;
  const watch = setTimeout(() => log(`警告: 「${label}」が 10 秒以上終わりません (状態: ${state})`), 10000);
  try { return await fn(); }
  catch (e) {
    log(`エラー: ${label}: ${errText(e)}`);
    if (state === "starting") {
      rec?.discard(); rec = null; sess = null; setState("idle");
      // 🤖 AI: 2026-12-07 待機中の右クリック録画が失敗・取消された場合、チェック ON のまま idle に残らないよう待機へ戻す (画面がなければ arm() がチェックを外す)
      if ($("autoStart").checked) { log("自動録画: 待機に戻ります"); run("自動録画の待機", arm); }
    }
  } finally { clearTimeout(watch); busyCount--; render(); }
}

// ---------- 録画の開始・分割・停止 ----------
const elapsedSuffix = (t0) => { if (!t0) return ""; const s = Math.max(0, Math.floor((Date.now() - t0) / 1000)); return `_${z2(Math.floor(s / 60))}${z2(s % 60)}`; };
function checkCancel() { if (cancelStart) { cancelStart = false; throw new DOMException("取り消しました", "AbortError"); } }

// 録画開始 (待機中ならそのバッファから)。保存フォルダが使えなければメモリにためて「📁 保存を許可」を出す
async function beginRecording(auto) {
  if (!rec) rec = new Recording(mixer.stream, Infinity);
  rec.keepAll();
  const span = rec.span();
  sess = { auto, armTime: auto ? armTime : null, t0: Date.now(), pending: true, splitting: false, quiet: 0, file: null };
  setState("recording");
  recHist.fill(true, Math.max(0, LEVEL_N - Math.round(span / LEVEL_MS))); // グラフのハイライトはバッファの先頭から
  log(`${auto ? `${actCause}検知` : "録画開始"}${span ? `: 先頭 ${(span / 1000).toFixed(1)} 秒分のバッファから` : ""} (${rec.mime})`);
  const dir = await folder(clicked());
  if (dir) await attachFile(dir);
  else await askSave();
}
async function attachFile(dir) {
  try {
    const file = await openFile(dir, sess.armTime ? elapsedSuffix(sess.armTime) : "");
    await rec.attach(file);
    sess.file = file; sess.pending = false;
    log(`保存先: ${dir.name}\\${file.name}`);
  } catch (e) { log(`エラー: ファイルを作れません: ${errText(e)}`); await askSave(); }
  render();
}
async function askSave() {
  sess.pending = true; render();
  log("保存フォルダの書き込み許可が必要です。「📁 保存を許可」を押してください (録画はメモリで続けています)");
  try { const t = await chrome.tabs.getCurrent(); await chrome.tabs.update(t.id, { active: true }); } catch {} // 録画ページを前面へ
}
async function grantSave() {
  if (state !== "recording" || !sess?.pending) return;
  const dir = await folder(true);
  if (dir) await attachFile(dir);
}
async function split() {
  const s = sess; if (state !== "recording" || !s || s.pending || s.splitting) return;
  s.splitting = true; render();
  try {
    const file = await openFile(s.file.dir, s.armTime ? elapsedSuffix(s.armTime) : "");
    const old = await rec.split(file);
    if (old === undefined) { await file.close(); return; }
    s.file = file; s.t0 = Date.now(); s.quiet = 0;
    log(`分割: ${old.name} を保存し、${file.name} へ録画`);
    await old.close();
  } finally { s.splitting = false; render(); }
}
async function stopRecording(rearm) {
  if (state !== "recording") return;
  setState("stopping"); log("停止: 保存中…");
  // 🤖 AI: 2026-12-04 途中で例外が出ても「保存中」のまま残らないよう、finally で idle に戻す (例外は run() がログに出す)
  const r = rec;
  try {
    if (sess.pending) { const dir = await folder(clicked()); if (dir) await attachFile(dir); }
    rec = null;
    await r.stop();
    if (sess.file) await sess.file.close();
    else { const parts = r.bufferParts(); if (parts.length) downloadBlob(parts, `${baseName()}.webm`); else log("録画データがありません"); }
  } finally {
    r.discard(); rec = null; sess = null; // 失敗時も MediaRecorder を止める (停止済みなら何もしない)
    setState("idle");
  }
  await rebuildMixer(); // 録画中に削除した画面を反映
  // 🤖 AI: 2026-12-03 ユーザー指示「自動停止なら自動開始を ON、手動停止なら OFF」
  if (rearm) { if (!$("autoStart").checked) { $("autoStart").checked = true; log("自動録画: ON (自動停止したため)"); } await arm(); } // 無音で自動終了 → 待機へ
  else if ($("autoStart").checked) { $("autoStart").checked = false; log("自動録画: 解除 (手動で停止したため)"); }
}
// ⏺: 状態に応じて 録画開始 / 待機バッファから開始 / 分割 / 保存の許可
$("start").onclick = () => {
  mctx?.resume().catch(() => {});
  if (state === "recording") return sess?.pending ? run("保存の許可", grantSave) : run("分割", split);
  if (state === "armed") return run("録画開始", () => beginRecording(false));
  if (state !== "idle") return;
  run("録画開始", async () => {
    cancelStart = false; setState("starting");
    if (!liveSources().length) { addSource(await displayMedia()); checkCancel(); } // 画面がなければ共有ダイアログで 1 つ追加
    await ensureMixer(); checkCancel();
    await beginRecording(false);
  });
};
// ■: 開始の取り消し / 待機の解除 / 停止して保存
$("stop").onclick = () => {
  if (state === "starting") { cancelStart = true; log("開始を取り消します"); return; }
  if (state === "armed") { $("autoStart").checked = false; disarm(); return; }
  if (state === "recording") run("停止", () => stopRecording(false));
};

// ---------- 自動録画 (音・画面の動きで開始 / 無音・静止 30 秒で停止) ----------
async function arm() {
  if (state !== "idle") return;
  if (!liveSources().length) { log("自動録画: 画面を追加してください"); $("autoStart").checked = false; return; }
  await ensureMixer();
  rec = new Recording(mixer.stream, PRE_MS); armTime = Date.now();
  // 🤖 AI: 2026-12-04 ユーザー指示「自動開始は実際に変化が発生した時点からのキューを含めて録画」。
  // 判定を待機開始時にリセットし、待機中に新たに 1 秒続いた音・動きだけで開始する
  // (以前は音が止まって 30 秒以内だと「音あり」が残り、待機した瞬間にバッファなしで録画が始まっていた)
  hasSound = hasMotion = false; runAbove = mAbove = 0; runActive = 0;
  setState("armed"); log("自動録画: 待機中 (音または画面の動きで録画を開始)");
}
function disarmRec() { rec?.discard(); rec = null; }
function disarm() { if (state !== "armed") return; disarmRec(); armTime = null; setState("idle"); log("自動録画: 解除"); }
$("autoStart").onchange = () => { if ($("autoStart").checked) run("自動録画の待機", arm); else disarm(); };

// ---------- 音声レベル・画面の変化量・グラフ ----------
const LEVEL_N = 600, LEVEL_MS = 50; // 30 秒分
const ON_TICKS = 1000 / LEVEL_MS, OFF_TICKS = 30000 / LEVEL_MS; // 「音あり」1 秒連続 / 「音なし」30 秒連続
let soundLv = Math.min(1, Math.max(0.01, Number(pref.get("soundLv", (-45 + 60) / 60)) || 0.25));
let changeLv = (() => { const v = Number(pref.get("changeLv", 0.02)); return v > 0 && v <= 1 ? v : 0.02; })();
const lvHist = new Array(LEVEL_N).fill(0), sndHist = new Array(LEVEL_N).fill(false);
const chHist = new Array(LEVEL_N).fill(0), motHist = new Array(LEVEL_N).fill(false), recHist = new Array(LEVEL_N).fill(false);
let hasSound = false, runAbove = 0, runBelow = 0, hasMotion = false, mAbove = 0, mBelow = 0, change = 0, tickN = 0;
// 🤖 AI: 2026-12-04 ユーザー指示「どちらかのレベルが閾値を超えてからカウント開始」: 自動開始の判定は音声・画面を合わせた 1 本のカウント。
// 音量 ≥ 音声しきい値 または 変化量 ≥ 動きしきい値 の tick が続いた数 (runActive)。1 秒 (ON_TICKS) 続いたら開始。actCause = カウントを始めたきっかけ
let runActive = 0, actCause = "";
const MOTION_ON = 4, MOTION_OFF = 120, CHANGE_EVERY = 5; // 変化量は 250ms ごと: 1 秒連続で「動きあり」、30 秒連続で「動きなし」
let mctx = null, master = null, masterBuf = null;
const scaleCh = (v) => Math.sqrt(Math.min(1, Math.max(0, v)));
const toLevel = (buf) => { let sum = 0; for (const x of buf) sum += x * x; const db = 20 * Math.log10(Math.sqrt(sum / buf.length) || 1e-9); return Math.min(1, Math.max(0, (db + 60) / 60)); };
// 🤖 AI: 2026-12-18 変化量の計算は Worker (framediff.js) で行う (計算の内容は従来と同じ: 96x54 に縮小し、前回と比べて RGB の差の合計が 48 を超えた画素の割合)。
// 録画ページ側で行うと 1 回 8〜20ms かかり (計測、1920x1080)、毎秒 8 回で操作や録画の処理を止めていた。
// id = "all" (合成した全体) または画面の id。結果は少し遅れて届き、change / s.change を更新する
const differ = new Worker("framediff.js"), diffBusy = new Set();
let diffAll = false; // Worker が "all" の前回画素を持っているか
function requestDiff(id, make) {
  if (diffBusy.has(id)) return; // 前回の結果がまだ届いていなければ 1 回飛ばす
  let f; try { f = make(); } catch { return; }
  diffBusy.add(id); differ.postMessage({ id, frame: f }, [f]);
}
differ.onmessage = (e) => {
  const { id, frac } = e.data; diffBusy.delete(id);
  if (frac === null) return;
  if (id === "all") { change = frac; return; }
  const s = sources.find((x) => x.id === id); if (!s) return;
  s.change = frac;
  if (mixer?.direct && mixer.slots[0].s === s) change = frac; // 画面 1 つをそのまま録画しているときは、その画面の変化量 = 全体の変化量
};
function attachMeter(s) {
  $("levelPanel").hidden = false;
  const tracks = s.stream.getAudioTracks(); if (!tracks.length) return;
  mctx ??= new AudioContext(); mctx.resume().catch(() => {});
  if (!master) { master = mctx.createAnalyser(); master.fftSize = 1024; masterBuf = new Float32Array(1024); }
  const src = mctx.createMediaStreamSource(new MediaStream(tracks)), an = mctx.createAnalyser(); an.fftSize = 1024;
  src.connect(an); src.connect(master);
  s.meter = { src, an, buf: new Float32Array(1024) };
}
function detachMeter(s) {
  if (s.meter) { s.meter.src.disconnect(); s.meter = null; }
  if (sources.length) return;
  for (const a of [lvHist, chHist]) a.fill(0);
  for (const a of [sndHist, motHist, recHist]) a.fill(false);
  hasSound = hasMotion = false; runAbove = runBelow = mAbove = mBelow = runActive = 0; change = 0; differ.postMessage({ drop: "all" }); diffAll = false;
  $("levelPanel").hidden = true;
}
function tick() {
  tickN++;
  const shown = !document.hidden; // 🤖 AI: 2026-12-18 棒・グラフ・数値の更新は録画ページが見えているときだけ (裏のタブでは判定と録画だけ続ける)
  if (shown) {
    if (mic?.meter) { mic.meter.an.getFloatTimeDomainData(mic.meter.buf); mic.meterEl.style.transform = `scaleX(${toLevel(mic.meter.buf)})`; }
    for (const s of sources) if (s.meter && s.meterEl) { s.meter.an.getFloatTimeDomainData(s.meter.buf); s.meterEl.style.transform = `scaleX(${toLevel(s.meter.buf)})`; }
  }
  if (tickN % CHANGE_EVERY === 0) {
    // 全体の変化量: 画面 1 つをそのまま録画している間はその画面の結果を使う (同じ映像を 2 回計算しない)。合成しているときはキャンバスを調べる
    if (mixer && !mixer.direct) { diffAll = true; requestDiff("all", () => new VideoFrame(mixer.canvas, { timestamp: 0 })); }
    else if (diffAll) { diffAll = false; differ.postMessage({ drop: "all" }); } // 合成に戻ったとき、古い画素と比べない
    for (const s of sources) {
      if (s.frame) requestDiff(s.id, () => s.frame.clone());
      if (shown && s.changeEl) s.changeEl.style.transform = `scaleX(${scaleCh(s.change)})`;
    }
    if (change >= changeLv) { mAbove++; mBelow = 0; } else { mBelow++; mAbove = 0; }
    if (!hasMotion && mAbove >= MOTION_ON) hasMotion = true; else if (hasMotion && mBelow >= MOTION_OFF) hasMotion = false;
  }
  let lv = 0;
  if (master && (sources.some((s) => s.meter) || mic?.meter)) { master.getFloatTimeDomainData(masterBuf); lv = toLevel(masterBuf); }
  if (lv >= soundLv) { runAbove++; runBelow = 0; } else { runBelow++; runAbove = 0; }
  if (!hasSound && runAbove >= ON_TICKS) hasSound = true; else if (hasSound && runBelow >= OFF_TICKS) hasSound = false;
  for (const [a, v] of [[lvHist, lv], [sndHist, hasSound], [chHist, change], [motHist, hasMotion], [recHist, state === "recording"]]) { a.push(v); a.shift(); }
  const sOn = lv >= soundLv, vOn = change >= changeLv;
  if (sOn || vOn) { if (!runActive) actCause = sOn ? "音声" : "画面の動き"; runActive++; } else runActive = 0;
  if (state === "armed" && !busyCount && runActive >= ON_TICKS) run("自動録画の開始", () => beginRecording(true));
  if (state === "recording" && sess) {
    sess.quiet = (sOn || vOn) ? 0 : sess.quiet + 1; // 録画開始 (またはファイル切替) からの連続の無音・静止
    if ($("autoStop").checked && sess.quiet >= OFF_TICKS && !busyCount) run("自動停止", () => stopRecording(true));
    const r = rotateMs();
    if (r && !sess.pending && !sess.splitting && !busyCount && Date.now() - sess.t0 >= r) run("自動分割", split);
  }
  if (tickN % 20 === 0) renderStatus();
  if (shown && sources.length) { drawLevel(); if (tickN % 2 === 0) renderLevels(lv, sOn, vOn); }
}
// 🤖 AI: 2026-12-04 ユーザー指示「音声と画面両方のレベルを表示」: 現在の音量・変化量 (しきい値以上は太字) とカウント
function renderLevels(lv, sOn, vOn) {
  const set = (id, text, on) => { const el = $(id); el.textContent = text; el.classList.toggle("over", on); };
  set("curSound", `${Math.round(lv * 100)}%`, sOn);
  set("curChange", `${(change * 100).toFixed(1)}%`, vOn);
  let c = "";
  if (state === "armed") c = runActive ? `開始まで ${(runActive * LEVEL_MS / 1000).toFixed(1)} / ${ON_TICKS * LEVEL_MS / 1000} 秒 (${actCause}から)` : "待機中: しきい値を超えるとカウント開始";
  else if (state === "recording" && sess && $("autoStop").checked) c = `無音・静止 ${Math.floor(sess.quiet * LEVEL_MS / 1000)} / ${OFF_TICKS * LEVEL_MS / 1000} 秒で停止`;
  $("count").textContent = c;
}
new Ticker(LEVEL_MS, tick);
// 🤖 AI: 2026-12-18 色 (CSS 変数) は配色 (ライト / ダーク) が変わったときだけ、キャンバスの大きさは表示の大きさが変わったときだけ読み直す。
// 以前は毎回 (毎秒 20 回) getComputedStyle と大きさの再設定 (消去と再確保、レイアウトの再計算を伴う) をしていた
let lvColors = null, lvSize = null;
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { lvColors = null; });
new ResizeObserver(() => { lvSize = null; }).observe($("level"));
function drawLevel() {
  const c = $("level"), g = c.getContext("2d"), dpr = devicePixelRatio;
  if (!lvColors) { const cs = getComputedStyle(document.documentElement); lvColors = { rec: cs.getPropertyValue("--rec-bg"), a: cs.getPropertyValue("--audio"), v: cs.getPropertyValue("--video") }; }
  if (!lvSize || lvSize.dpr !== dpr) { lvSize = { w: Math.round(c.clientWidth * dpr), h: Math.round(c.clientHeight * dpr), dpr }; c.width = lvSize.w; c.height = lvSize.h; }
  const { w, h } = lvSize, bw = w / LEVEL_N, th = 3 * dpr;
  if (!w || !h) return;
  const runs = (arr, fn) => { for (let i = 0; i < LEVEL_N; i++) { if (!arr[i]) continue; let j = i; while (j < LEVEL_N && arr[j]) j++; fn(i * bw, (j - i) * bw); i = j; } }; // true が続く区間ごと
  g.clearRect(0, 0, w, h);
  g.fillStyle = lvColors.rec; // 録画中の時間帯は薄いオレンジの背景
  runs(recHist, (x, len) => g.fillRect(x, 0, len, h));
  const hline = (y, on, color) => { // しきい値の細線。判定中 (on) の区間は太線
    g.fillStyle = color; runs(on, (x, len) => g.fillRect(x, y - th / 2, len, th));
    g.strokeStyle = color; g.lineWidth = dpr; g.beginPath(); g.moveTo(0, y); g.lineTo(w, y); g.stroke();
  };
  const line = (arr, color, f) => {
    g.strokeStyle = color; g.lineWidth = 1.5 * dpr; g.lineJoin = "round"; g.beginPath();
    arr.forEach((v, i) => { const x = (i + 0.5) * bw, y = h - Math.min(1, f(v)) * (h - g.lineWidth) - g.lineWidth / 2; i ? g.lineTo(x, y) : g.moveTo(x, y); });
    g.stroke();
  };
  const ca = lvColors.a, cv = lvColors.v;
  hline(h * (1 - soundLv), sndHist, ca); line(lvHist, ca, (v) => v);
  hline(h * (1 - scaleCh(changeLv)), motHist, cv); line(chHist, cv, scaleCh);
}
// しきい値: 数値入力と、グラフの上下ドラッグ (音声)
function setupThresholds() {
  const c = $("level");
  const sync = () => {
    $("soundPct").value = Math.round(soundLv * 100); $("changePct").value = +(changeLv * 100).toFixed(1);
    c.title = `緑線: 音量 / 青線: 画面の変化 (%、縦軸は平方根) / 緑の細い横線: 音声判定しきい値 ${Math.round(soundLv * 100)}% (上下ドラッグで調整) / 青の細い横線: 動き判定しきい値 ${+(changeLv * 100).toFixed(1)}%`;
  };
  const apply = () => {
    const sp = Number($("soundPct").value), cp = Number($("changePct").value);
    if ($("soundPct").value !== "" && sp >= 1 && sp <= 100) { soundLv = sp / 100; pref.set("soundLv", soundLv); }
    if ($("changePct").value !== "" && cp > 0 && cp <= 100) { changeLv = cp / 100; pref.set("changeLv", changeLv); }
    drawLevel();
  };
  for (const id of ["soundPct", "changePct"]) { $(id).addEventListener("input", apply); $(id).addEventListener("change", sync); }
  const fromY = (y) => { const r = c.getBoundingClientRect(); soundLv = Math.min(1, Math.max(0.01, r.height ? 1 - (Math.min(r.bottom, Math.max(r.top, y)) - r.top) / r.height : soundLv)); pref.set("soundLv", soundLv); sync(); drawLevel(); };
  c.addEventListener("pointerdown", (e) => {
    c.setPointerCapture(e.pointerId); fromY(e.clientY);
    const mv = (ev) => fromY(ev.clientY), up = () => { c.removeEventListener("pointermove", mv); c.removeEventListener("pointerup", up); c.removeEventListener("pointercancel", up); };
    c.addEventListener("pointermove", mv); c.addEventListener("pointerup", up); c.addEventListener("pointercancel", up);
  });
  sync();
}

// ---------- 右クリックメニュー「Record」 ----------
// 右クリックしたタブを一覧に加え (共有中ならそのまま使う)、一覧の全画面で録画を始める。録画中・保存中は何もしない
function recordTab(tabId) {
  if (state === "starting" || state === "recording" || state === "stopping") { log("右クリックメニュー: 録画中のため無視しました"); return; }
  if (!tabId) { log("右クリックメニュー: このページ自体は録画できません。⏺ を押して共有する画面を選んでください"); return; }
  run("右クリックからの録画開始", async () => {
    const wasArmed = state === "armed"; cancelStart = false; setState("starting");
    log(`右クリックメニューから録画開始: tabId=${tabId}`);
    if (!sources.some((s) => s.tabId === tabId && live(s))) {
      const { stream, playCtx, title } = await captureTab(tabId);
      const s = addSource(stream, tabId, title); s.playCtx = playCtx;
      checkCancel();
    }
    if (wasArmed) disarmRec();
    await ensureMixer(); checkCancel();
    await beginRecording(false);
  });
}
// ---------- 拡張アイコン ----------
// 🤖 AI: 2026-12-09 ユーザー指示「アイコンから開いた場合は自動開始を有効にし、可能なら開いていたタブを録画対象とする」。
// 開いていたタブ (tabId) を一覧に加え (取得できなければ加えずに続行)、自動開始を ON にして待機する。録画中・保存中は何もしない
function armTab(tabId) {
  if (state !== "idle" && state !== "armed") { log("拡張アイコン: 録画中のため自動開始の設定は変更しません"); return; }
  run("拡張アイコンからの自動録画", async () => {
    if (tabId && !sources.some((s) => s.tabId === tabId && live(s))) {
      try {
        const { stream, playCtx, title } = await captureTab(tabId);
        const s = addSource(stream, tabId, title); s.playCtx = playCtx;
      } catch (e) { log(`拡張アイコン: 開いていたタブを録画対象にできません: ${errText(e)}`); }
    }
    if (state !== "idle" && state !== "armed") return; // 取得中に録画が始まった
    if (state === "armed") { disarmRec(); armTime = null; setState("idle"); } // 画面が増えたので待機をやり直す
    if (!$("autoStart").checked) { $("autoStart").checked = true; log("自動録画: ON (拡張アイコンから開いたため)"); }
    if (liveSources().length) await arm();
    else log("自動録画: 画面を追加すると待機を始めます");
  });
}
chrome.runtime.onMessage.addListener((m) => { if (m?.cmd === "record") recordTab(m.tabId); else if (m?.cmd === "arm") armTab(m.tabId); });

// ---------- 初期化 ----------
for (const id of ["rotate", "fps"]) {
  const v = pref.get(id, null); if (v !== null) $(id).value = v;
  for (const ev of ["input", "change"]) $(id).addEventListener(ev, () => pref.set(id, $(id).value));
}
$("fps").addEventListener("change", () => { if (state === "idle" || state === "armed") sourcesChanged(); });
document.addEventListener("pointerdown", () => { mctx?.resume().catch(() => {}); for (const s of sources) s.playCtx?.resume().catch(() => {}); });
showDir(); setupThresholds(); render();
{
  const m = location.hash.match(/^#(record|arm)=?(\d*)$/);
  if (m) { window.history.replaceState(null, "", location.pathname); (m[1] === "arm" ? armTab : recordTab)(Number(m[2]) || null); }
}
