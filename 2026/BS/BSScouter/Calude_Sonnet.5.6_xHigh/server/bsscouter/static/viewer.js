// 🤖[AI 生成 (Claude)]
// 利用者確認: オーバーレイ映像、番号の確定・訂正、合否判定。
"use strict";

const $ = id => document.getElementById(id);
const rows = new Map(); // track_id -> 行の要素 (入力中の値を保つ)
let current = "";

async function api(path, options) {
  const response = await fetch(path, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || response.status);
  return body;
}

const postJson = (path, data) =>
  api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

function element(tag, props = {}) {
  return Object.assign(document.createElement(tag), props);
}

function makeRow(card) {
  const tr = element("tr");
  const index = element("td"), image = element("td"), status = element("td"), input = element("td"), action = element("td");
  const img = element("img", { alt: "" });
  const text = element("input", { type: "text", size: 14, placeholder: "BSnn-nnn" });
  const ok = element("button", { textContent: "確定" });
  const track = card.track_id;
  ok.addEventListener("click", async () => {
    try {
      await postJson("/api/v1/confirm", { camera: current, track_id: track, card_no: text.value.trim() });
      text.dataset.edited = "";
      $("status").textContent = `確定: ${text.value.trim().toUpperCase()}`;
      refreshGallery();
    } catch (error) {
      $("status").textContent = error.message;
    }
  });
  text.addEventListener("input", () => { text.dataset.edited = "1"; });
  image.append(img);
  input.append(text);
  action.append(ok);
  tr.append(index, image, status, input, action);
  return { tr, index, status, text, img, key: "" };
}

function showCards(cards) {
  const seen = new Set();
  for (const card of cards) {
    seen.add(card.track_id);
    let row = rows.get(card.track_id);
    if (!row) {
      row = makeRow(card);
      rows.set(card.track_id, row);
    }
    row.index.textContent = card.index;
    row.status.textContent = `${STATUS_TEXT[card.status]} ${card.confidence ? card.confidence.toFixed(2) : ""} ${card.source}`;
    row.status.className = `status-${card.status}`;
    if (!row.text.dataset.edited) row.text.value = card.card_no || "";
    const key = `${card.card_no}|${card.status}`;
    if (row.key !== key) { // 画像は識別状態が変わった時だけ取り直す
      row.key = key;
      row.img.src = `/api/v1/cameras/${current}/tracks/${card.track_id}/crop.jpg?v=${Date.now()}`;
    }
  }
  for (const [track, row] of rows) {
    if (!seen.has(track)) {
      row.tr.remove();
      rows.delete(track);
    }
  }
  const order = cards.map(c => rows.get(c.track_id).tr);
  const body = $("cards");
  order.forEach((tr, i) => { if (body.children[i] !== tr) body.insertBefore(tr, body.children[i] || null); });
}

async function refreshCameras() {
  const { cameras } = await api("/api/v1/cameras");
  const select = $("camera");
  const ids = cameras.map(c => c.camera);
  if ([...select.options].map(o => o.value).join() !== ids.join()) {
    select.replaceChildren(...ids.map(id => element("option", { value: id, textContent: id })));
    if (ids.includes(current)) select.value = current;
  }
  if (select.value && select.value !== current) choose(select.value);
}

function choose(camera) {
  current = camera;
  rows.clear();
  $("cards").replaceChildren();
  $("stream").src = `/api/v1/cameras/${camera}/overlay.mjpg`;
}

async function poll() {
  try {
    await refreshCameras();
    if (current) {
      const state = await api(`/api/v1/cameras/${current}/state`);
      showCards(state.cards);
      $("status").dataset.live = `${state.server_fps} fps / ${state.timing ? state.timing.total_ms : "-"} ms`;
      $("status").title = $("status").dataset.live;
      if (!$("status").textContent.startsWith("確定")) $("status").textContent = $("status").dataset.live;
    } else {
      $("status").textContent = "カメラ未接続";
    }
  } catch (error) {
    $("status").textContent = error.message;
  }
  setTimeout(poll, 500);
}

async function refreshGallery() {
  const { cards } = await api("/api/v1/gallery");
  $("gallery").replaceChildren(...cards.map(card => {
    const tr = element("tr");
    const name = element("td", { textContent: card.card_no });
    const note = element("td", { textContent: `${card.confirmed ? "確認済み" : "自動登録"} (${card.refs})` });
    const cell = element("td");
    const remove = element("button", { textContent: "削除" });
    remove.addEventListener("click", async () => {
      await api(`/api/v1/gallery/${encodeURIComponent(card.card_no)}`, { method: "DELETE" });
      refreshGallery();
    });
    cell.append(remove);
    tr.append(name, note, cell);
    return tr;
  }));
}

function options(select, values, selected) {
  select.replaceChildren(...values.map(v => element("option", { value: v, textContent: v })));
  select.value = selected;
}

function showConfig(info) {
  options($("engine"), info.engines, info.config.engine);
  options($("ocr"), info.ocr_models, info.config.ocr_model);
  options($("llm"), info.llm_models, info.llm_model);
  $("fallback").checked = info.config.llm_fallback;
  $("engineInfo").textContent = `順序: ${info.chain.join(" → ")}`;
}

$("camera").addEventListener("change", e => choose(e.target.value));
$("pass").addEventListener("change", e => { if (e.target.checked) $("fail").checked = false; });
$("fail").addEventListener("change", e => { if (e.target.checked) $("pass").checked = false; });
$("send").addEventListener("click", async () => {
  if (!$("pass").checked && !$("fail").checked) {
    $("verdict").textContent = "合格か不合格を選んでください";
    return;
  }
  try {
    const entry = await postJson("/api/v1/verdict", { pass: $("pass").checked, comment: $("comment").value });
    $("verdict").textContent = `記録しました (${entry.t})`;
  } catch (error) {
    $("verdict").textContent = error.message;
  }
});
$("apply").addEventListener("click", async () => {
  const data = { engine: $("engine").value, ocr_model: $("ocr").value, llm_fallback: $("fallback").checked };
  if ($("llm").value) data.llm_model = $("llm").value;
  try {
    showConfig(await postJson("/api/v1/config", data));
  } catch (error) {
    $("engineInfo").textContent = error.message;
  }
});
$("file").addEventListener("change", async e => {
  const file = e.target.files[0];
  if (!file) return;
  $("status").textContent = "解析中...";
  const response = await fetch("/api/v1/analyze?format=jpeg", { method: "POST", body: file });
  if (response.ok) {
    $("still").src = URL.createObjectURL(await response.blob());
    $("still").hidden = false;
    refreshGallery();
  } else {
    $("status").textContent = `解析失敗 ${response.status}`;
  }
});

api("/api/v1/config").then(showConfig).catch(e => { $("engineInfo").textContent = e.message; });
refreshGallery().catch(() => {});
setInterval(() => refreshGallery().catch(() => {}), 5000);
poll();
