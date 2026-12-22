// 🤖 AI生成: Redmine の Base URL 一覧 (API キー・履歴の削除とは独立して保持)
(function () {
  const KEY = "rmnav_base_urls";
  const norm = (u) => String(u || "").trim().replace(/\/+$/, "");
  const same = (a, b) => norm(a).toLowerCase() === norm(b).toLowerCase();

  function unique(urls) {
    return urls.map(norm).filter(Boolean).reduce((list, u) => (list.some((x) => same(x, u)) ? list : list.concat(u)), []);
  }

  async function load() {
    const data = await chrome.storage.local.get([KEY, "rmnav_api_keys", "rmnav_servers"]);
    if (Array.isArray(data[KEY])) return data[KEY];
    // 初回のみ: 閲覧済みサーバ (実際の大文字小文字を優先) と登録済みキーから引き継ぐ
    const list = unique((data.rmnav_servers || []).map((s) => s.baseUrl).concat(Object.keys(data.rmnav_api_keys || {})));
    await chrome.storage.local.set({ [KEY]: list });
    return list;
  }

  let queue = Promise.resolve(); // 同時更新で欠落しないよう直列化
  function update(fn) {
    const next = queue.then(async () => chrome.storage.local.set({ [KEY]: unique(fn(await load())) }));
    queue = next.catch(() => {});
    return next;
  }

  self.RmnavUrls = {
    load,
    same,
    add: (url) => update((list) => list.concat(url)),
    remove: (url) => update((list) => list.filter((u) => !same(u, url)))
  };
})();
