// 🤖 AI生成: Gemma 翻訳の画面ロジック(server.mjs 配信と Chrome 拡張で共用)
const $ = (id) => document.getElementById(id);
const src = $("src"), out = $("out"), go = $("go"), stop = $("stop"), copy = $("copy"), clear = $("clear"), target = $("target");
const LANG_NAME = { ja: "日本語", en: "英語", "zh-Hans": "中国語(簡体)", "zh-Hant": "中国語(繁体)", ko: "韓国語", de: "ドイツ語", fr: "フランス語", es: "スペイン語", vi: "ベトナム語", th: "タイ語" };
let ctrl = null, connected = false;

try { const t = localStorage.getItem("gt.target"); if (t && [...target.options].some(o => o.value === t)) target.value = t; } catch {}
target.addEventListener("change", () => { try { localStorage.setItem("gt.target", target.value); } catch {} });

// 動作モード: server.mjs(127.0.0.1:18081)から開いたときは中継モード(/api/…)、
// それ以外(静的配信・?api= 指定)は直接モード(ブラウザから llama.cpp へ直接。サーバー側で配信元の CORS 許可が必要)
const params = new URLSearchParams(location.search);
const DIRECT = params.has("api") || !(["127.0.0.1", "localhost"].includes(location.hostname) && location.port === "18081");
const API = (params.get("api") || "http://b5401004l.win.sharp.co.jp:8080").replace(/\/+$/, "");
const LANG_EN = { ja: "Japanese", en: "English", "zh-Hans": "Simplified Chinese", "zh-Hant": "Traditional Chinese", ko: "Korean", de: "German", fr: "French", es: "Spanish", vi: "Vietnamese", th: "Thai" };
const resolveTarget = (t, text) => (t && t !== "auto") ? t : (/[぀-ヿ]/u.test(text) ? "en" : "ja");

