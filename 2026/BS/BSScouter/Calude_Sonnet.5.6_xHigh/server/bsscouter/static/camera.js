// 🤖[AI 生成 (Claude)]
// 定点カメラ: 映像を間引いて送り、返った結果を映像に重ねる。
"use strict";

const params = new URLSearchParams(location.search);
const cameraId = params.get("camera") || "default";
const $ = id => document.getElementById(id);
const video = $("video");
const grab = document.createElement("canvas");

let stream = null;
let running = false;
let timer = 0;
let wakeLock = null;
let pressure = "";
let battery = null;
let dropped = 0;
const sent = [];
const metrics = { rtt: 0, hires: 0, frames: 0, errors: 0, last: null };
window.bsscouter = metrics; // 自動テストから参照する

function setStatus(text) {
  $("status").textContent = text;
}

async function post(path, body, type) {
  const response = await fetch(path, { method: "POST", body, headers: { "Content-Type": type } });
  if (!response.ok) throw new Error(`${response.status} ${(await response.text()).slice(0, 120)}`);
  return response.json();
}

function snapshot(longSide) {
  const vw = video.videoWidth, vh = video.videoHeight;
  const scale = longSide ? Math.min(1, longSide / Math.max(vw, vh)) : 1;
  grab.width = Math.round(vw * scale);
  grab.height = Math.round(vh * scale);
  grab.getContext("2d").drawImage(video, 0, 0, grab.width, grab.height);
  return new Promise(resolve => grab.toBlob(resolve, "image/jpeg", longSide ? 0.8 : 0.95));
}

async function sendHires() {
  let blob = null;
  const track = stream && stream.getVideoTracks()[0];
  if (track && "ImageCapture" in window) {
    try {
      blob = await new ImageCapture(track).takePhoto();
      if (blob.type !== "image/jpeg") blob = null;
    } catch (e) {
      blob = null; // 静止画撮影に対応しない端末は映像の原寸を使う
    }
  }
  if (!blob) blob = await snapshot(0);
  const result = await post(`/api/v1/frames?camera=${cameraId}&kind=hires`, blob, "image/jpeg");
  metrics.hires += 1;
  return result;
}

async function step() {
  if (!running) return;
  const started = performance.now();
  let wait = 100;
  try {
    if (video.videoWidth) {
      const blob = await snapshot(Number($("long").value));
      metrics.capture = performance.now() - started;
      const posted = performance.now();
      const result = await post(`/api/v1/frames?camera=${cameraId}`, blob, "image/jpeg");
      metrics.rtt = performance.now() - posted;
      metrics.frames += 1;
      metrics.last = result;
      sent.push(performance.now());
      while (sent.length && performance.now() - sent[0] > 3000) sent.shift();
      drawCards($("overlay"), result.cards, video.videoWidth, video.videoHeight);
      showCards(result);
      setStatus(`送信中 (${cameraId})`);
      if (result.need_hires) await sendHires();
      wait = 100;
      if ($("saver").checked) { // 静止・高負荷・電池残量に応じて間引く
        wait = result.suggested_interval_ms;
        if (pressure === "serious") wait = Math.max(wait, 200);
        if (pressure === "critical") wait = Math.max(wait, 500);
        if (battery && !battery.charging && battery.level < 0.2) wait = Math.max(wait, 500);
      }
    }
  } catch (error) {
    metrics.errors += 1;
    dropped += 1;
    setStatus(`送信失敗: ${error.message}`);
    wait = 1000;
  }
  if (running) timer = setTimeout(step, Math.max(0, wait - (performance.now() - started)));
}

function sendFps() {
  return sent.length > 1 ? (sent.length - 1) * 1000 / (sent[sent.length - 1] - sent[0]) : 0;
}

function showCards(result) {
  const load = pressure === "serious" || pressure === "critical" ? ` / 端末高負荷 (${pressure})` : "";
  $("stats").textContent = `${sendFps().toFixed(1)} fps / 往復 ${metrics.rtt.toFixed(0)} ms / サーバ ${result.timing.total_ms} ms${load}`;
  $("cards").replaceChildren(...result.cards.map(card => {
    const row = document.createElement("tr");
    for (const text of [card.index, card.card_no || "-", STATUS_TEXT[card.status]]) {
      const cell = document.createElement("td");
      cell.textContent = text;
      row.append(cell);
    }
    row.className = `status-${card.status}`;
    return row;
  }));
}

async function report() {
  if (!running) return;
  const body = {
    camera: cameraId, app: "web", device: navigator.userAgent.slice(0, 200),
    send_fps: Number(sendFps().toFixed(1)), rtt_ms: Math.round(metrics.rtt), dropped, hires: metrics.hires,
    video: `${video.videoWidth}x${video.videoHeight}`,
  };
  if (battery) Object.assign(body, { battery: Math.round(battery.level * 100), charging: battery.charging });
  if (pressure) body.thermal = pressure;
  try {
    await post("/api/v1/diag/client", JSON.stringify(body), "application/json");
  } catch (e) {
    /* 状態通知の失敗は映像送信に影響させない */
  }
}

async function start() {
  if (running) return;
  if (!navigator.mediaDevices) {
    setStatus("カメラを使うには https:// で開いてください");
    return;
  }
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: "environment", width: { ideal: 3840 }, height: { ideal: 2160 }, frameRate: { ideal: 15 } },
    });
  } catch (error) {
    setStatus(`カメラを開けません: ${error.name}`);
    return;
  }
  video.srcObject = stream;
  await video.play();
  running = true;
  $("start").disabled = true;
  $("stop").disabled = $("photo").disabled = false;
  if (navigator.getBattery) battery = await navigator.getBattery().catch(() => null);
  if (navigator.wakeLock) wakeLock = await navigator.wakeLock.request("screen").catch(() => null);
  step();
}

function stop() {
  running = false;
  clearTimeout(timer);
  if (stream) stream.getTracks().forEach(t => t.stop());
  if (wakeLock) wakeLock.release().catch(() => {});
  stream = wakeLock = null;
  $("start").disabled = false;
  $("stop").disabled = $("photo").disabled = true;
  setStatus("停止中");
}

// 画面が隠れている間は送らない (発熱・電池の節約)
document.addEventListener("visibilitychange", () => {
  if (!stream) return;
  if (document.hidden) {
    running = false;
    clearTimeout(timer);
  } else if (!running) {
    running = true;
    step();
  }
});

if ("PressureObserver" in window) {
  try {
    new PressureObserver(records => { pressure = records[records.length - 1].state; }).observe("cpu").catch(() => {});
  } catch (e) {
    pressure = "";
  }
}

$("start").addEventListener("click", start);
$("stop").addEventListener("click", stop);
$("photo").addEventListener("click", () => sendHires()
  .then(r => setStatus(`高解像度: 検出 ${r.detected} / 読取待ち ${r.queued}`))
  .catch(e => setStatus(`送信失敗: ${e.message}`)));
setInterval(report, 5000);
if (params.get("long")) $("long").value = params.get("long");
if (params.get("autostart")) start();
