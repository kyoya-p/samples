// 🤖 AI生成: ページ翻訳の中継ウィンドウ(bridge.html)の処理。
// ブックマークレット(任意のページ)から postMessage で {gemmaBridge:"translate", id, texts, target} を受け、
// 同じオリジンの /api/translate-batch で翻訳して {gemmaBridge:"result", id, texts | error} を返す。
// ping には {ready, target} を返す。訳先(既定は日本語へ)はこの画面で選び、変更するとページへ {retarget, target} を送って訳し直させる。
const $ = (id) => document.getElementById(id);
const KEY = "gt.bm.target";
let saved = "ja";
try { saved = localStorage.getItem(KEY) || "ja"; } catch {}
$("target").value = ["ja", "en"].includes(saved) ? saved : "ja";
let last = null; // 最後に依頼してきたページ { source, origin }

fetch("/api/status").then((r) => r.json()).then((j) => {
  $("dot").className = "dot " + (j.ok ? "ok" : "ng");
  $("model").textContent = j.ok ? j.model : "未接続";
}).catch(() => { $("dot").className = "dot ng"; $("model").textContent = "未接続"; });

$("target").addEventListener("change", () => {
  const target = $("target").value;
  try { localStorage.setItem(KEY, target); } catch {}
  if (last && !last.source.closed) {
    last.source.postMessage({ gemmaBridge: "retarget", target }, last.origin);
    $("state").className = "";
    $("state").textContent = `${target === "en" ? "英語へ" : "日本語へ"}訳し直します…`;
    $("bar").style.width = "0";
  }
});

addEventListener("message", async (e) => {
  const d = e.data;
  if (!d || !d.gemmaBridge || !e.source) return;
  const origin = e.origin === "null" ? "*" : e.origin;
  last = { source: e.source, origin };
  if (d.gemmaBridge === "ping") { e.source.postMessage({ gemmaBridge: "ready", target: $("target").value }, origin); return; }
  if (d.gemmaBridge === "info") { $("state").className = ""; $("state").textContent = String(d.text ?? ""); $("bar").style.width = "0"; return; }
  if (d.gemmaBridge !== "translate" || !Array.isArray(d.texts)) return;
  $("page").textContent = "対象: " + (d.page || e.origin);
  $("state").className = "";
  $("state").textContent = `翻訳中 ${d.index}/${d.total}(${d.target === "en" ? "英語へ" : "日本語へ"})…`;
  $("bar").style.width = `${((d.index - 1) / d.total) * 100}%`;
  let reply;
  try {
    const r = await fetch("/api/translate-batch", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ texts: d.texts, target: d.target }) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
    reply = { id: d.id, texts: j.texts };
  } catch (err) {
    reply = { id: d.id, error: err.message };
    $("state").className = "err";
    $("state").textContent = `エラー(${d.index}/${d.total}): ${err.message}`;
  }
  if (!reply.error) {
    $("bar").style.width = `${(d.index / d.total) * 100}%`;
    if (d.index === d.total) $("state").textContent = "完了。訳先を切り替えると訳し直します";
  }
  e.source.postMessage({ gemmaBridge: "result", ...reply }, origin);
});
