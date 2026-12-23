// 🤖 AI生成: 全 Redmine 横断のインクリメンタル検索
(function () {
  const INTERVAL_MS = 5000; // 検索開始の最小間隔
  const SETTLE_MS = 300; // 連続打鍵をまとめる
  const LIMIT = 25; // サーバごとの表示件数
  const TIMEOUT_MS = 60000; // 1回の要求の上限
  const PAGE = 100; // search.json の1回の上限
  const MAX_IDS = 500; // 更新順の並べ替え対象
  const app = window.RmnavApp;
  const input = document.getElementById("rm-search");
  const panel = document.getElementById("search-results");
  if (!app || !input || !panel) return;

  const HIDDEN_KEY = "rmnav_search_hidden"; // 表示を抑制したサーバ
  const aiBox = document.getElementById("rm-ai");
  const aiStatus = document.getElementById("rm-ai-status");
  const hidden = new Set();
  const STATUS_KEY = "rmnav_search_hidden_status"; // 表示しないステータス
  const hiddenStatus = new Set();
  let session = null;
  let timer = null;
  let lastQuery = "";
  let lastSearchAt = 0;
  let seq = 0; // 古い検索の応答を捨てる

  function el(tag, className, text) {
    const e = document.createElement(tag);
    if (className) e.className = className;
    if (text) e.textContent = text;
    return e;
  }

  function formatDate(iso) {
    const d = new Date(iso);
    const pad = (n) => String(n).padStart(2, "0");
    return isNaN(d) ? "" : d.getFullYear() + "/" + pad(d.getMonth() + 1) + "/" + pad(d.getDate()) + " " + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  function resultRow(base, issue) {
    const row = el("div", "search-item");
    row.dataset.updated = String(Date.parse(issue.updated_on) || 0);
    const title = (issue.tracker ? issue.tracker.name + " " : "") + "#" + issue.id +
      (issue.status ? " (" + issue.status.name + ")" : "") + ": " + (issue.subject || "");
    const main = el("button", "search-title", title);
    main.title = "関係図を表示";
    main.onclick = async () => {
      panel.hidden = true;
      await app.addHistory(issue, base); // 詳細の取得に失敗しても履歴に残す
      app.openIssue(String(issue.id), base);
    };
    const link = el("a", "search-open", "↗");
    link.href = base + "/issues/" + issue.id;
    link.target = "_blank";
    link.rel = "noopener";
    link.title = "ブラウザで開く";
    link.onclick = () => { app.addHistory(issue, base); };
    row.append(el("span", "search-date", formatDate(issue.updated_on)), el("span", "search-server", app.serverLabel(base)), main, link);
    return row;
  }

  // 端末内の Gemini Nano (Prompt API) で質問文を検索語に変換。外部送信なし
  const AI_OPTIONS = {
    expectedInputs: [{ type: "text", languages: ["ja", "en"] }],
    expectedOutputs: [{ type: "text", languages: ["ja"] }]
  };

  async function enableAi() {
    if (session) return true;
    if (!("LanguageModel" in self)) throw new Error("この Chrome では Gemini Nano (Prompt API) を利用できません");
    const availability = await LanguageModel.availability(AI_OPTIONS);
    if (availability === "unavailable") throw new Error("この端末では Gemini Nano を利用できません");
    // 取得済みでも進捗通知が来るため、未取得のときだけ表示する
    let downloading = availability !== "available";
    aiStatus.textContent = "AI 準備中...";
    session = await LanguageModel.create({
      ...AI_OPTIONS,
      initialPrompts: [{
        role: "system",
        content: "あなたは Redmine 検索の補助です。質問を検索語に変換し、JSON 配列で返します。各要素はチケットの件名や本文に現れそうな短い単語(1〜2語)で、最大4件。日本語の語と英語の語を必ず両方含めます (質問が英語でも日本語の語を加える)。説明は不要です。"
      }],
      monitor(m) {
        m.addEventListener("downloadprogress", (e) => {
          if (downloading) aiStatus.textContent = "AI モデル取得中 " + Math.round(e.loaded * 100) + "%";
        });
      }
    });
    downloading = false; // create 完了後に届く通知は無視
    aiStatus.textContent = "";
    return true;
  }

  async function toKeywords(question) {
    const clone = await session.clone(); // 前の質問の影響を残さない
    try {
      const schema = { type: "array", items: { type: "string" }, minItems: 2, maxItems: 4 };
      const words = JSON.parse(await clone.prompt(question, { responseConstraint: schema }));
      return Array.from(new Set(words.map((w) => String(w).trim()).filter(Boolean))).slice(0, 4);
    } finally {
      clone.destroy();
    }
  }

  // 全サーバをまとめて更新の新しい順に差し込む
  function insertByUpdated(list, row) {
    const older = Array.from(list.children).find((c) => Number(c.dataset.updated) < Number(row.dataset.updated));
    list.insertBefore(row, older || null);
  }

  // 失敗時は原因を追えるよう、段階・経過時間・エラー内容を持ち帰る
  async function getJson(base, path) {
    const step = path.startsWith("/search.json") ? "検索" : "更新日時の取得";
    const started = Date.now();
    let res;
    try {
      res = await chrome.runtime.sendMessage({ type: "FETCH_REDMINE_JSON", url: base + path, baseUrl: base, timeout: TIMEOUT_MS });
    } catch (e) {
      res = { ok: false, status: 0, error: e.message };
    }
    return { ...(res || { ok: false, status: 0 }), step, seconds: Math.round((Date.now() - started) / 1000) };
  }

  // search.json の日時は作成日時のため、該当IDを issues.json に渡して更新日時順で取り直す
  async function searchIds(base, query) {
    const page = (offset) => getJson(base, "/search.json?q=" + encodeURIComponent(query) + "&issues=1&limit=" + PAGE + "&offset=" + offset);
    const first = await page(0);
    if (!first.ok || !first.data || !Array.isArray(first.data.results)) return { res: first };
    const total = first.data.total_count || first.data.results.length;
    const offsets = [];
    for (let o = PAGE; o < Math.min(total, MAX_IDS); o += PAGE) offsets.push(o);
    const pages = [first];
    for (const offset of offsets) { // サーバ負荷を抑えるため順に取得
      const next = await page(offset);
      if (!next.ok) return { res: next };
      pages.push(next);
    }
    return { res: first, total, ids: pages.flatMap((p) => p.data.results).filter((r) => /^issue/.test(r.type)).map((r) => r.id) };
  }

  async function findIssues(base, queries) {
    const found = await Promise.all(queries.map((q) => searchIds(base, q)));
    const failed = found.find((f) => !f.ids);
    if (failed) return { res: failed.res };
    const ids = Array.from(new Set(found.flatMap((f) => f.ids))).sort((a, b) => b - a);
    const total = found.length === 1 ? found[0].total : ids.length;
    if (!ids.length) return { res: found[0].res, total: 0, issues: [] };
    const res = await getJson(base, "/issues.json?issue_id=" + ids.slice(0, MAX_IDS).join(",") + "&status_id=*&sort=updated_on:desc&limit=" + PAGE);
    if (!res.ok || !res.data || !Array.isArray(res.data.issues)) return { res };
    return { res, total, issues: res.data.issues };
  }

  // サーバとステータスの指定を反映し、サーバごとに更新の新しい順で LIMIT 件まで表示
  function applyFilter() {
    const shown = {};
    panel.querySelectorAll(".search-item").forEach((row) => {
      const base = row.dataset.base;
      const pass = !hidden.has(base) && !hiddenStatus.has(row.dataset.status);
      if (pass) shown[base] = (shown[base] || 0) + 1;
      row.hidden = !pass || shown[base] > LIMIT;
    });
  }

  function addStatusFilter(name) {
    const bar = panel.querySelector(".search-statuses");
    if (!bar || Array.from(bar.querySelectorAll("input")).some((i) => i.value === name)) return;
    const label = el("label", "search-status");
    const box = el("input");
    box.type = "checkbox";
    box.value = name;
    box.checked = !hiddenStatus.has(name);
    box.onchange = () => {
      if (box.checked) hiddenStatus.delete(name);
      else hiddenStatus.add(name);
      applyFilter();
      chrome.storage.local.set({ [STATUS_KEY]: Array.from(hiddenStatus) });
    };
    label.append(box, el("span", "", name));
    bar.appendChild(label);
  }

  async function searchServer(base, queries, mySeq, head, list) {
    const { res, total, issues } = await findIssues(base, queries);
    if (mySeq !== seq) return;

    const name = app.serverLabel(base);
    if (!issues) {
      const status = res.status;
      const cause = /abort/i.test(res.error || "") ? "時間切れ" : res.error || "接続不可";
      const reason = status === 401 ? "APIキーの登録が必要 (HTTP 401)" :
        (status && !res.error ? "HTTP " + status : cause) + " [" + res.step + " " + res.seconds + "秒]";
      head.lastChild.textContent = name + " — 検索失敗: " + reason;
      head.classList.add("error");
      if (status === 401) {
        const btn = el("button", "search-settings", "⚙️ APIキーを入力");
        btn.onclick = () => chrome.runtime.sendMessage({ type: "OPEN_OPTIONS" });
        head.appendChild(btn);
      }
      return;
    }
    head.lastChild.textContent = name + " — " + total + " 件" +
      (total > LIMIT ? " (更新の新しい順に " + LIMIT + " 件まで表示)" : "") +
      (total > issues.length ? " ※状態の絞込みは新しい " + issues.length + " 件が対象" : "") +
      (total > MAX_IDS ? " ※作成の新しい " + MAX_IDS + " 件が並べ替えの対象" : "") +
      (res.hasApiKey ? "" : " ※APIキー未登録のため公開分のみの場合あり");
    issues.forEach((issue) => {
      const row = resultRow(base, issue);
      row.dataset.base = base;
      row.dataset.status = issue.status ? issue.status.name : "(なし)";
      addStatusFilter(row.dataset.status);
      insertByUpdated(list, row);
    });
    applyFilter();
  }

  async function search() {
    await ready; // 保存済みの指定を読んでから検索
    const query = input.value.trim();
    if (!query || query === lastQuery) return;
    const mySeq = ++seq;
    lastQuery = query;
    lastSearchAt = Date.now();
    RmnavUsage.count("search");
    const servers = await RmnavUrls.load(); // 対象: Base URL 一覧の全サーバ
    if (mySeq !== seq) return;

    let queries = [query];
    if (aiBox.checked) {
      aiStatus.textContent = "AI が検索語を作成中...";
      try {
        await enableAi();
        queries = await toKeywords(query);
        aiStatus.textContent = "";
      } catch (e) {
        aiStatus.textContent = "AI 失敗 (入力文字列のまま検索): " + e.message;
        queries = [query];
      }
      if (mySeq !== seq) return;
      if (!queries.length) queries = [query];
    }

    panel.textContent = "";
    panel.hidden = false;
    if (aiBox.checked) panel.appendChild(el("div", "search-head", "🤖 AI の検索語 (いずれかに一致): " + queries.join(" / ")));
    if (!servers.length) {
      panel.appendChild(el("div", "search-head error", "検索対象のサーバがありません。⚙️ 設定で API キーを登録してください。"));
      return;
    }
    const heads = el("div", "search-heads");
    const list = el("div");
    const statuses = el("div", "search-statuses");
    heads.appendChild(statuses);
    panel.append(heads, list);
    servers.forEach((base) => {
      const head = el("label", "search-head search-server-head");
      const name = app.serverLabel(base);
      let searched = false;
      const run = () => {
        searched = true;
        head.classList.remove("error");
        head.lastChild.textContent = name + " — 検索中...";
        searchServer(base, queries, mySeq, head, list); // 応答した順に差し込む
      };
      const show = el("input");
      show.type = "checkbox";
      show.checked = !hidden.has(base);
      show.title = "このサーバを検索";
      show.onchange = () => {
        if (show.checked) hidden.delete(base);
        else hidden.add(base);
        if (show.checked && !searched) run();
        applyFilter();
        chrome.storage.local.set({ [HIDDEN_KEY]: Array.from(hidden) });
      };
      head.append(show, el("span", "", name + " — 検索対象外"));
      heads.appendChild(head);
      if (show.checked) run(); // 応答した順に差し込む
    });
  }

  // 前回の検索から5秒以上経過し、文字列が変わっていれば検索 (経過前なら5秒の時点で実行)
  function schedule() {
    clearTimeout(timer);
    if (!input.value.trim()) {
      seq++;
      lastQuery = "";
      panel.hidden = true;
      return;
    }
    if (!lastQuery) {
      panel.textContent = "";
      panel.appendChild(el("div", "search-head", "検索中..."));
    }
    panel.hidden = false;
    timer = setTimeout(search, Math.max(SETTLE_MS, lastSearchAt + INTERVAL_MS - Date.now()));
  }

  input.addEventListener("input", (e) => {
    if (!e.isComposing) schedule(); // 日本語変換中は確定を待つ
  });
  input.addEventListener("compositionend", schedule);
  const ready = chrome.storage.local.get(HIDDEN_KEY).then((d) => (d[HIDDEN_KEY] || []).forEach((b) => hidden.add(b)));
  chrome.storage.local.get(STATUS_KEY).then((d) => (d[STATUS_KEY] || []).forEach((n) => hiddenStatus.add(n)));
  aiBox.onchange = async () => {
    aiStatus.textContent = "";
    if (aiBox.checked) {
      try {
        await enableAi(); // モデル取得にはクリック操作が必要
      } catch (e) {
        aiBox.checked = false;
        aiStatus.textContent = e.message;
        return;
      }
    }
    lastQuery = "";
    schedule();
  };

  const reopen = () => {
    if (input.value.trim() && panel.childElementCount) panel.hidden = false;
  };
  input.addEventListener("focus", reopen);
  input.addEventListener("click", reopen);
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || panel.hidden) return;
    e.preventDefault(); // 検索欄の文字は残す
    panel.hidden = true;
  });
  document.addEventListener("mousedown", (e) => {
    if (!e.target.closest("#search-bar")) panel.hidden = true;
  });
})();
