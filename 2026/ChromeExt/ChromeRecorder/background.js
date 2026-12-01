// 🤖 AI: 拡張アイコンまたは右クリックメニューから小さなブラウザポップアップとして録画ダイアログを開く
// 開いた時点で表示していたタブを tabCapture でデフォルトの録画対象にする
async function openRecorderPopup(tab) {
  let streamId = "";
  if (tab?.id) {
    try {
      streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id });
    } catch {
      // chrome:// や edge:// などキャプチャ不可のページでは空のまま開く
    }
  }
  const base = chrome.runtime.getURL("recorder.html");
  const params = new URLSearchParams({ compact: "1" });
  if (streamId) params.set("streamId", streamId);
  const url = `${base}?${params}`;

  const existingTabs = await chrome.tabs.query({ url: `${base}*` });
  if (existingTabs.length) {
    const existing = existingTabs[0];
    await chrome.windows.update(existing.windowId, { focused: true });
    await chrome.tabs.update(existing.id, { active: true });
  } else {
    await chrome.windows.create({
      url,
      type: "popup",
      width: 365,
      height: 248,
    });
  }
}

chrome.action.onClicked.addListener((tab) => {
  openRecorderPopup(tab);
});

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: "open-recorder",
      title: "録画ダイアログを開く",
      contexts: ["all"],
    });
  });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === "open-recorder") openRecorderPopup(tab);
});
