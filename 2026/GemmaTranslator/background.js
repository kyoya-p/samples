// 🤖 AI生成: Gemma 翻訳(Chrome 拡張)のバックグラウンド。
// ツールバーのアイコンから翻訳ウィンドウ(translate.html)を開く。翻訳は translate.html が翻訳サーバーへ直接送る(?api= で設定の接続先を渡す)。
// ページ翻訳(右クリック「ページを Gemma で翻訳」・Alt+P)は cache.js と page.js をタブへ注入し、page.js から届く文の配列をここで翻訳サーバーへまとめて送る。
// 翻訳サーバー(llama.cpp)は Origin 付き要求を 403 にするため、この拡張自身が送る要求に限り Origin ヘッダーを外す(declarativeNetRequest)。
// 接続先・モデル名・タイムアウト・まとめ件数/文字数・キャッシュ上限は設定(cache.js の GemmaCfg、ページのバッジの ⚙ から変更)。
// 翻訳結果は chrome.storage.local のキャッシュに保存し、同じ原文・訳先は再翻訳しない(cache.js)。
importScripts("cache.js");
const { get: getSettings, cache } = GemmaCfg;
const MENU_PAGE = "gemma-translate-page";

async function setupRules() {
  const { api } = await getSettings();
  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: [1],
    addRules: [{
      id: 1, priority: 1,
      action: { type: "modifyHeaders", requestHeaders: [{ header: "origin", operation: "remove" }] },
      condition: { requestDomains: [new URL(api).hostname], initiatorDomains: [chrome.runtime.id], resourceTypes: ["xmlhttprequest", "other"] },
    }],
  }).catch((e) => console.warn("Origin 除去ルールを設定できません:", e.message));
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    // 🤖 AI: 2026-12-09 ユーザー指示で右クリックメニューはページ翻訳だけ(選択文翻訳・翻訳ウィンドウを開くは削除。ウィンドウはツールバーのアイコンから)
    chrome.contextMenus.create({ id: MENU_PAGE, title: "ページを Gemma で翻訳", contexts: ["page"] });
  });
  setupRules();
});
chrome.runtime.onStartup.addListener(setupRules);
chrome.storage.onChanged.addListener((ch, area) => { if (area === "local" && ch[GemmaCfg.SETTINGS_KEY]) setupRules(); });
chrome.permissions.onAdded.addListener(setupRules);

async function openWindow(text) {
  const { api } = await getSettings();
  const q = new URLSearchParams();
  if (text) q.set("text", text);
  if (api !== GemmaCfg.DEFAULTS.api) q.set("api", api);
  const url = chrome.runtime.getURL("translate.html") + (q.size ? "?" + q : "");
  chrome.windows.create({ url, type: "popup", width: 900, height: 620 });
}

// ページ全体をその場で翻訳(cache.js・page.js を注入。もう一度実行すると原文に戻して終了)
function translatePage(tabId) {
  return chrome.scripting.executeScript({ target: { tabId }, files: ["cache.js", "page.js"] }).catch((e) => console.warn("ページ翻訳を開始できません:", e.message));
}

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === MENU_PAGE && tab?.id) translatePage(tab.id);
});
chrome.action.onClicked.addListener(() => openWindow(""));
chrome.commands.onCommand.addListener(async (command, tab) => {
  if (command !== "translate-page") return;
  const t = tab ?? (await chrome.tabs.query({ active: true, currentWindow: true }))[0];
  if (t?.id) translatePage(t.id);
});

// ---- 接続先の権限(既定の b5401004l 以外は optional_host_permissions を拡張のページで許可してもらう) ----
const originPattern = (api) => new URL(api).origin + "/*";
const hasPermission = (api) => chrome.permissions.contains({ origins: [originPattern(api)] });
class NoPermission extends Error {}

// ---- ページ翻訳のまとめ翻訳(server.mjs の /api/translate-batch と同じ要求) ----
const LANGS = { ja: "Japanese", en: "English" };

async function batchCall(texts, target, S) {
  const lang = LANGS[target];
  const total = texts.reduce((a, t) => a + t.length, 0);
  const r = await fetch(S.api + "/v1/chat/completions", {
    method: "POST", headers: { "Content-Type": "application/json" }, signal: AbortSignal.timeout(S.timeoutSec * 1000),
    body: JSON.stringify({
      ...(S.model ? { model: S.model } : {}),
      messages: [
        { role: "system", content: `You are a professional translator of web pages. Translate each string in the JSON array into ${lang}. Return a JSON array of the same length and order, one translation per input string. Do not merge, split, or drop items. Translate every item that contains natural language, including titles, headings, menu labels, button labels, and status values, even when they contain product names or abbreviations. Keep only people's names, product names, identifiers, numbers, URLs, and code as they are. Return an item unchanged only if it is already in ${lang} or has no natural-language words.` },
        { role: "user", content: JSON.stringify(texts) },
      ],
      temperature: 0.2,
      max_tokens: Math.min(16384, Math.max(256, total * 4 + texts.length * 16)),
      chat_template_kwargs: { enable_thinking: false }, // Gemma 4 の思考出力を止める
      response_format: { type: "json_schema", json_schema: { name: "translations", schema: { type: "array", items: { type: "string" }, minItems: texts.length, maxItems: texts.length } } },
    }),
  });
  let j;
  try { j = await r.json(); } catch { throw new Error(`翻訳サーバーの応答が不正です(HTTP ${r.status})`); }
  if (!r.ok) throw new Error(`翻訳サーバーのエラー: ${j.error?.message ?? `HTTP ${r.status}`}`);
  const ch = j.choices?.[0];
  let out;
  try { out = JSON.parse(ch?.message?.content ?? ""); } catch {}
  if (!Array.isArray(out) || out.length !== texts.length) throw new Error(`訳の件数が合いません(finish_reason=${ch?.finish_reason})`);
  return out.map((t, i) => (typeof t === "string" ? t : texts[i]));
}