async function apiStatus() {
  if (!DIRECT) return (await fetch("/api/status", { cache: "no-store" })).json();
  try {
    const r = await fetch(API + "/v1/models", { cache: "no-store" });
    const j = await r.json().catch(() => ({}));
    const id = j.data?.[0]?.id ?? "";
    return r.ok ? { ok: true, model: id.replace(/^models\//, "").replace(/\.gguf$/, ""), upstream: API }
                : { ok: false, error: j.error?.message || "HTTP " + r.status, upstream: API };
  } catch (e) {
    return { ok: false, upstream: API, error: `接続できないか、このページの配信元(${location.origin})が翻訳サーバーの CORS で許可されていません` };
  }
}

// onEvent に {target} / {t} / {error} / {done, finish} を渡す
async function apiTranslate(text, tgt, signal, onEvent) {
  const readLines = async (r, onLine) => {
    const reader = r.body.getReader(), dec = new TextDecoder(); let buf = "";
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      const lines = buf.split(/\r?\n/); buf = lines.pop();
      for (const l of lines) if (l.trim()) onLine(l.trim());
    }
  };
  if (!DIRECT) {
    const r = await fetch("/api/translate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, target: tgt }), signal });
    if (!r.ok || !r.body) return onEvent({ error: (await r.json().catch(() => ({}))).error || "HTTP " + r.status });
    return readLines(r, (l) => onEvent(JSON.parse(l)));
  }
  const lang = resolveTarget(tgt, text);
  onEvent({ target: lang });
  let r;
  try {
    r = await fetch(API + "/v1/chat/completions", { method: "POST", headers: { "Content-Type": "application/json" }, signal, body: JSON.stringify({
      messages: [
        { role: "system", content: `You are a professional translator. Translate the user's text into ${LANG_EN[lang]}. Output only the translation without explanations or notes. Keep line breaks, list markers, code, URLs, numbers and proper nouns as they are.` },
        { role: "user", content: text }],
      temperature: 0.2, max_tokens: Math.min(16384, Math.max(256, text.length * 4)), stream: true,
      chat_template_kwargs: { enable_thinking: false } }) });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    return onEvent({ error: `翻訳サーバーに送れませんでした(接続不可、または配信元 ${location.origin} が CORS で未許可)` });
  }
  if (!r.ok) { const j = await r.json().catch(() => ({})); return onEvent({ error: "翻訳サーバーのエラー: " + (j.error?.message || "HTTP " + r.status) }); }
  let finished = false;
  await readLines(r, (l) => {
    if (!l.startsWith("data:")) return;
    const p = l.slice(5).trim(); if (p === "[DONE]") return;
    try { const ch = JSON.parse(p).choices?.[0]; if (ch?.delta?.content) onEvent({ t: ch.delta.content }); if (ch?.finish_reason) { finished = true; onEvent({ done: true, finish: ch.finish_reason }); } } catch {}
  });
  if (!finished) onEvent({ error: "翻訳サーバーの応答が途中で終わりました" });
}

function setMsg(text, kind = "") { $("msg").textContent = text; $("msg").className = "msg " + kind; }
function refresh() {
  const busy = !!ctrl, hasSrc = src.value.trim().length > 0;
  go.hidden = busy; stop.hidden = !busy;
  go.disabled = !hasSrc || !connected;
  copy.hidden = busy || out.value.length === 0;
  clear.hidden = busy || src.value.length === 0;
  src.readOnly = busy; target.disabled = busy;
  $("count").textContent = src.value.length.toLocaleString() + " 文字";
}

async function checkStatus() {
  try {
    const j = await apiStatus();
    connected = !!j.ok;
    $("dot").className = "dot " + (j.ok ? "ok" : "err");
    $("status").textContent = j.ok ? (j.model || "接続済み") : "翻訳サーバーに接続できません";
    $("status").parentElement.title = j.upstream + (j.error ? "\n" + j.error : "");
    if (!j.ok) setMsg(`${j.upstream} で翻訳できません(${j.error || "応答なし"})。`, "err");
  } catch {
    connected = false; $("dot").className = "dot err"; $("status").textContent = "アプリのサーバーが停止しています";
    setMsg("アプリのサーバー(server.mjs)が止まっています。mise run translator で起動し直してください。", "err");
  }
  if (connected && $("msg").classList.contains("err") && !out.value) setMsg("");
  $("retry").hidden = connected;
  refresh();
}

async function translate() {
  if (ctrl || !src.value.trim() || !connected) return;
  ctrl = new AbortController(); out.value = ""; setMsg("翻訳中…"); $("took").textContent = ""; refresh();
  const t0 = performance.now(); let error = "", finish = "", lang = "";
  try {
    await apiTranslate(src.value, target.value, ctrl.signal, (j) => {
      if (j.target) { lang = j.target; setMsg(LANG_NAME[lang] + "に翻訳中…"); }
      if (j.t) { out.value += j.t; out.scrollTop = out.scrollHeight; }
      if (j.error) error = j.error;
      if (j.done) finish = j.finish;
    });
  } catch (e) {
    if (e.name === "AbortError") { ctrl = null; setMsg("停止しました。ここまでの訳文を表示しています。", "warn"); refresh(); return; }
    error = "通信エラー: " + e.message;
  }
  ctrl = null;
  const sec = ((performance.now() - t0) / 1000).toFixed(1);
  if (error) setMsg(error, "err");
  else if (finish === "length") setMsg("長さの上限で訳文が途中で切れました。文章を分けて翻訳してください。", "warn");
  else { setMsg((LANG_NAME[lang] || "") + "に翻訳しました"); $("took").textContent = sec + " 秒"; }
  out.value = out.value.trim();
  refresh();
  if (error) checkStatus();
}

go.addEventListener("click", translate);
$("retry").addEventListener("click", () => { $("status").textContent = "接続を確認中…"; checkStatus(); });
stop.addEventListener("click", () => ctrl?.abort());
copy.addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(out.value); setMsg("訳文をコピーしました"); }
  catch { out.select(); setMsg("コピーできませんでした。選択した訳文を Ctrl+C でコピーしてください。", "warn"); }
});
clear.addEventListener("click", () => { src.value = ""; out.value = ""; setMsg(""); $("took").textContent = ""; refresh(); src.focus(); });
src.addEventListener("input", refresh);
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); translate(); }
  if (e.key === "Escape" && ctrl) ctrl.abort();
});
// ?text=… で渡された文(拡張の右クリックメニュー等)は接続確認後に自動で翻訳する
const initialText = params.get("text");
if (initialText) { src.value = initialText; refresh(); }
checkStatus().then(() => { if (initialText && connected) translate(); });
setInterval(() => { if (!ctrl) checkStatus(); }, 30000);
src.focus();
