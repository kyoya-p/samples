// 🤖 AI: 録画ページをタブで開く(既に開いていればそのタブへ移動)
const PAGE = chrome.runtime.getURL("recorder.html");

// 🤖 AI: tabCapture できないページ (ブラウザ内部ページ・Web ストア) は対象にしない
const capturable = (t) => t && t.id >= 0 &&
  !/^(chrome|chrome-extension|chrome-search|chrome-untrusted|edge|about|devtools|view-source):/i.test(t.url || "") &&
  !/^https:\/\/(chromewebstore\.google\.com|chrome\.google\.com\/webstore|microsoftedge\.microsoft\.com\/addons)\b/i.test(t.url || "");

// 🤖 AI: 2026-12-09 ユーザー指示「アイコンから開いた場合は自動開始を有効にし、可能なら開いていたタブを録画対象とする」
// from = アイコンをクリックしたときのタブ (activeTab で tabCapture が許可される)。録画ページ自身から押した場合は移動のみ
async function openRecorder(from) {
  const [rec] = await chrome.tabs.query({ url: PAGE + "*" });
  if (rec && from?.id === rec.id) return;
  const t = capturable(from) ? from.id : "";
  if (rec) {
    await chrome.tabs.update(rec.id, { active: true });
    await chrome.windows.update(rec.windowId, { focused: true });
    await chrome.tabs.sendMessage(rec.id, { cmd: "arm", tabId: t || null }).catch(() => {});
  } else {
    await chrome.tabs.create({ url: `${PAGE}#arm=${t}`, ...(from?.id >= 0 ? { index: from.index + 1, windowId: from.windowId } : {}) });
  }
}

// 🤖 AI: 右クリックした Web ページ (target) をタブ録画する。録画ページは裏で開き、表示中のページはそのまま
// target が無い・録画ページ自身の場合は通常の録画開始 (共有ダイアログ)
async function recordTab(target) {
  const [rec] = await chrome.tabs.query({ url: PAGE + "*" });
  const t = target && target.id !== rec?.id && target.id >= 0 ? target.id : "";
  if (rec) {
    if (!t) { await chrome.tabs.update(rec.id, { active: true }); await chrome.windows.update(rec.windowId, { focused: true }); }
    await chrome.tabs.sendMessage(rec.id, { cmd: "record", tabId: t || null }).catch(() => {});
  } else {
    await chrome.tabs.create({ url: `${PAGE}#record=${t}`, active: !t, ...(t ? { index: target.index + 1, windowId: target.windowId } : {}) });
  }
}

chrome.action.onClicked.addListener((tab) => openRecorder(tab));

// 🤖 AI: 右クリックメニュー「Record」(左に拡張アイコン=平面の赤丸が出る)
chrome.runtime.onInstalled.addListener(() => {
  // 🤖 AI: 2026-12-23 先に removeAll。onInstalled が再読み込み・更新で再度走ると同じ id の作成で「Cannot create item with duplicate id record」が拡張機能のエラーに残るため
  chrome.contextMenus.removeAll(() => chrome.contextMenus.create({ id: "record", title: "Record", contexts: ["all"] }, () => void chrome.runtime.lastError));
});
chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === "record") recordTab(tab);
});
