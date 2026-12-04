// 🤖 AI生成: Gemma 翻訳(Chrome 拡張)のバックグラウンド。
// 右クリックメニューから翻訳ウィンドウ(translate.html)を開く。翻訳は translate.html が b5401004l へ直接送る。
// b5401004l の llama.cpp は Origin 付き要求を 403 にするため、この拡張自身が送る要求に限り Origin ヘッダーを外す(declarativeNetRequest)。
const API_HOST = "b5401004l.win.sharp.co.jp";
const MENU_SELECTION = "gemma-translate-selection";
const MENU_PAGE = "gemma-translate-open";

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
    chrome.contextMenus.create({ id: MENU_PAGE, title: "Gemma 翻訳を開く", contexts: ["page"] });
  });
  setupRules();
});
chrome.runtime.onStartup.addListener(setupRules);

function openWindow(text) {
  const url = chrome.runtime.getURL("translate.html") + (text ? "?text=" + encodeURIComponent(text) : "");
  chrome.windows.create({ url, type: "popup", width: 900, height: 620 });
}

chrome.contextMenus.onClicked.addListener((info) => {
  if (info.menuItemId === MENU_SELECTION) openWindow(info.selectionText ?? "");
  if (info.menuItemId === MENU_PAGE) openWindow("");
});
chrome.action.onClicked.addListener(() => openWindow(""));
