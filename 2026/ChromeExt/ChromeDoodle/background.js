/**
 * ChromeDoodle - Background Service Worker
 */

// Toggle ChromeDoodle when extension icon is clicked
chrome.action.onClicked.addListener(async (tab) => {
  if (!tab || !tab.id || tab.url?.startsWith('chrome://') || tab.url?.startsWith('chrome-extension://')) {
    return;
  }

  try {
    // Try sending toggle message to content script
    const response = await chrome.tabs.sendMessage(tab.id, { type: 'CHROME_DOODLE_TOGGLE' });
    updateBadge(tab.id, response?.active);
  } catch (err) {
    // If content script was not injected yet, inject it dynamically
    try {
      await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        files: ['page_lock.js', 'content.js']
      });
      const response = await chrome.tabs.sendMessage(tab.id, { type: 'CHROME_DOODLE_TOGGLE' });
      updateBadge(tab.id, response?.active);
    } catch (injectErr) {
      console.warn('[ChromeDoodle] Unable to inject content script:', injectErr);
    }
  }
});

// Update badge when state changes
function updateBadge(tabId, isActive) {
  if (isActive) {
    chrome.action.setBadgeText({ tabId, text: 'ON' });
    chrome.action.setBadgeBackgroundColor({ tabId, color: '#6366f1' });
  } else {
    chrome.action.setBadgeText({ tabId, text: '' });
  }
}

const pendingClipboardTasks = new Map();
let clipboardTaskSeq = 0;

function settleClipboardTask(id, payload) {
  const task = pendingClipboardTasks.get(id);
  if (!task || task.settled) return;
  task.settled = true;
  pendingClipboardTasks.delete(id);
  try {
    task.sendResponse(payload);
  } catch (_) {}
}

chrome.windows.onRemoved.addListener((windowId) => {
  for (const [id, task] of pendingClipboardTasks.entries()) {
    if (task.windowId === windowId) {
      settleClipboardTask(id, { success: false, cancelled: true });
    }
  }
});

// Handle runtime messages from content script
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.type === 'CHROME_DOODLE_CLIPBOARD_WRITE_IMAGE') {
    const id = `${Date.now()}_${++clipboardTaskSeq}`;
    const task = {
      dataUrl: message.dataUrl,
      sendResponse,
      windowId: null,
      settled: false
    };
    pendingClipboardTasks.set(id, task);

    chrome.windows.create({
      url: chrome.runtime.getURL(`clipboard_helper.html?id=${encodeURIComponent(id)}`),
      type: 'popup',
      width: 340,
      height: 150,
      focused: true
    }).then((win) => {
      if (win && pendingClipboardTasks.has(id)) {
        task.windowId = win.id;
      }
    }).catch((err) => {
      settleClipboardTask(id, { success: false, error: err?.message || String(err) });
    });
    return true;
  }

  if (message.type === 'CHROME_DOODLE_CLIPBOARD_GET_DATA') {
    const task = pendingClipboardTasks.get(message.id);
    if (!task) {
      sendResponse({ ok: false });
    } else {
      sendResponse({ ok: true, dataUrl: task.dataUrl });
    }
    return false;
  }

  if (message.type === 'CHROME_DOODLE_CLIPBOARD_RESULT') {
    settleClipboardTask(message.id, {
      success: !!message.success,
      error: message.error
    });
    sendResponse({ ok: true });
    return false;
  }

  if (message.type === 'CHROME_DOODLE_CAPTURE_TAB') {
    const windowId = sender.tab ? sender.tab.windowId : chrome.windows.WINDOW_ID_CURRENT;
    chrome.tabs.captureVisibleTab(windowId, { format: 'png' }, (dataUrl) => {
      if (chrome.runtime.lastError) {
        sendResponse({ success: false, error: chrome.runtime.lastError.message });
      } else {
        sendResponse({ success: true, dataUrl });
      }
    });
    return true; // Keep message channel open for async response
  }

  if (message.type === 'CHROME_DOODLE_OPEN_DESKTOP_CAPTURE') {
    const tabId = sender.tab?.id || '';
    chrome.windows.create({
      url: chrome.runtime.getURL(`desktop_capture.html?tabId=${tabId}`),
      type: 'popup',
      width: 440,
      height: 240,
      focused: true
    }).then(() => {
      sendResponse({ ok: true });
    }).catch((err) => {
      sendResponse({ ok: false, error: err?.message || String(err) });
    });
    return true;
  }

  if (message.type === 'CHROME_DOODLE_DESKTOP_RESULT') {
    if (message.targetTabId) {
      chrome.tabs.sendMessage(message.targetTabId, {
        type: 'CHROME_DOODLE_DESKTOP_CAPTURED',
        success: message.success,
        cancelled: message.cancelled,
        dataUrl: message.dataUrl
      }).catch(() => {});
    }
    sendResponse({ ok: true });
    return false;
  }

  if (message.type === 'CHROME_DOODLE_GET_ZOOM') {
    const tabId = sender.tab?.id;
    if (tabId && chrome.tabs?.getZoom) {
      chrome.tabs.getZoom(tabId, (zoomFactor) => {
        if (chrome.runtime.lastError) {
          sendResponse({ zoom: 1 });
        } else {
          sendResponse({ zoom: zoomFactor || 1 });
        }
      });
      return true;
    }
    sendResponse({ zoom: 1 });
    return false;
  }

  if (message.type === 'CHROME_DOODLE_STATE_CHANGED') {
    if (sender.tab && sender.tab.id) {
      updateBadge(sender.tab.id, message.active);
    }
    sendResponse({ ok: true });
    return false;
  }
});

chrome.tabs.onZoomChange?.addListener((zoomChangeInfo) => {
  if (!zoomChangeInfo?.tabId) return;
  chrome.tabs.sendMessage(zoomChangeInfo.tabId, {
    type: 'CHROME_DOODLE_ZOOM_CHANGED',
    zoom: zoomChangeInfo.newZoomFactor || 1
  }).catch(() => {});
});
