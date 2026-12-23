(function () {
  const API_KEYS_STORAGE = "rmnav_api_keys";
  const SETTINGS_STORAGE = "rmnav_settings";

  function maskKey(k) {
    if (!k) return "";
    if (k.length <= 8) return "****";
    return k.slice(0, 4) + "..." + k.slice(-4);
  }

  async function loadSettings() {
    const data = await chrome.storage.local.get(SETTINGS_STORAGE);
    const settings = data[SETTINGS_STORAGE] || {};
    const mode = settings.openMode || "popup";
    document.querySelectorAll('input[name="openMode"]').forEach((el) => {
      el.checked = el.value === mode;
      el.onchange = async () => {
        if (el.checked) {
          await chrome.storage.local.set({ [SETTINGS_STORAGE]: { ...settings, openMode: el.value } });
          document.getElementById("mode-msg").textContent = "保存しました: " + (el.value === "popup" ? "ポップアップ" : "通常タブ");
        }
      };
    });
  }

  async function renderKeys() {
    const data = await chrome.storage.local.get(API_KEYS_STORAGE);
    const map = data[API_KEYS_STORAGE] || {};
    const tbody = document.getElementById("key-tbody");
    // 🤖[AI修正] キー未登録の URL も一覧に表示
    const entries = (await RmnavUrls.load()).map((url) => {
      const found = Object.keys(map).find((k) => RmnavUrls.same(k, url));
      return [url, found ? map[found] : ""];
    });
    if (entries.length === 0) {
      tbody.innerHTML = '<tr><td colspan="3" style="color:#94a3b8;text-align:center;">登録されたサーバはありません</td></tr>';
      return;
    }
    tbody.innerHTML = "";
    entries.forEach(([url, key]) => {
      const tr = document.createElement("tr");
      const tdUrl = document.createElement("td");
      tdUrl.textContent = url;
      const tdKey = document.createElement("td");
      tdKey.textContent = key ? maskKey(key) : "未登録";
      tdKey.style.fontFamily = "monospace";
      const tdOp = document.createElement("td");
      const btn = document.createElement("button");
      btn.className = "btn btn-del";
      btn.textContent = "削除";
      btn.onclick = async () => {
        // 🤖[AI修正] 履歴側の登録も削除 (誤登録の後始末)
        if (!confirm(url + "\nこのサーバの登録・API キー・履歴を削除しますか?")) return;
        const data = await chrome.storage.local.get("rmnav_servers");
        const servers = data.rmnav_servers || [];
        const gone = servers.filter((s) => RmnavUrls.same(s.baseUrl, url)).map((s) => s.baseUrl).concat(url);
        await chrome.storage.local.remove(gone.map((u) => {
          const p = new URL(u);
          return "rmnav_history_" + p.origin + p.pathname.replace(/\/$/, "");
        }));
        await chrome.storage.local.set({ rmnav_servers: servers.filter((s) => !RmnavUrls.same(s.baseUrl, url)) });
        const cur = (await chrome.storage.local.get(API_KEYS_STORAGE))[API_KEYS_STORAGE] || {};
        Object.keys(cur).filter((k) => RmnavUrls.same(k, url)).forEach((k) => delete cur[k]);
        await chrome.storage.local.set({ [API_KEYS_STORAGE]: cur });
        await RmnavUrls.remove(url);
        renderKeys();
      };
      tdOp.appendChild(btn);
      tr.appendChild(tdUrl);
      tr.appendChild(tdKey);
      tr.appendChild(tdOp);
      tbody.appendChild(tr);
    });
  }

  document.getElementById("btn-save-key").onclick = async () => {
    const url = document.getElementById("inp-url").value.trim().replace(/\/$/, "");
    const key = document.getElementById("inp-key").value.trim();
    const msgEl = document.getElementById("key-msg");
    if (!/^https?:\/\/[^\s/]+/i.test(url)) {
      msgEl.className = "msg err";
      msgEl.textContent = "Base URL (http:// または https://) を入力してください。";
      return;
    }
    const data = await chrome.storage.local.get(API_KEYS_STORAGE);
    const map = data[API_KEYS_STORAGE] || {};
    if (key) {
      map[url] = key;
      await chrome.storage.local.set({ [API_KEYS_STORAGE]: map });
    }
    await RmnavUrls.add(url);
    document.getElementById("inp-key").value = "";
    msgEl.className = "msg";
    msgEl.textContent = "保存しました: " + url;
    renderKeys();
  };

  document.getElementById("btn-test-key").onclick = async () => {
    const url = document.getElementById("inp-url").value.trim().replace(/\/$/, "");
    const key = document.getElementById("inp-key").value.trim();
    const msgEl = document.getElementById("key-msg");
    if (!url) {
      msgEl.className = "msg err";
      msgEl.textContent = "Base URL を入力してください。";
      return;
    }
    msgEl.className = "msg";
    msgEl.textContent = "接続確認中...";
    try {
      const headers = { Accept: "application/json" };
      if (key) headers["X-Redmine-API-Key"] = key;
      const res = await fetch(url + "/users/current.json", { headers, credentials: key ? "omit" : "include" });
      if (res.ok) {
        const json = await res.json();
        const login = json.user ? json.user.login : "(unknown)";
        msgEl.className = "msg";
        msgEl.textContent = "接続成功 (HTTP 200) — login: " + login;
      } else {
        msgEl.className = "msg err";
        msgEl.textContent = "接続失敗: HTTP " + res.status;
      }
    } catch (e) {
      msgEl.className = "msg err";
      msgEl.textContent = "接続エラー: " + (e && e.message ? e.message : e);
    }
  };

  // 🤖[AI追加] 失敗ログの表示
  const LOG_KEY = "rmnav_error_log";
  const logEl = document.getElementById("error-log");
  async function renderLog() {
    const list = (await chrome.storage.local.get(LOG_KEY))[LOG_KEY] || [];
    logEl.textContent = list.length ? list.map((e) =>
      e.time + "  HTTP " + e.status + "  " + (e.elapsedMs / 1000).toFixed(1) + "秒  APIキー" + (e.hasApiKey ? "あり" : "なし") +
      "\n  " + e.url + (e.error ? "\n  " + e.error : "") + (e.body ? "\n  " + e.body : "")).join("\n\n") : "失敗はありません";
  }
  document.getElementById("btn-log-copy").onclick = async () => {
    await navigator.clipboard.writeText(logEl.textContent);
    document.getElementById("log-msg").textContent = "コピーしました";
  };
  document.getElementById("btn-log-clear").onclick = () => chrome.storage.local.remove(LOG_KEY);
  chrome.storage.onChanged.addListener((changes) => { if (changes[LOG_KEY]) renderLog(); });

  // 🤖[AI追加] 利用回数の表示 (未使用の機能も 0 回で表示)
  const usageBody = document.getElementById("usage-tbody");
  async function renderUsage() {
    const data = (await chrome.storage.local.get(RmnavUsage.KEY))[RmnavUsage.KEY] || { items: {} };
    const rows = RmnavUsage.FEATURES.map(([id, name]) => ({ name, count: 0, ...data.items[id] })).sort((a, b) => b.count - a.count);
    document.getElementById("usage-since").textContent = data.since ? "集計開始: " + new Date(data.since).toLocaleString("ja-JP") : "記録はまだありません";
    usageBody.textContent = "";
    rows.forEach((r) => {
      const tr = document.createElement("tr");
      [r.name, r.count, r.last ? new Date(r.last).toLocaleString("ja-JP") : "-"].forEach((v) => {
        const td = document.createElement("td");
        td.textContent = v;
        tr.appendChild(td);
      });
      usageBody.appendChild(tr);
    });
  }
  document.getElementById("btn-usage-copy").onclick = async () => {
    const lines = Array.from(usageBody.rows).map((r) => Array.from(r.cells).map((c) => c.textContent).join("\t"));
    await navigator.clipboard.writeText([document.getElementById("usage-since").textContent, "機能\t回数\t最終利用"].concat(lines).join("\n"));
    document.getElementById("usage-msg").textContent = "コピーしました";
  };
  document.getElementById("btn-usage-reset").onclick = () => {
    if (confirm("利用回数の記録を消去しますか?")) chrome.storage.local.remove(RmnavUsage.KEY);
  };
  chrome.storage.onChanged.addListener((changes) => { if (changes[RmnavUsage.KEY]) renderUsage(); });
  renderUsage();

  renderLog();
  loadSettings();
  renderKeys();
})();