async function translateBatch(texts, target) {
  const out = await cache.getMany(target, texts);
  const todo = out.map((t, i) => (t === undefined ? i : -1)).filter((i) => i >= 0);
  if (todo.length) {
    const S = await getSettings();
    if (!(await hasPermission(S.api))) throw new NoPermission();
    const got = await batchCall(todo.map((i) => texts[i]), target, S);
    todo.forEach((i, k) => (out[i] = got[k]));
    // 識別子の多いまとまりでは文までそのまま返すことがあるため、訳されずに残った文(2 語以上)だけ再送する
    const untranslated = (s) => (target === "ja" ? /[A-Za-z]{2,}[^\n]*\s[A-Za-z]{2,}/.test(s) && !/[぀-ヿ]/.test(s) : /[぀-ヿ一-鿿]/.test(s));
    const retry = todo.filter((i) => out[i] === texts[i] && untranslated(out[i]));
    if (retry.length) {
      try { const again = await batchCall(retry.map((i) => texts[i]), target, S); retry.forEach((i, k) => (out[i] = again[k])); } catch {}
    }
    // 原文のまま返った文(固有名詞・識別子など。再送しても原文のままだったもの)も保存し、次のページで同じ文言を送り直さない。
    // 誤って原文のまま保存された文は ⚙ →「翻訳キャッシュ」で訳文を直すか削除する
    await cache.setMany(target, todo.map((i) => [texts[i], out[i]]));
  }
  return out;
}

// 接続テスト: /v1/models でモデル名を得る
async function testConnection(api) {
  const S = await getSettings();
  api = GemmaCfg.normApi(api ?? S.api);
  if (!api) return { ok: false, error: "接続先の URL が不正です" };
  if (!(await hasPermission(api))) return { ok: false, needPermission: true, error: `${new URL(api).origin} への接続が許可されていません` };
  try {
    const r = await fetch(api + "/v1/models", { cache: "no-store", signal: AbortSignal.timeout(10000) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) return { ok: false, error: j.error?.message || "HTTP " + r.status };
    // 要求の model にそのまま使えるよう、サーバーが返した ID を加工せずに返す(llama.cpp は data[].id と models[].name の両方に同じ ID を載せる)
    const ids = [...new Set((j.data ?? j.models ?? []).map((m) => String(m.id ?? m.name ?? m.model ?? "")).filter(Boolean))];
    return { ok: true, models: ids };
  } catch (e) {
    return { ok: false, error: e.name === "TimeoutError" ? "応答がありません(タイムアウト)" : "接続できません" };
  }
}

// 権限の許可は拡張のページ(ユーザー操作)でしか求められないため、小さなウィンドウ(perm.html)を開く
function openPermission(api) {
  const url = chrome.runtime.getURL("perm.html") + "?origin=" + encodeURIComponent(new URL(api).origin);
  chrome.windows.create({ url, type: "popup", width: 520, height: 260 });
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (sender.id !== chrome.runtime.id) return;
  if (msg?.type === "gemma-test") { testConnection(msg.api).then(sendResponse); return true; }
  if (msg?.type === "gemma-perm") { try { openPermission(GemmaCfg.normApi(msg.api)); sendResponse({ ok: true }); } catch { sendResponse({ ok: false }); } return; }
  if (msg?.type !== "gemma-batch") return;
  const { texts, target } = msg;
  if (!Array.isArray(texts) || !texts.length || !LANGS[target]) { sendResponse({ error: "要求が不正です" }); return; }
  translateBatch(texts.map(String), target).then(
    (out) => sendResponse({ texts: out }),
    (e) => {
      if (e instanceof NoPermission) return sendResponse({ error: "接続先が許可されていません(⚙ 設定で許可)", stop: true });
      if (e.name === "TimeoutError") return sendResponse({ error: "応答がありません(タイムアウト)" });
      if (/^(翻訳サーバーの|訳の)/.test(e.message)) return sendResponse({ error: e.message });
      sendResponse({ error: "翻訳サーバーに接続できません", stop: true }); // 接続できないときは続けても失敗するので止める
    },
  );
  return true;
});
