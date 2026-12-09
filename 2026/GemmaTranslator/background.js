// 🤖 AI生成: Gemma 翻訳(Chrome 拡張)のバックグラウンド。
// 右クリックメニューから翻訳ウィンドウ(translate.html)を開く。翻訳は translate.html が b5401004l へ直接送る。
// ページ翻訳(右クリック「ページを Gemma で翻訳 / 元に戻す」・Alt+P)は page.js をタブへ注入し、page.js から届く文の配列をここで b5401004l へまとめて送る。
// b5401004l の llama.cpp は Origin 付き要求を 403 にするため、この拡張自身が送る要求に限り Origin ヘッダーを外す(declarativeNetRequest)。
const API_HOST = "b5401004l.win.sharp.co.jp";
const API = `http://${API_HOST}:8080`;
const MENU_SELECTION = "gemma-translate-selection";
const MENU_OPEN = "gemma-translate-open";
const MENU_PAGE = "gemma-translate-page";

async function setupRules() {
  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: [1],
    addRules: [{
      id: 1, priority: 1,
      action: { type: "modifyHeaders", requestHeaders: [{ header: "origin", operation: "remove" }] },
      condition: { requestDomains: [API_HOST], initiatorDomains: [chrome.runtime.id], resourceTypes: ["xmlhttprequest", "other"] },
    }],
  });
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({ id: MENU_SELECTION, title: "Gemma で翻訳: “%s”", contexts: ["selection"] });
    chrome.contextMenus.create({ id: MENU_PAGE, title: "ページを Gemma で翻訳 / 元に戻す", contexts: ["page"] });
    chrome.contextMenus.create({ id: MENU_OPEN, title: "Gemma 翻訳を開く", contexts: ["page"] });
  });
  setupRules();
});
chrome.runtime.onStartup.addListener(setupRules);

function openWindow(text) {
  const url = chrome.runtime.getURL("translate.html") + (text ? "?text=" + encodeURIComponent(text) : "");
  chrome.windows.create({ url, type: "popup", width: 900, height: 620 });
}

// ページ全体をその場で翻訳(page.js を注入。もう一度実行すると原文に戻して終了)
function translatePage(tabId) {
  return chrome.scripting.executeScript({ target: { tabId }, files: ["page.js"] }).catch((e) => console.warn("ページ翻訳を開始できません:", e.message));
}

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === MENU_SELECTION) openWindow(info.selectionText ?? "");
  if (info.menuItemId === MENU_OPEN) openWindow("");
  if (info.menuItemId === MENU_PAGE && tab?.id) translatePage(tab.id);
});
chrome.action.onClicked.addListener(() => openWindow(""));
chrome.commands.onCommand.addListener(async (command, tab) => {
  if (command !== "translate-page") return;
  const t = tab ?? (await chrome.tabs.query({ active: true, currentWindow: true }))[0];
  if (t?.id) translatePage(t.id);
});

// ---- ページ翻訳のまとめ翻訳(server.mjs の /api/translate-batch と同じ要求) ----
const LANGS = { ja: "Japanese", en: "English" };
const cache = new Map(); // `${target}\n${原文}` -> 訳文(Service Worker が止まるまで保持)
const CACHE_MAX = 5000;

async function batchCall(texts, target) {
  const lang = LANGS[target];
  const total = texts.reduce((a, t) => a + t.length, 0);
  const r = await fetch(API + "/v1/chat/completions", {
    method: "POST", headers: { "Content-Type": "application/json" }, signal: AbortSignal.timeout(180000),
    body: JSON.stringify({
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
  const out = texts.map((s) => cache.get(`${target}\n${s}`));
  const todo = out.map((t, i) => (t === undefined ? i : -1)).filter((i) => i >= 0);
  if (todo.length) {
    const got = await batchCall(todo.map((i) => texts[i]), target);
    todo.forEach((i, k) => (out[i] = got[k]));
    // 識別子の多いまとまりでは文までそのまま返すことがあるため、訳されずに残った文(2 語以上)だけ再送する
    const untranslated = (s) => (target === "ja" ? /[A-Za-z]{2,}[^\n]*\s[A-Za-z]{2,}/.test(s) && !/[぀-ヿ]/.test(s) : /[぀-ヿ一-鿿]/.test(s));
    const retry = todo.filter((i) => out[i] === texts[i] && untranslated(out[i]));
    if (retry.length) {
      try { const again = await batchCall(retry.map((i) => texts[i]), target); retry.forEach((i, k) => (out[i] = again[k])); } catch {}
    }
    for (const i of todo) {
      if (cache.size >= CACHE_MAX) cache.delete(cache.keys().next().value);
      cache.set(`${target}\n${texts[i]}`, out[i]);
    }
  }
  return out;
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (sender.id !== chrome.runtime.id || msg?.type !== "gemma-batch") return;
  const { texts, target } = msg;
  if (!Array.isArray(texts) || !texts.length || !LANGS[target]) { sendResponse({ error: "要求が不正です" }); return; }
  translateBatch(texts.map(String), target).then(
    (out) => sendResponse({ texts: out }),
    (e) => {
      if (e.name === "TimeoutError") return sendResponse({ error: "応答がありません(タイムアウト)" });
      if (/^(翻訳サーバーの|訳の)/.test(e.message)) return sendResponse({ error: e.message });
      sendResponse({ error: "翻訳サーバーに接続できません", stop: true }); // 接続できないときは続けても失敗するので止める
    },
  );
  return true;
});
