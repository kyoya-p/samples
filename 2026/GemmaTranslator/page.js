// 🤖 AI生成: Gemma 翻訳(Chrome 拡張)のページ翻訳。background.js が開いているタブへ注入する(右クリック「ページを Gemma で翻訳 / 元に戻す」・Alt+P)。
// ChromeExt/NanoTranslator の content.js を参考にした。ページ内の文(テキストノード)を集め、background.js へ {type:"gemma-batch"} で渡して
// まとめて翻訳し、その場で置き換える。表示中の部分から順に訳し、スクロール・ページの更新で現れた未翻訳の部分も追加で訳す。
// もう一度実行すると原文に戻して終了する。右下のバッジで 原文/訳文 の切り替え・訳先(日本語へ/英語へ)の変更・終了ができる。
(() => {
  if (globalThis.__gemmaPage) { globalThis.__gemmaPage.stop(); return; }

  const KEY = "gt.page.target";
  const LABEL = { ja: "日本語へ", en: "英語へ" };
  const MAX_ITEMS = 40, MAX_CHARS = 2500; // 1 回にまとめて訳す件数・文字数(ブックマークレットと同じ)
  const SKIP = "script,style,noscript,textarea,input,select,option,code,pre,kbd,samp,svg,math,template,[contenteditable],[translate=no],.notranslate";

  let target = "ja", shown = true, gen = 0, busy = false, dirty = false, failed = 0, doneCount = 0, lastErr = "";
  let orig = new Map(); // テキストノード -> [原文, 訳文]
  let skipped = new WeakSet(); // 訳さなかった(訳が空・訳せなかった)ノード
  let timer = 0, observer = null;

  // ---- バッジ(Shadow DOM でページの CSS から切り離す) ----
  const host = document.createElement("gemma-translate-badge");
  host.style.cssText = "all:initial;position:fixed;z-index:2147483647;right:12px;bottom:12px";
  const root = host.attachShadow({ mode: "closed" });
  root.innerHTML = `<style>
    .b{display:flex;align-items:center;gap:8px;padding:6px 10px;border-radius:8px;background:#1f2937;color:#f9fafb;font:13px/1.5 system-ui,"Segoe UI","Yu Gothic UI",sans-serif;box-shadow:0 2px 10px rgba(0,0,0,.35)}
    .t{font-weight:600}.m{max-width:260px;color:#d1d5db;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    select,button{font:inherit;color:#f9fafb;background:#374151;border:1px solid #4b5563;border-radius:5px;padding:1px 6px;cursor:pointer}
    button:disabled{opacity:.5;cursor:default}button.x{background:none;border:none;font-size:15px;padding:0 2px;color:#9ca3af}button.x:hover{color:#fff}
  </style><div class="b"><span class="t">Gemma</span><span class="m" id="m"></span>
    <select id="tg" title="訳先"><option value="ja">日本語へ</option><option value="en">英語へ</option></select>
    <button id="sw" title="原文と訳文を切り替える">原文を表示</button><button class="x" id="x" title="原文に戻して終了">✕</button></div>`;
  const $ = (id) => root.getElementById(id);
  document.documentElement.appendChild(host);
  const msg = (s) => { $("m").textContent = s; $("m").title = s; };
  const updateSwitch = () => { $("sw").textContent = shown ? "原文を表示" : "訳文を表示"; $("sw").disabled = !orig.size; };

  // ---- 収集: 未翻訳のテキストノードを同じ文ごとにまとめ、表示中→近い順に並べる ----
  function wanted(s) {
    if (!/\p{L}/u.test(s)) return false;
    if (!/\s/.test(s) && /[\d_]/.test(s)) return false; // 識別子(RMM1.10, SSDI_RMM_All など)
    if (target === "ja") return !/[぀-ヿ]/.test(s) && /[^\p{Script=Han}\P{L}]/u.test(s); // かな入り・漢字だけは日本語とみなす
    return /[぀-ヿ一-鿿]/.test(s); // 英語へは日本語を含む文だけ
  }
  function collect() {
    const groups = new Map();
    const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, { acceptNode(n) {
      if (orig.has(n) || skipped.has(n)) return NodeFilter.FILTER_REJECT;
      const p = n.parentElement, s = n.nodeValue.trim();
      if (!p || !s || !wanted(s) || p.closest(SKIP) || !p.getClientRects().length) return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    } });
    for (let n; (n = tw.nextNode());) {
      const s = n.nodeValue.trim();
      if (!groups.has(s)) groups.set(s, []);
      groups.get(s).push(n);
    }
    const H = innerHeight;
    return [...groups].map(([s, ns]) => {
      let d = Infinity;
      for (const n of ns) {
        const r = n.parentElement.getBoundingClientRect();
        d = Math.min(d, r.bottom < 0 ? -r.bottom : r.top > H ? r.top - H : 0);
      }
      return { s, ns, d };
    }).sort((a, b) => a.d - b.d);
  }
  function firstChunk(items) {
    const c = [];
    let len = 0;
    for (const it of items) {
      if (c.length && (c.length >= MAX_ITEMS || len + it.s.length > MAX_CHARS)) break;
      c.push(it); len += it.s.length;
    }
    return c;
  }

  // ---- 翻訳ループ: 1 まとまり訳すごとに集め直す(スクロール・更新で表示中の部分が変わるため) ----
  async function pump() {
    if (busy) { dirty = true; return; }
    busy = true;
    const my = gen;
    try {
      for (;;) {
        dirty = false;
        const items = collect();
        if (!items.length) break;
        const chunk = firstChunk(items);
        msg(`翻訳中(残り ${items.length} 文・${LABEL[target]})`);
        let r;
        try { r = await chrome.runtime.sendMessage({ type: "gemma-batch", texts: chunk.map((i) => i.s), target }); }
        catch (e) { r = { error: /context invalidated/i.test(e.message) ? "拡張が再読み込みされました。ページを再読み込みしてください" : e.message, stop: true }; }
        if (my !== gen) return;
        if (!r?.texts) {
          failed++; lastErr = r?.error ?? "応答がありません";
          chunk.forEach((it) => it.ns.forEach((n) => skipped.add(n)));
          if (r?.stop || failed >= 3) { msg("中止: " + lastErr); return; }
          continue;
        }
        chunk.forEach((it, k) => {
          const t = r.texts[k];
          for (const n of it.ns) {
            if (typeof t !== "string" || !t.trim() || t.trim() === it.s) { skipped.add(n); continue; }
            const o = n.nodeValue, m = o.match(/^(\s*)[\s\S]*?(\s*)$/), nv = m[1] + t.trim() + m[2];
            orig.set(n, [o, nv]); doneCount++;
            if (shown && n.isConnected) n.nodeValue = nv;
          }
        });
        updateSwitch();
      }
      msg(`${doneCount} 件を翻訳${failed ? `(${failed} まとまり失敗: ${lastErr})` : ""}`);
    } finally {
      if (my === gen) { busy = false; if (dirty) schedule(); }
    }
  }
  function schedule() { clearTimeout(timer); timer = setTimeout(pump, 400); }

  // ---- 原文/訳文の切り替え・訳先の変更・終了 ----
  function setShown(v) {
    shown = v;
    for (const [n, [o, t]] of orig) if (n.isConnected) n.nodeValue = shown ? t : o;
    updateSwitch();
  }
  function reset() {
    gen++; busy = false; failed = 0; doneCount = 0;
    for (const [n, [o]] of orig) if (n.isConnected) n.nodeValue = o;
    orig = new Map(); skipped = new WeakSet(); shown = true;
    updateSwitch();
  }
  function stop() {
    reset();
    clearTimeout(timer);
    observer?.disconnect();
    removeEventListener("scroll", onView, true);
    removeEventListener("resize", onView);
    host.remove();
    globalThis.__gemmaPage = null;
  }
  function onView() { if (shown) schedule(); }

  $("sw").addEventListener("click", () => { setShown(!shown); if (shown) schedule(); });
  $("x").addEventListener("click", stop);
  $("tg").addEventListener("change", () => {
    target = $("tg").value;
    chrome.storage.local.set({ [KEY]: target }).catch(() => {});
    reset(); schedule();
  });

  globalThis.__gemmaPage = { stop };
  msg("翻訳サーバーに接続中…");
  updateSwitch();
  chrome.storage.local.get(KEY).catch(() => ({})).then((v) => {
    target = LABEL[v?.[KEY]] ? v[KEY] : "ja";
    $("tg").value = target;
    // ページ側の追加・差し替え(メニューを開いた・続きを読み込んだ等)で現れた部分も訳す。nodeValue の書き換えは childList に掛からない
    observer = new MutationObserver(() => { if (shown) schedule(); });
    observer.observe(document.body, { childList: true, subtree: true });
    addEventListener("scroll", onView, { capture: true, passive: true }); // 内側のスクロール領域も拾う
    addEventListener("resize", onView, { passive: true });
    pump();
  });
})();
