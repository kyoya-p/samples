// 🤖 AI: 録画ページをタブで開く(既に開いていればそのタブへ移動)
const PAGE = chrome.runtime.getURL("recorder.html");

async function openRecorder() {
  const [tab] = await chrome.tabs.query({ url: PAGE + "*" });
  if (tab) {
    await chrome.tabs.update(tab.id, { active: true });
    await chrome.windows.update(tab.windowId, { focused: true });
  } else {
    await chrome.tabs.create({ url: PAGE });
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

chrome.action.onClicked.addListener(() => openRecorder());

// 🤖 AI: 右クリックメニュー「Record」(左に拡張アイコン=平面の赤丸が出る)
chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: "record", title: "Record", contexts: ["all"] });
});
chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === "record") recordTab(tab);
});
