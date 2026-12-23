// Redmine Graph Navigator (rmnav) - Background Service Worker (MV3)

importScripts("baseurls.js", "usage.js"); // 🤖[AI追加]

const LAUNCH_CONTEXT_KEY = "rmnav_launch_context";
const API_KEYS_STORAGE = "rmnav_api_keys";
const SETTINGS_STORAGE = "rmnav_settings";

// アクティブタブの Redmine ページからコンテキストとチケットID一覧を抽出する（ページ内注入関数）
function extractRedminePageContext() {
  const origin = window.location.origin;
  const path = window.location.pathname;
  const href = window.location.href;

  // 🤖[AI修正] Redmine 以外 (Teams 等にチケットのリンクがあるページ) は対象外
  if (!document.querySelector('meta[name="description"][content="Redmine"]')) {
    return { mode: "empty", baseUrl: "", pageUrl: href, pageTitle: document.title, issueIds: [], domIssue: null };
  }

  // Redmine のベースURL推定（#top-menu a.home や /issues, /projects 等の前から判定）
  let basePath = "";
  const homeLink = document.querySelector("#top-menu a.home");
  if (homeLink) {
    try {
      const hu = new URL(homeLink.href, origin);
      if (hu.origin === origin) {
        basePath = hu.pathname.replace(/\/$/, "");
      }
    } catch (e) {}
  }
  if (!basePath) {
    const m = path.match(/^(.*?)(?:\/projects\/|\/issues(?:\/|$)|\/my\/|\/activity|\/versions\/|\/search)/);
    if (m) basePath = m[1].replace(/\/$/, "");
  }
  const baseUrl = origin + basePath;

  // 1. チケット詳細ページ (/issues/123) か判定
  const issueMatch = path.match(/\/issues\/(\d+)(?:\/|$)/);
  if (issueMatch) {
    const targetId = issueMatch[1];
    // DOMフォールバック用データの抽出
    let domIssue = null;
    try {
      const titleEl = document.querySelector("div.subject h3") || document.querySelector(".issue .subject");
      const trackerEl = document.querySelector("div.subject h2") || document.querySelector("h2.inline-flex");
      const subject = titleEl ? titleEl.textContent.trim() : "";
      const tracker = trackerEl ? trackerEl.textContent.trim() : "";
      const statusEl = document.querySelector(".status.attribute .value") || document.querySelector("td.status");
      const assignedEl = document.querySelector(".assigned-to.attribute .value") || document.querySelector("td.assigned-to");
      const priorityEl = document.querySelector(".priority.attribute .value") || document.querySelector("td.priority");

      const parentLink = document.querySelector("div.subject h3 a[href*='/issues/']") || document.querySelector(".parent a[href*='/issues/']");
      let parentId = null;
      if (parentLink) {
        const pm = (parentLink.getAttribute("href") || "").match(/\/issues\/(\d+)/);
        if (pm) parentId = pm[1];
      }

      const children = [];
      document.querySelectorAll("#issue_tree table.list tr.issue").forEach((row) => {
        const a = row.querySelector("td.subject a");
        if (a) {
          const cm = (a.getAttribute("href") || "").match(/\/issues\/(\d+)/);
          if (cm) children.push({ id: cm[1], subject: a.textContent.trim() });
        }
      });

      const relations = [];
      document.querySelectorAll("#relations table.list tr.issue").forEach((row) => {
        const a = row.querySelector("td.subject a");
        if (a) {
          const rm = (a.getAttribute("href") || "").match(/\/issues\/(\d+)/);
          if (rm) {
            // 🤖[AI修正] Redmine は行の class "rel-<種類>" に向きを含めて出力する
            const rc = row.className.match(/(?:^|\s)rel-(\w+)/);
            const relType = rc ? rc[1] : "relates";
            relations.push({ issue_id: targetId, issue_to_id: rm[1], relation_type: relType });
          }
        }
      });

      const mentionRefs = [];
      const pushLinks = (root, where) => {
        if (!root) return;
        root.querySelectorAll("a[href*='/issues/']").forEach((a) => {
          const h = a.href || "";
          if (h.indexOf(baseUrl + "/issues/") !== 0) return;
          const lm = h.substring(baseUrl.length).match(/^\/issues\/(\d+)/);
          if (lm) mentionRefs.push({ id: lm[1], where });
        });
      };
      pushLinks(document.querySelector("div.issue div.description div.wiki"), "本文");
      document.querySelectorAll("#history div.journal").forEach((j) => {
        const na = j.querySelector("a[href*='#note-']");
        const nm = na ? (na.getAttribute("href") || "").match(/#note-(\d+)/) : null;
        pushLinks(j.querySelector("div.wiki"), nm ? "note-" + nm[1] : "コメント");
      });

      if (subject || statusEl) {
        domIssue = {
          id: targetId,
          subject: subject || "チケット #" + targetId,
          tracker: tracker ? { name: tracker } : null,
          status: statusEl ? { name: statusEl.textContent.trim() } : null,
          assigned_to: assignedEl ? { name: assignedEl.textContent.trim() } : null,
          priority: priorityEl ? { name: priorityEl.textContent.trim() } : null,
          parent: parentId ? { id: parentId } : null,
          children,
          relations,
          mentionRefs
        };
      }
    } catch (e) {}

    return {
      mode: "issue",
      baseUrl,
      pageUrl: href,
      pageTitle: document.title,
      issueIds: [targetId],
      domIssue
    };
  }

  // 2. ガントチャート・チケット一覧・ロードマップ等 (#content 内のチケットリンクを抽出)
  const seen = new Set();
  const issueIds = [];
  const addId = (id) => {
    if (id && !seen.has(id)) {
      seen.add(id);
      issueIds.push(id);
    }
  };

  // 🤖[AI追加] 別サーバのチケットへのリンクは番号を取り違えるため除外
  const sameServer = (a) => String(a.href).indexOf(baseUrl + "/issues/") === 0;

  const contentRoot = document.querySelector("#content") || document.body;
  if (contentRoot) {
    // 優先セレクタ: 一覧テーブル / ガント科目 / ロードマップ / カレンダー等
    const selectors = [
      "table.issues tr.issue td.id a[href*='/issues/']",
      "table.issues tr.issue td.subject a[href*='/issues/']",
      ".gantt_subjects_container .issue-subject a[href*='/issues/']",
      "div.issue-subject a[href*='/issues/']",
      "table.related-issues tr.issue a[href*='/issues/']",
      "a.issue[href*='/issues/']"
    ];
    for (const sel of selectors) {
      contentRoot.querySelectorAll(sel).forEach((a) => {
        const m = (a.getAttribute("href") || "").match(/\/issues\/(\d+)(?:$|[?#])/);
        if (m && sameServer(a)) addId(m[1]);
      });
    }
    // 上記で見つからなければ #content 内の全 /issues/123 リンクを走査（メニュー類は #content 外なので安全）
    if (issueIds.length === 0) {
      contentRoot.querySelectorAll("a[href*='/issues/']").forEach((a) => {
        const h = a.getAttribute("href") || "";
        const m = h.match(/\/issues\/(\d+)(?:$|[?#])/);
        if (m && sameServer(a)) addId(m[1]);
      });
    }
  }

  const isGantt = /\/issues\/gantt(?:\/|$)/.test(path) || !!document.querySelector(".gantt_subjects_container");
  return {
    mode: isGantt && issueIds.length > 0 ? "gantt" : (issueIds.length > 0 ? "list" : "empty"),
    baseUrl,
    pageUrl: href,
    pageTitle: document.title,
    issueIds: issueIds.slice(0, 200),
    domIssue: null
  };
}

// 🤖[AI修正] SW 停止でIDを失わないよう、開いている graph.html を都度検索する
async function openOrFocusGraphWindow() {
  const settingsData = await chrome.storage.local.get(SETTINGS_STORAGE);
  const settings = settingsData[SETTINGS_STORAGE] || {};
  const openMode = settings.openMode || "popup";
  const graphUrl = chrome.runtime.getURL("graph.html");

  const contexts = await chrome.runtime.getContexts({ contextTypes: ["TAB"] });
  const opened = contexts.find((c) => c.documentUrl === graphUrl);
  if (opened) {
    await chrome.tabs.update(opened.tabId, { active: true });
    await chrome.windows.update(opened.windowId, { focused: true });
    await chrome.runtime.sendMessage({ type: "RELOAD_LAUNCH_CONTEXT" }).catch(() => {});
    return;
  }

  if (openMode === "tab") {
    await chrome.tabs.create({ url: graphUrl });
  } else {
    await chrome.windows.create({ url: graphUrl, type: "popup", width: 1320, height: 880 });
  }
}

chrome.action.onClicked.addListener(async (tab) => {
  RmnavUsage.count("launch"); // 🤖[AI追加]
  let ctx = {
    mode: "empty",
    baseUrl: "",
    pageUrl: tab && tab.url ? tab.url : "",
    pageTitle: tab && tab.title ? tab.title : "",
    issueIds: [],
    domIssue: null,
    sourceTabId: tab ? tab.id : null,
    ts: Date.now()
  };

  if (tab && tab.id && tab.url && /^https?:\/\//i.test(tab.url)) {
    try {
      const results = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        func: extractRedminePageContext
      });
      if (results && results[0] && results[0].result) {
        ctx = {
          ...results[0].result,
          sourceTabId: tab.id,
          ts: Date.now()
        };
      }
    } catch (e) {
      console.warn("executeScript failed:", e);
    }
  }

  await chrome.storage.local.set({ [LAUNCH_CONTEXT_KEY]: ctx });
  await openOrFocusGraphWindow();
});

// 🤖[AI追加] ブラウザで開いた Redmine のチケット詳細を履歴に記録
// (キーと形式は graph.js の histKeyOf / saveToHistory / saveServer と一致させる)
function readRedmineMarks() {
  if (!document.querySelector('meta[name="description"][content="Redmine"]')) return null;
  const h2 = document.querySelector("#content h2");
  const project = document.querySelector("#header h1 .current-project");
  return {
    tracker: h2 ? h2.textContent.replace(/#\d+[\s\S]*$/, "").trim() : "",
    project: project ? project.textContent.trim() : ""
  };
}

async function recordVisit(tabId) {
  const run = async (func) => (await chrome.scripting.executeScript({ target: { tabId }, func }))[0].result;
  const marks = await run(readRedmineMarks);
  if (!marks) return;
  const ctx = await run(extractRedminePageContext);
  const issue = ctx.domIssue;
  if (!issue) return; // 権限なし・存在しない番号など

  const u = new URL(ctx.baseUrl);
  const key = "rmnav_history_" + u.origin + u.pathname.replace(/\/$/, "");
  const data = await chrome.storage.local.get([key, "rmnav_servers"]);
  const hist = (data[key] || []).filter((h) => String(h.id) !== issue.id);
  hist.unshift({
    id: issue.id,
    subject: issue.subject,
    tracker: marks.tracker,
    status: issue.status ? issue.status.name : "",
    project: marks.project,
    baseUrl: ctx.baseUrl,
    ts: Date.now()
  });
  const servers = (data.rmnav_servers || []).filter((s) => s.baseUrl !== ctx.baseUrl);
  servers.unshift({ baseUrl: ctx.baseUrl, lastUsed: Date.now() });
  await chrome.storage.local.set({ [key]: hist.slice(0, 200), rmnav_servers: servers.slice(0, 10) });
  await RmnavUrls.add(ctx.baseUrl);
}

let recordQueue = Promise.resolve(); // 複数タブの同時読込で上書きし合わないよう直列化
chrome.tabs.onUpdated.addListener((tabId, info, tab) => {
  if (info.status !== "complete" || !/^https?:\/\/[^?#]*\/issues\/\d+\/?(?:[?#]|$)/i.test(tab.url || "")) return;
  recordQueue = recordQueue.then(() => recordVisit(tabId)).catch((e) => console.warn("recordVisit failed:", e));
});

// 指定 baseUrl に一致する API キーを検索
async function findApiKey(baseUrl) {
  if (!baseUrl) return null;
  const data = await chrome.storage.local.get(API_KEYS_STORAGE);
  const map = data[API_KEYS_STORAGE] || {};
  const norm = baseUrl.replace(/\/$/, "").toLowerCase();
  for (const [k, v] of Object.entries(map)) {
    if (k.replace(/\/$/, "").toLowerCase() === norm && v) {
      return v;
    }
  }
  return null;
}

// 🤖[AI追加] 取得・検索の失敗ログ (直近100件)。API キーは記録しない
let logQueue = Promise.resolve();
function logError(entry) {
  console.warn("rmnav fetch failed:", entry);
  logQueue = logQueue.then(async () => {
    const list = (await chrome.storage.local.get("rmnav_error_log")).rmnav_error_log || [];
    list.unshift({ time: new Date().toLocaleString("ja-JP"), ...entry });
    await chrome.storage.local.set({ rmnav_error_log: list.slice(0, 100) });
  }).catch(() => {});
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || !msg.type) return false;

  if (msg.type === "FETCH_REDMINE_JSON") {
    (async () => {
      const { url, baseUrl, timeout } = msg;
      const apiKey = await findApiKey(baseUrl);
      const ctrl = new AbortController();
      const tm = setTimeout(() => ctrl.abort(), timeout || 8000);
      const t0 = Date.now();
      let httpStatus = 0;
      try {
        const headers = { Accept: "application/json" };
        if (apiKey) {
          headers["X-Redmine-API-Key"] = apiKey;
        }
        const res = await fetch(url, {
          headers,
          credentials: apiKey ? "omit" : "include",
          signal: ctrl.signal
        });
        const elapsed = Date.now() - t0;
        httpStatus = res.status;
        if (!res.ok) {
          logError({ url, status: res.status, elapsedMs: elapsed, hasApiKey: !!apiKey, body: (await res.text().catch(() => "")).slice(0, 200) });
          sendResponse({ ok: false, status: res.status, elapsed, hasApiKey: !!apiKey });
          return;
        }
        const json = await res.json();
        sendResponse({ ok: true, status: res.status, elapsed, data: json, hasApiKey: !!apiKey });
      } catch (err) {
        const error = ctrl.signal.aborted ? "timeout (abort)" : err && err.message ? err.message : String(err);
        logError({ url, status: httpStatus, elapsedMs: Date.now() - t0, hasApiKey: !!apiKey, error });
        sendResponse({
          ok: false,
          status: 0,
          elapsed: Date.now() - t0,
          error,
          hasApiKey: !!apiKey
        });
      } finally {
        clearTimeout(tm);
      }
    })();
    return true;
  }

  if (msg.type === "PUT_REDMINE_ISSUE") {
    (async () => {
      const { url, baseUrl, body } = msg;
      const apiKey = await findApiKey(baseUrl);
      const ctrl = new AbortController();
      const tm = setTimeout(() => ctrl.abort(), 10000);
      const t0 = Date.now();
      try {
        const headers = {
          "Content-Type": "application/json",
          Accept: "application/json"
        };
        if (apiKey) {
          headers["X-Redmine-API-Key"] = apiKey;
        }
        const res = await fetch(url, {
          method: "PUT",
          headers,
          body: JSON.stringify(body),
          credentials: apiKey ? "omit" : "include",
          signal: ctrl.signal
        });
        const elapsed = Date.now() - t0;
        if (!res.ok) {
          let errText = "";
          try { errText = await res.text(); } catch (e) {}
          sendResponse({ ok: false, status: res.status, elapsed, error: errText, hasApiKey: !!apiKey });
          return;
        }
        sendResponse({ ok: true, status: res.status, elapsed, hasApiKey: !!apiKey });
      } catch (err) {
        sendResponse({
          ok: false,
          status: 0,
          elapsed: Date.now() - t0,
          error: err && err.message ? err.message : String(err),
          hasApiKey: !!apiKey
        });
      } finally {
        clearTimeout(tm);
      }
    })();
    return true;
  }

  if (msg.type === "OPEN_OPTIONS") {
    chrome.runtime.openOptionsPage();
    sendResponse({ ok: true });
    return false;
  }

  return false;
});
