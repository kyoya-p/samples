/* 🤖 AI生成: Gemma ページ翻訳ブックマークレットの本体。server.mjs が __ORIGIN__ を置換して javascript: URL にする(/bookmarklet.html)。
   開いているページの文字(テキストノード)を集め、http://127.0.0.1:18081/bridge.html(中継ウィンドウ)へ postMessage で渡して翻訳し、その場で置き換える。
   https のページから http の翻訳サーバーへは直接送れない(Mixed Content)ため、中継ウィンドウを使う。
   訳先(日本語へ/英語へ、既定は日本語へ)は中継ウィンドウで選び、切り替えるとページを訳し直す。もう一度クリックすると原文/訳文を切り替える。 */
(() => {
  const B = "__ORIGIN__", W = window, D = document;
  const old = W.__gemmaBM;
  if (old) {
    if (old.busy) { old.badge("翻訳中です"); return; }
    old.shown = !old.shown;
    for (const [n, o, t] of old.done) if (n.isConnected) n.nodeValue = old.shown ? t : o;
    old.badge(old.shown ? "訳文を表示中(クリックで原文)" : "原文を表示中(クリックで訳文)", 2500);
    return;
  }
  const el = D.createElement("div");
  el.style.cssText = "all:initial;position:fixed;z-index:2147483647;right:12px;bottom:12px;max-width:360px;padding:6px 10px;border-radius:6px;background:#1f2937;color:#fff;font:13px/1.5 system-ui,sans-serif;box-shadow:0 2px 8px rgba(0,0,0,.35);pointer-events:none";
  let hideT;
  const badge = (m, ms) => { el.textContent = "Gemma 翻訳: " + m; if (!el.isConnected) D.documentElement.appendChild(el); clearTimeout(hideT); if (ms) hideT = setTimeout(() => el.remove(), ms); };
  const S = W.__gemmaBM = { busy: true, shown: true, done: [], badge, gen: 0 };
  const LABEL = { ja: "日本語へ", en: "英語へ" };

  const collect = (target) => {
    const groups = new Map();
    const tw = D.createTreeWalker(D.body, NodeFilter.SHOW_TEXT, { acceptNode(n) {
      const p = n.parentElement, s = n.nodeValue.trim();
      if (!p || !/\p{L}/u.test(s) || p.closest("script,style,noscript,textarea,code,pre,kbd,samp,svg,math,template,[contenteditable],[translate=no],.notranslate") || !p.getClientRects().length) return 2;
      if (target === "ja" && (/[぀-ヿ]/.test(s) || !/[^\p{Script=Han}\P{L}]/u.test(s))) return 2;
      if (!/\s/.test(s) && /[\d_]/.test(s)) return 2;
      return 1;
    } });
    for (let n; (n = tw.nextNode());) {
      const s = n.nodeValue.trim();
      if (!groups.has(s)) groups.set(s, []);
      groups.get(s).push(n);
    }
    const H = innerHeight;
    const items = [...groups].map(([s, ns]) => {
      const r = ns[0].parentElement.getBoundingClientRect();
      return { s, ns, v: r.bottom > 0 && r.top < H ? 0 : 1 };
    }).sort((a, b) => a.v - b.v);
    const chunks = [];
    let cur = [], len = 0;
    for (const it of items) {
      if (cur.length && (cur.length >= 40 || len + it.s.length > 2500)) { chunks.push(cur); cur = []; len = 0; }
      cur.push(it); len += it.s.length;
    }
    if (cur.length) chunks.push(cur);
    return chunks;
  };

  const w = W.open(B + "/bridge.html", "gemma_bridge", "popup,width=420,height=260");
  if (!w) { W.__gemmaBM = null; badge("ポップアップがブロックされました。このサイトのポップアップを許可してください", 8000); return; }
  let ready = false, pend = null, id = 0;
  const send = (texts, target, index, total) => new Promise((resolve) => {
    const my = ++id;
    pend = { id: my, resolve };
    w.postMessage({ gemmaBridge: "translate", id: my, texts, target, page: location.origin, index, total }, B);
    const t0 = Date.now();
    const iv = setInterval(() => {
      if (!pend || pend.id !== my) return clearInterval(iv);
      if (w.closed) { clearInterval(iv); pend = null; resolve({ error: "翻訳ウィンドウが閉じられました", stop: true }); }
      else if (Date.now() - t0 > 180000) { clearInterval(iv); pend = null; resolve({ error: "応答がありません(タイムアウト)" }); }
    }, 500);
  });

  async function run(target) {
    const gen = ++S.gen;
    S.busy = true;
    for (const [n, o] of S.done) if (n.isConnected) n.nodeValue = o;
    S.done = []; S.shown = true;
    const chunks = collect(target);
    if (!chunks.length) {
      S.busy = false;
      const m = "翻訳する文がありません(" + LABEL[target] + ")";
      try { w.postMessage({ gemmaBridge: "info", text: m }, B); } catch (_) {}
      return badge(m, 4000);
    }
    let failed = 0;
    for (let ci = 0; ci < chunks.length; ci++) {
      badge("翻訳中 " + (ci + 1) + "/" + chunks.length + "(" + LABEL[target] + ")");
      const c = chunks[ci];
      const r = await send(c.map((i) => i.s), target, ci + 1, chunks.length);
      if (gen !== S.gen) return;
      if (r.error) { failed++; if (r.stop || failed >= 3) { S.busy = false; return badge("中止: " + r.error, 8000); } continue; }
      c.forEach((it, k) => {
        const t = r.texts && r.texts[k];
        if (typeof t !== "string" || !t.trim()) return;
        for (const n of it.ns) {
          if (!n.isConnected) continue;
          const o = n.nodeValue, m = o.match(/^(\s*)[\s\S]*?(\s*)$/), nv = m[1] + t.trim() + m[2];
          n.nodeValue = nv; S.done.push([n, o, nv]);
        }
      });
    }
    S.busy = false;
    badge((failed ? "完了(" + failed + " まとまり失敗)" : "完了") + "。もう一度クリックで原文表示", 8000);
  }

  addEventListener("message", (e) => {
    const d = e.data;
    if (e.source !== w || e.origin !== B || !d || !d.gemmaBridge) return;
    if (d.gemmaBridge === "ready") { if (!ready) { ready = true; clearInterval(ping); run(LABEL[d.target] ? d.target : "ja"); } return; }
    if (d.gemmaBridge === "retarget" && ready && LABEL[d.target]) { run(d.target); return; }
    if (d.gemmaBridge === "result" && pend && d.id === pend.id) { const p = pend; pend = null; p.resolve(d); }
  });
  badge("翻訳サーバーに接続中…");
  const ping = setInterval(() => { try { w.postMessage({ gemmaBridge: "ping" }, B); } catch (_) {} }, 300);
  setTimeout(() => {
    if (ready) return;
    clearInterval(ping); W.__gemmaBM = null;
    badge("中継ウィンドウと通信できません。翻訳サーバー未起動(mise run translator-serve)か、このサイトが別ウィンドウとの通信を禁止(COOP)しています", 10000);
  }, 10000);
})();
