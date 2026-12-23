// 🤖 AI生成: GUI 機能ごとの利用回数の記録 (ブラウザ内のみ。入力内容は記録しない)
(function () {
  const KEY = "rmnav_usage";

  // [ID, 表示名, イベント, セレクタ]。セレクタが無いものは各処理から count() を呼ぶ
  const FEATURES = [
    ["launch", "拡張アイコンから起動"],
    ["view-graph", "グラフ表示に切替", "click", "#btn-view-graph"],
    ["view-gantt", "ガント表示に切替", "click", "#btn-view-gantt"],
    ["add-issue", "チケット番号で追加", "click", "#btn-add-issue"],
    ["expand-selected", "関連展開 (ツールバー)", "click", "#btn-expand-selected"],
    ["fit", "フィット", "click", "#btn-fit"],
    ["layout-free", "自由配置", "click", "#btn-layout-free"],
    ["layout-ud", "ツリー(上下)", "click", "#btn-layout-hier-ud"],
    ["layout-lr", "ツリー(左右)", "click", "#btn-layout-hier-lr"],
    ["physics", "物理演算", "click", "#btn-physics"],
    ["legend", "凡例", "click", "#btn-legend"],
    ["tooltip", "ホバー情報", "click", "#btn-tooltip"],
    ["history-toggle", "履歴の開閉", "click", "#btn-history"],
    ["history-open", "履歴から開く", "click", ".hist-item"],
    ["history-clear", "履歴をクリア", "click", "#btn-hist-clear"],
    ["options", "設定を開く", "click", "#btn-options"],
    ["help", "ヘルプ", "click", "#btn-help"],
    ["origin-link", "起点リンク", "click", "#origin-issue-link"],
    ["filter-rel", "表示関連のチェック", "change", ".filter-bar input[type=checkbox]"],
    ["filter-all", "関連の全選択", "click", "#btn-filter-all"],
    ["filter-none", "関連の全解除", "click", "#btn-filter-none"],
    ["node-click", "ノードをクリック"],
    ["node-dblclick", "ノードをダブルクリック"],
    ["node-drag", "ノードを移動"],
    ["sidebar-open", "詳細: Redmineで開く", "click", "#btn-open-redmine"],
    ["sidebar-expand", "詳細: 関連展開", "click", "#btn-expand-this"],
    ["sidebar-remove", "詳細: 除外", "click", "#btn-remove-this"],
    ["sidebar-link", "詳細: 説明内のリンク", "click", "#sidebar-body a"],
    ["sidebar-close", "詳細を閉じる", "click", "#btn-close-sidebar"],
    ["search", "検索の実行"],
    ["search-ai", "AI検索の切替", "change", "#rm-ai"],
    ["search-open", "検索結果を開く", "click", ".search-title"],
    ["search-browser", "検索結果をブラウザで開く", "click", ".search-open"],
    ["search-server", "検索サーバの切替", "change", ".search-server-head input"],
    ["search-status", "検索ステータスの絞込み", "change", ".search-status input"],
    ["gantt-zoom", "ガント: 表示単位", "change", "#gantt-zoom-select"],
    ["gantt-today", "ガント: 今日", "click", "#btn-gantt-today"],
    ["gantt-fit", "ガント: 全体", "click", "#btn-gantt-fit"],
    ["gantt-page-only", "ガント: 元ページのみ", "change", "#chk-gantt-page-only"],
    ["gantt-open-only", "ガント: 未完了のみ", "change", "#chk-gantt-open-only"],
    ["gantt-search", "ガント: 絞込入力", "change", "#gantt-search"],
    ["gantt-row", "ガント: 行を選択", "click", ".gantt-left-row"],
    ["gantt-date", "ガント: 日付入力", "change", ".gantt-date-input"],
    ["gantt-pct", "ガント: 進捗入力", "change", ".gantt-pct-input"],
    ["gantt-drag", "ガント: バーをドラッグ"],
    ["gantt-save", "ガント: Redmineへ保存", "click", "#btn-gantt-save"],
    ["gantt-discard", "ガント: 破棄", "click", "#btn-gantt-discard"]
  ];

  let queue = Promise.resolve(); // 連続操作で欠落しないよう直列化
  function count(id) {
    queue = queue.then(async () => {
      const data = (await chrome.storage.local.get(KEY))[KEY] || { since: Date.now(), items: {} };
      const item = data.items[id] || { count: 0 };
      data.items[id] = { count: item.count + 1, last: Date.now() };
      await chrome.storage.local.set({ [KEY]: data });
    }).catch(() => {});
  }

  self.RmnavUsage = { KEY, FEATURES, count };

  // ナビ画面の操作を一括で拾う (再描画で要素が消える前に捕捉)
  if (typeof document !== "undefined" && document.getElementById("network")) {
    ["click", "change"].forEach((type) => {
      document.addEventListener(type, (e) => {
        const hit = FEATURES.find((f) => f[2] === type && e.target.closest && e.target.closest(f[3]));
        if (hit) count(hit[0]);
      }, true);
    });
  }
})();
