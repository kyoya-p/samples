// 🤖 AI生成: Gemma 翻訳(Chrome 拡張)のページ翻訳。background.js が開いているタブへ注入する(右クリック「ページを Gemma で翻訳」・Alt+P)。
// ChromeExt/NanoTranslator の content.js を参考にした。ページ内の文(テキストノード)を集め、background.js へ {type:"gemma-batch"} で渡して
// まとめて翻訳し、その場で置き換える。表示中の部分から順に訳し、スクロール・ページの更新で現れた未翻訳の部分も追加で訳す。
// もう一度実行すると原文に戻して終了する。右下のバッジで 原文/訳文 の切り替え・訳先(JA/EN)の変更・⚙ 設定(接続先・翻訳キャッシュ)・終了ができる。
(() => {
  if (globalThis.__gemmaPage) { globalThis.__gemmaPage.stop(); return; }

  const KEY = "gt.page.target";
  const LABEL = { ja: "JA", en: "EN" };
  let MAX_ITEMS = 20, MAX_CHARS = 1000; // 1 回にまとめて訳す件数・文字数(既定 20 文・1000 字。⚙ 設定 maxItems / maxChars)
  const Cfg = globalThis.GemmaCfg; // cache.js(background.js が先に注入)
  const SKIP = "script,style,noscript,textarea,input,select,option,code,pre,kbd,samp,svg,math,template,[contenteditable],[translate=no],.notranslate";

  // このページで結果が決まった原文 -> 訳文(原文のまま返った文は原文、失敗は null)。同じ文言は 2 度とキャッシュ参照・サーバー送信しない
  // (スクロール・ページ更新で同じ文言のノードが後から現れても、ここから当てる)。訳先を変えると捨てる
  let memo = new Map();
  let st = { hit: 0, sent: 0, srv: 0, none: 0, fail: 0, miss: 0 }; // 文単位の内訳: キャッシュで訳した / 翻訳サーバーへ送った / サーバーで訳した / 原文のまま返った / 失敗 / キャッシュに無い(キャッシュのみのとき)
  let CACHE_ONLY = false; // キャッシュのみ(⚙ 設定 cacheOnly): 翻訳サーバーへ送らず、キャッシュにある訳だけを当てる
  let cachedNodes = [], DEBUG = false; // キャッシュで訳したノード / デバッグ表示(⚙ 設定 debug)
  let target = "ja", shown = true, gen = 0, busy = false, dirty = false, failed = 0, doneCount = 0, lastErr = "";
  let orig = new Map(); // テキストノード -> [原文, 訳文]
  let skipped = new WeakSet(); // 訳さなかった(訳が空・訳せなかった)ノード
  let timer = 0, observer = null;

  // ---- バッジ(Shadow DOM でページの CSS から切り離す) ----
  const host = document.createElement("gemma-translate-badge");
  host.style.cssText = "all:initial;position:fixed;z-index:2147483647;right:12px;bottom:12px";
  const root = host.attachShadow({ mode: "closed" });
  root.innerHTML = `<style>
    .b{display:flex;align-items:center;gap:8px;padding:6px 10px;border-radius:8px;background:rgba(0,0,0,.6);color:#f9fafb;font:13px/1.5 system-ui,"Segoe UI","Yu Gothic UI",sans-serif;box-shadow:0 2px 10px rgba(0,0,0,.35)}
    .t{font-weight:600}.m{max-width:260px;color:#d1d5db;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.m.dbg{max-width:520px}
    select,button{font:inherit;color:#f9fafb;background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.25);border-radius:5px;padding:1px 6px;cursor:pointer}
    option{background:#222;color:#f9fafb}
    button:disabled{opacity:.5;cursor:default}button.x{background:none;border:none;font-size:15px;padding:0 2px;color:#9ca3af}button.x:hover{color:#fff}
    .b{cursor:grab;user-select:none;touch-action:none}.b.drag{cursor:grabbing}
    button.g{display:flex;background:none;border:none;padding:2px;border-radius:5px;opacity:.75}button.g:hover{opacity:1;background:rgba(255,255,255,.12)}button.g img{width:16px;height:16px;display:block}
    button.tg{position:relative;width:34px;height:18px;padding:0;border:none;border-radius:9px;background:rgba(255,255,255,.18);transition:background .15s}
    button.tg[aria-checked=true]{background:rgba(255,255,255,.45)}button.tg:disabled{opacity:.45;cursor:default}
    .lo{color:#9ca3af;cursor:pointer;margin-right:-2px}.lo.on{color:#f9fafb;font-weight:600}.lo.off{opacity:.45;cursor:default}
    button.g canvas{width:16px;height:16px;display:block}
    button.tg i{position:absolute;top:2px;left:2px;width:14px;height:14px;border-radius:50%;background:#fff;box-shadow:0 1px 2px rgba(0,0,0,.4);transition:left .15s}
    button.tg[aria-checked=true] i{left:18px}
    .d{position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);width:min(760px,94vw);max-height:86vh;overflow:auto;box-sizing:border-box;padding:12px 16px;border-radius:10px;background:rgba(17,17,17,.94);color:#f3f4f6;font:13px/1.5 system-ui,"Segoe UI","Yu Gothic UI",sans-serif;box-shadow:0 8px 30px rgba(0,0,0,.5)}
    .d[hidden]{display:none}.d h3{margin:0 0 6px;font-size:15px;display:flex;align-items:center}.d h3 span{flex:1}.d h4{margin:12px 0 4px;font-size:13px;color:#93c5fd}
    .d label{display:inline-flex;align-items:center;gap:6px;margin:2px 12px 2px 0}.d input{font:inherit;color:#f9fafb;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.25);border-radius:5px;padding:2px 6px}
    .d input[type=number]{width:7em}.d .w{width:22em}.d .row{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:4px 0}.d .note{color:#9ca3af;font-size:12px}
    .d .ok{color:#86efac}.d .ng{color:#fca5a5}.d .ft{display:flex;gap:8px;justify-content:flex-end;margin-top:12px}.d button.p{background:#2563eb;border-color:#2563eb}
    .d table{width:100%;border-collapse:collapse;margin-top:4px}.d td{border-top:1px solid rgba(255,255,255,.12);padding:3px 4px;vertical-align:top}
    .d td.s{width:40%;word-break:break-word;color:#d1d5db}.d td.l{width:2.5em;color:#9ca3af}.d td.o{width:7.5em;white-space:nowrap}
    .d .tabs{display:flex;gap:2px;border-bottom:1px solid rgba(255,255,255,.2);margin:4px 0 8px}.d [role=tabpanel][hidden]{display:none}
    .d button.tab{background:none;border:none;border-bottom:2px solid transparent;border-radius:0;padding:4px 12px;color:#9ca3af}.d button.tab[aria-selected=true]{color:#f9fafb;border-bottom-color:#93c5fd;font-weight:600}
    .d textarea{width:100%;box-sizing:border-box;min-height:2.2em;font:inherit;color:#f9fafb;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.2);border-radius:5px;resize:vertical}
  </style><div class="b"><span class="t">Gemma</span><span class="m" id="m"></span>
    <span class="lo" id="lo" title="原文を表示">原文</span><button class="tg" id="sw" role="switch" aria-checked="true" aria-label="訳文を表示" title="左: 原文 / 右: 訳文"><i></i></button>
    <select id="tg" title="訳先"><option value="ja">JA</option><option value="en">EN</option></select>
    <button class="g" id="cfg" title="設定(接続先・翻訳キャッシュ)" aria-label="設定"><canvas id="gear" width="32" height="32"></canvas></button><button class="x" id="x" title="原文に戻して終了">✕</button></div>
    <div class="d" id="dlg" hidden role="dialog" aria-label="Gemma 翻訳の設定">
      <h3><span>Gemma 翻訳</span><button class="x" id="dx" title="閉じる">✕</button></h3>
      <div class="tabs" role="tablist"><button class="tab" id="tab-set" role="tab" aria-selected="true">設定</button><button class="tab" id="tab-cache" role="tab" aria-selected="false">翻訳キャッシュ</button></div>
      <div id="pane-set" role="tabpanel">
      <h4>接続</h4>
      <div class="row"><label>翻訳サーバー <input class="w" id="api" placeholder="http://host:8080"></label></div>
      <div class="row"><label>モデル名 <input class="w" id="model" list="models" placeholder="空ならサーバー既定(接続テストで候補を取得)"><datalist id="models"></datalist></label><label>タイムアウト(秒) <input type="number" id="timeoutSec" min="5"></label></div>
      <div class="row"><button id="test">接続テスト</button><button id="perm" hidden>接続を許可…</button><span id="tr"></span></div>
      <div class="note">llama.cpp など OpenAI 互換 API(/v1/chat/completions)。既定以外のサーバーは「接続を許可…」で拡張に権限を与える。</div>
      <h4>ページ翻訳</h4>
      <div class="row"><label>1 回にまとめる件数 <input type="number" id="maxItems" min="1"></label><label>文字数 <input type="number" id="maxChars" min="100"></label></div>
      <div class="row"><label title="日本語へ訳した文の、かな・漢字・全角記号だけを縮めて英字の高さに揃える(英字・数字はページのまま)。100 で無調整">日本語の字の大きさ(%) <input type="number" id="jaScale" min="50" max="100"></label><label title="日本語へ訳した文の行の高さ(倍率、例: 1.6)。0 で無調整(ページのまま)">日本語の改行高さ <input type="number" id="jaLineHeight" min="0" max="4" step="0.1"></label><label title="Windows のフォント名(例: Meiryo、Yu Gothic Medium、BIZ UDPGothic)">日本語フォント <input class="w" id="jaFont" placeholder="空なら 游ゴシック → メイリオ → Noto Sans JP"></label></div>
      <div class="row"><label title="バッジに文単位の内訳(キャッシュ・翻訳・訳なし・失敗・残り)を表示し、キャッシュから訳した文を薄い青でハイライト"><input type="checkbox" id="debug"> デバッグ表示</label><label title="翻訳サーバーへ送らず、キャッシュにある訳だけを当てる(キャッシュに無い文は原文のまま)"><input type="checkbox" id="cacheOnly"> キャッシュのみ</label></div>
      <h4>翻訳キャッシュ</h4>
      <div class="row"><label>保存上限(件) <input type="number" id="cacheMax" min="10" step="100"></label><label>保存する原文の最大文字数 <input type="number" id="cacheMaxLen" min="1" step="100"></label></div>
      <div class="note">上限を超えると参照日時の古い順に削除。</div>
      <div class="ft"><button id="def">既定値に戻す</button><button class="p" id="save">保存</button></div>
      </div>
      <div id="pane-cache" role="tabpanel" hidden>
      <div class="row"><input id="cq" placeholder="原文・訳文で絞り込み"><select id="cl"><option value="">全言語</option><option value="ja">JA</option><option value="en">EN</option></select><span id="cc"></span>
        <button id="cre" title="キャッシュの変更をこのページに反映">このページを訳し直す</button><button id="cclr">全件クリア</button></div>
      <table><tbody id="crows"></tbody></table><div class="note" id="cmore"></div>
      </div>
    </div>`;
  const $ = (id) => root.getElementById(id);
  document.documentElement.appendChild(host);
  const msg = (s) => { $("m").textContent = s; $("m").title = s; };
  // 歯車(ラスタ画像 icons/gear.png を base64 で埋め込み。mise run gear-embed で更新)。
  // <img src=chrome-extension://…> はページの CSP(img-src)で壊れ、background 経由は拡張を再読み込みするまで古い background だと届かないため、
  // ここで Blob → createImageBitmap → canvas に描く(どちらも CSP の対象外)
  const GEAR_PNG = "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"; // tools/embed-gear.mjs が埋め込む
  createImageBitmap(new Blob([Uint8Array.from(atob(GEAR_PNG), (c) => c.charCodeAt(0))], { type: "image/png" }))
    .then((bmp) => { const c = $("gear"); c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height); })
    .catch((e) => console.warn("Gemma 翻訳: 歯車アイコンを描けません", e));
  // 原文/訳文のスイッチ(右=訳文を表示)。翻訳中・訳文が無い間もいつでも原文へ切り替えられる
  const updateSwitch = () => {
    $("sw").setAttribute("aria-checked", String(shown));
    $("sw").setAttribute("aria-label", shown ? "訳文を表示中(押すと原文)" : "原文を表示中(押すと訳文)");
    $("lo").classList.toggle("on", !shown); // 原文表示中は「原文」を強調
  };

  // ---- ドラッグで移動(右下を基準に配置。位置は chrome.storage.local の gt.page.pos に保存し次回も使う) ----
  const POS_KEY = "gt.page.pos";
  const place = (r, b) => {
    const w = host.offsetWidth, h = host.offsetHeight;
    r = Math.max(0, Math.min(r, innerWidth - w)); b = Math.max(0, Math.min(b, innerHeight - h));
    host.style.right = r + "px"; host.style.bottom = b + "px";
    return { r, b };
  };
  chrome.storage.local.get(POS_KEY).then((v) => { const p = v?.[POS_KEY]; if (p) place(p.r, p.b); }).catch(() => {});
  $("m").parentElement.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || e.target.closest("button,select,input,.lo")) return;
    const bar = e.currentTarget, x0 = e.clientX, y0 = e.clientY;
    const r0 = parseFloat(host.style.right), b0 = parseFloat(host.style.bottom);
    let pos = { r: r0, b: b0 };
    bar.setPointerCapture(e.pointerId); bar.classList.add("drag");
    const move = (ev) => { pos = place(r0 - (ev.clientX - x0), b0 - (ev.clientY - y0)); };
    const up = () => {
      bar.removeEventListener("pointermove", move); bar.removeEventListener("pointerup", up); bar.removeEventListener("pointercancel", up);
      bar.classList.remove("drag");
      if (pos.r !== r0 || pos.b !== b0) chrome.storage.local.set({ [POS_KEY]: pos }).catch(() => {});
    };
    bar.addEventListener("pointermove", move); bar.addEventListener("pointerup", up); bar.addEventListener("pointercancel", up);
  });
  const keepIn = () => place(parseFloat(host.style.right), parseFloat(host.style.bottom)); // 画面外に出ないよう戻す
  addEventListener("resize", keepIn, { passive: true });

  // ---- 収集: 未翻訳のテキストノードを同じ文ごとにまとめ、表示中→近い順に並べる ----
  function wanted(s) {
    if (!/\p{L}/u.test(s)) return false;
    if (!/\s/.test(s) && /[\d_]/.test(s) && !/[぀-ヿ一-鿿]/.test(s)) return false; // 識別子(RMM1.10, SSDI_RMM_All など)。和文は空白が無いので除く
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
  // 翻訳中の文を薄いオレンジでハイライト。CSS Custom Highlight API で描くので DOM を変えない(MutationObserver に掛からない。NanoTranslator と同じ方式)
  // デバッグ表示(⚙ 設定 debug)では、キャッシュから訳した文を薄い青でハイライト
  const HL_BUSY = "gemma-translating", HL_CACHED = "gemma-cached";
  function paint(name, nodes) {
    if (!globalThis.Highlight || !CSS.highlights) return;
    if (!nodes.length) { CSS.highlights.delete(name); return; }
    if (!document.getElementById("gemma-highlight-style")) {
      const st = document.createElement("style");
      st.id = "gemma-highlight-style";
      st.textContent = `::highlight(${HL_BUSY}){background-color:rgba(255,152,0,.22)}::highlight(${HL_CACHED}){background-color:rgba(59,130,246,.16)}`;
      (document.head ?? document.documentElement).append(st);
    }
    const h = new Highlight();
    for (const n of nodes) { if (!n.isConnected) continue; const r = new Range(); r.selectNodeContents(n); h.add(r); }
    CSS.highlights.set(name, h);
  }
  const paintBusy = (nodes) => paint(HL_BUSY, nodes);
  function setDebug(v) {
    if (DEBUG === v) return;
    DEBUG = v; $("m").classList.toggle("dbg", v); paintCached();
    if (!busy && memo.size) status("完了"); // 翻訳済みなら文言を切り替える(開始前は何もしない)
  }
  // nodeValue を書き換えると Range が潰れるため、表示の切り替え・訳文の適用のたびに描き直す
  const paintCached = () => paint(HL_CACHED, DEBUG && shown ? cachedNodes : []);

  // バッジの文言。通常は状態だけ、デバッグ表示(⚙ 設定 debug)では文(重複をまとめた原文)単位の件数
  // (キャッシュ命中・翻訳に送信とその内訳・残り)も出す。バッジは Shadow DOM 内なので翻訳対象にならない
  function status(phase, rem = 0) {
    const L = LABEL[target];
    if (phase === "完了" && !st.hit && !st.sent && !st.miss) return msg(`翻訳する文がありません(${L})`);
    const err = lastErr && st.fail ? `(${lastErr})` : "";
    if (!DEBUG) return msg(`${phase}${CACHE_ONLY ? "(キャッシュのみ)" : ""}${phase === "翻訳中" ? "…" : ""}${err}`);
    const counts = `キャッシュ ${st.hit} 文・${CACHE_ONLY ? `キャッシュなし ${st.miss} 文` : `翻訳に送信 ${st.sent} 文(翻訳 ${st.srv}・訳なし ${st.none}・失敗 ${st.fail})`}`;
    msg(`${phase}${CACHE_ONLY ? "(キャッシュのみ)" : ""} ${L}: ${counts}${rem ? `・残り ${rem} 文` : ""}${err}`);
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

  // 訳文をその文のノードすべてに当てる(前後の空白は原文のまま)
  // ---- 日本語の字の大きさ・改行高さ(⚙ 設定 jaScale / jaLineHeight / jaFont) ----
  // 和文は同じ文字サイズの英大文字より約 1.1〜1.3 倍高い(実測)。かな・漢字・全角記号だけに効く FontFace(unicode-range・size-adjust)を
  // 登録し、訳文の親要素の font-family の先頭に足す。範囲外の英字・数字は元の font-family のまま。
  // FontFace API と el.style(CSSOM)を使うので <style> の追加は不要(ページの CSP の style-src を受けない)
  const JA_FAMILY = "GemmaTranslateJA";
  const JA_RANGE = "U+3000-30FF, U+31F0-31FF, U+3400-4DBF, U+4E00-9FFF, U+F900-FAFF, U+FF00-FFEF";
  let jaScale = 100, jaLineHeight = 0, jaFaces = [];
  const fontEls = new Map(); // 要素 -> { ff?: [元のインライン font-family, 優先度], lh?: [元のインライン line-height, 優先度] }
  function setJaFont(S) {
    for (const f of jaFaces) document.fonts.delete(f);
    jaFaces = [];
    jaScale = S.jaScale;
    jaLineHeight = S.jaLineHeight;
    if (jaScale < 100) {
      const q = (n) => `local("${n.replace(/"/g, "")}")`;
      const f = S.jaFont; // 指定フォントの太字は「<名前> Bold」「<名前>-Bold」(例: Meiryo Bold)、無ければ通常の字形
      const faces = [
        ["100 500", (f ? [f] : ["Yu Gothic Medium", "YuGothic-Medium", "Meiryo", "Noto Sans JP", "Noto Sans JP Regular"]).map(q)],
        ["600 900", (f ? [`${f} Bold`, `${f}-Bold`, f] : ["Yu Gothic Bold", "YuGothic-Bold", "Meiryo Bold", "Meiryo-Bold", "Noto Sans JP Bold"]).map(q)],
      ];
      for (const [weight, src] of faces) {
        try {
          const f = new FontFace(JA_FAMILY, src.join(", "), { weight, unicodeRange: JA_RANGE, sizeAdjust: `${jaScale}%` });
          document.fonts.add(f); f.load().catch(() => {}); jaFaces.push(f);
        } catch (e) { console.warn("Gemma 翻訳: 日本語フォントを登録できません", e); }
      }
    }
    restoreFonts();
    if (shown) for (const n of orig.keys()) fontFor(n);
  }
  function fontFor(n) {
    const el = n.parentElement;
    if (!el || target !== "ja" || (!jaFaces.length && !jaLineHeight) || fontEls.has(el)) return;
    const saved = {};
    if (jaFaces.length) {
      const cur = getComputedStyle(el).fontFamily;
      saved.ff = [el.style.getPropertyValue("font-family"), el.style.getPropertyPriority("font-family")];
      el.style.setProperty("font-family", `"${JA_FAMILY}", ${cur}`, "important");
    }
    if (jaLineHeight > 0) {
      saved.lh = [el.style.getPropertyValue("line-height"), el.style.getPropertyPriority("line-height")];
      el.style.setProperty("line-height", String(jaLineHeight), "important");
    }
    fontEls.set(el, saved);
  }
  function restoreFonts() {
    for (const [el, saved] of fontEls) {
      if (saved.ff) { const [v, p] = saved.ff; if (v) el.style.setProperty("font-family", v, p); else el.style.removeProperty("font-family"); }
      if (saved.lh) { const [v, p] = saved.lh; if (v) el.style.setProperty("line-height", v, p); else el.style.removeProperty("line-height"); }
    }
    fontEls.clear();
  }

  // 訳文を当てたら true(訳が空・原文のままなら false)
  function apply(it, t) {
    const ok = typeof t === "string" && !!t.trim() && t.trim() !== it.s;
    for (const n of it.ns) {
      if (!ok) { skipped.add(n); continue; }
      const o = n.nodeValue, m = o.match(/^(\s*)[\s\S]*?(\s*)$/), nv = m[1] + t.trim() + m[2];
      orig.set(n, [o, nv]); doneCount++;
      if (shown && n.isConnected) { n.nodeValue = nv; fontFor(n); }
    }
    return ok;
  }

  // ---- 翻訳ループ: 1 まとまり訳すごとに集め直す(スクロール・更新で表示中の部分が変わるため) ----
  async function pump() {
    if (busy) { dirty = true; return; }
    busy = true;
    const my = gen;
    try {
      for (;;) {
        dirty = false;
        let items = collect();
        if (!items.length) break;
        // 1) このページで結果が決まっている文言は、その結果を当てる(キャッシュも引かず、サーバーへも送らない)
        let known = 0;
        for (const it of items) if (memo.has(it.s)) { known++; const t = memo.get(it.s); if (t == null) it.ns.forEach((n) => skipped.add(n)); else apply(it, t); }
        // 2) 初めての文言は翻訳キャッシュを一括で引き、当たった文はサーバーへ送らずすぐ表示する(ページ全体の分を 1 回の storage 読み出しで)
        const fresh = items.filter((it) => !memo.has(it.s));
        if (fresh.length) {
          const hits = await Cfg.cache.getMany(target, fresh.map((it) => it.s));
          if (my !== gen) return;
          fresh.forEach((it, k) => {
            if (hits[k] === undefined) return;
            memo.set(it.s, hits[k]); st.hit++;
            if (apply(it, hits[k])) cachedNodes.push(...it.ns);
          });
        }
        if (known || fresh.length) {
          updateSwitch(); paintCached();
          items = items.filter((it) => !memo.has(it.s));
          if (!items.length) continue;
        }
        if (CACHE_ONLY) { st.miss = items.length; break; } // 残り(キャッシュに無い文)はサーバーへ送らない
        const chunk = firstChunk(items);
        if (shown) paintBusy(chunk.flatMap((it) => it.ns)); // 原文表示中はハイライトしない(訳は裏で続け、訳文に戻すと表示)
        let r;
        st.sent += chunk.length;
        status("翻訳中", items.length - chunk.length);
        try { r = await chrome.runtime.sendMessage({ type: "gemma-batch", texts: chunk.map((i) => i.s), target }); }
        catch (e) { r = { error: /context invalidated/i.test(e.message) ? "拡張が再読み込みされました。ページを再読み込みしてください" : e.message, stop: true }; }
        if (my !== gen) return;
        paintBusy([]);
        if (!r?.texts) {
          failed++; lastErr = r?.error ?? "応答がありません";
          chunk.forEach((it) => { memo.set(it.s, null); it.ns.forEach((n) => skipped.add(n)); });
          st.fail += chunk.length;
          if (r?.stop || failed >= 3) { status("中止", Math.max(0, items.length - chunk.length)); return; }
          continue;
        }
        chunk.forEach((it, k) => {
          const t = r.texts[k];
          memo.set(it.s, typeof t === "string" && t.trim() ? t : it.s); // 訳が空なら原文のまま扱い
          if (apply(it, t)) st.srv++; else st.none++;
        });
        updateSwitch(); paintCached();
      }
      status("完了");
    } finally {
      if (my === gen) { busy = false; if (dirty) schedule(); }
    }
  }
  function schedule() { clearTimeout(timer); timer = setTimeout(pump, 400); }

  // ---- 原文/訳文の切り替え・訳先の変更・終了 ----
  function setShown(v) {
    shown = v;
    if (!shown) paintBusy([]);
    for (const [n, [o, t]] of orig) if (n.isConnected) n.nodeValue = shown ? t : o;
    if (shown) for (const n of orig.keys()) fontFor(n); else restoreFonts(); // 原文表示中は元のフォントに戻す
    updateSwitch(); paintCached();
  }
  function reset() {
    gen++; busy = false; failed = 0; doneCount = 0; memo = new Map(); lastErr = "";
    st = { hit: 0, sent: 0, srv: 0, none: 0, fail: 0, miss: 0 }; cachedNodes = [];
    paintBusy([]); paintCached();
    for (const [n, [o]] of orig) if (n.isConnected) n.nodeValue = o;
    restoreFonts();
    orig = new Map(); skipped = new WeakSet(); shown = true;
    updateSwitch();
  }
  function stop() {
    reset();
    for (const f of jaFaces) document.fonts.delete(f);
    jaFaces = [];
    clearTimeout(timer);
    observer?.disconnect();
    removeEventListener("scroll", onView, true);
    removeEventListener("resize", onView);
    removeEventListener("resize", keepIn);
    host.remove();
    document.getElementById("gemma-highlight-style")?.remove();
    globalThis.__gemmaPage = null;
  }
  function onView() { if (shown) schedule(); }

  $("sw").addEventListener("click", () => { setShown(!shown); if (shown) schedule(); });
  $("lo").addEventListener("click", () => { if (shown) setShown(false); }); // 「原文」を押すと原文表示
  $("x").addEventListener("click", stop);
  $("tg").addEventListener("change", () => {
    target = $("tg").value;
    chrome.storage.local.set({ [KEY]: target }).catch(() => {});
    reset(); schedule();
  });

  // ---- ⚙ 設定ダイアログ(接続先・まとめ件数・翻訳キャッシュ) ----
  const dlg = $("dlg"), FIELDS = ["api", "model", "timeoutSec", "maxItems", "maxChars", "jaScale", "jaLineHeight", "cacheMax", "cacheMaxLen"];
  const CACHE_ROWS = 100;
  let centries = [];
  for (const ev of ["keydown", "keyup", "keypress"]) dlg.addEventListener(ev, (e) => { e.stopPropagation(); if (e.type === "keydown" && e.key === "Escape") closeDlg(); }); // ページのショートカットに渡さない
  const setTr = (t, ok) => { $("tr").textContent = t; $("tr").className = ok == null ? "" : ok ? "ok" : "ng"; };
  async function openDlg() {
    const S = await Cfg.get();
    for (const k of FIELDS) $(k).value = S[k];
    $("jaFont").value = S.jaFont;
    $("debug").checked = S.debug; $("cacheOnly").checked = S.cacheOnly;
    setTr(""); $("perm").hidden = true;
    dlg.hidden = false;
    showTab(curTab);
    testConn(); // 開いたときにモデルの候補を取得
  }
  // 設定 / 翻訳キャッシュ のタブ(キャッシュはタブを開いたときに読み込む)
  let curTab = "set";
  function showTab(t) {
    curTab = t;
    for (const k of ["set", "cache"]) { $("tab-" + k).setAttribute("aria-selected", String(k === t)); $("pane-" + k).hidden = k !== t; }
    if (t === "cache") loadCache();
  }
  $("tab-set").addEventListener("click", () => showTab("set"));
  $("tab-cache").addEventListener("click", () => showTab("cache"));
  function closeDlg() { dlg.hidden = true; }
  async function testConn() {
    setTr("接続中…");
    const r = await chrome.runtime.sendMessage({ type: "gemma-test", api: $("api").value }).catch((e) => ({ ok: false, error: e.message }));
    $("perm").hidden = !r?.needPermission;
    // 使用可能なモデル(/v1/models)をモデル名の候補に入れる
    const models = r?.ok ? r.models ?? [] : [];
    $("models").replaceChildren(...models.map((id) => Object.assign(document.createElement("option"), { value: id })));
    setTr(r?.ok ? `接続できました。使用可能なモデル ${models.length} 件${models.length ? ": " + models.join(", ") : ""}` : r?.error ?? "応答がありません", !!r?.ok);
  }
  async function saveDlg() {
    const api = Cfg.normApi($("api").value);
    if (!api) { setTr("翻訳サーバーの URL が不正です", false); return; }
    const patch = { api, model: $("model").value.trim() };
    for (const k of FIELDS.slice(2)) patch[k] = Number($(k).value);
    patch.debug = $("debug").checked; patch.cacheOnly = $("cacheOnly").checked; patch.jaFont = $("jaFont").value.trim();
    const S = await Cfg.set(patch);
    for (const k of FIELDS) $(k).value = S[k];
    $("jaFont").value = S.jaFont;
    MAX_ITEMS = S.maxItems; MAX_CHARS = S.maxChars;
    setDebug(S.debug); setJaFont(S);
    if (CACHE_ONLY !== S.cacheOnly) { CACHE_ONLY = S.cacheOnly; reset(); schedule(); } // 切り替えたら訳し直す
    const n = await Cfg.cache.prune();
    if (n) loadCache();
    await testConn();
    if ($("tr").className === "ok") setTr("保存しました。" + $("tr").textContent + (n ? `(キャッシュ ${n} 件を整理)` : ""), true);
  }
  async function loadCache() {
    centries = (await Cfg.cache.entries()).map(([k, e]) => ({ k, ...e })).sort((a, b) => b.ts - a.ts);
    renderCache();
  }
  function renderCache() {
    const q = $("cq").value.trim().toLowerCase(), l = $("cl").value;
    const hit = centries.filter((e) => (!l || e.l === l) && (!q || e.s.toLowerCase().includes(q) || e.t.toLowerCase().includes(q)));
    $("cc").textContent = `${hit.length} / ${centries.length} 件`;
    $("cclr").disabled = !centries.length;
    $("cmore").textContent = hit.length > CACHE_ROWS ? `新しい順に ${CACHE_ROWS} 件のみ表示。絞り込みで残りを表示` : "";
    $("crows").replaceChildren(...hit.slice(0, CACHE_ROWS).map((e) => {
      const tr = document.createElement("tr"), td = (c) => { const d = document.createElement("td"); if (c) d.className = c; tr.append(d); return d; };
      td("l").textContent = LABEL[e.l] ?? e.l;
      td("s").textContent = e.s;
      const ta = document.createElement("textarea"); ta.value = e.t; td().append(ta);
      const ops = td("o"), sv = document.createElement("button"), del = document.createElement("button");
      sv.textContent = "保存"; sv.disabled = true; del.textContent = "削除"; ops.append(sv, " ", del);
      ta.addEventListener("input", () => { sv.disabled = !ta.value.trim() || ta.value === e.t; fitTa(ta); });
      sv.addEventListener("click", async () => { e.t = ta.value.trim(); e.ts = Date.now(); await Cfg.cache.update(e.k, e.t); sv.disabled = true; });
      del.addEventListener("click", async () => { await Cfg.cache.remove(e.k); centries = centries.filter((x) => x !== e); renderCache(); });
      return tr;
    }));
    for (const ta of $("crows").querySelectorAll("textarea")) fitTa(ta); // 訳文の全体が見える高さに
  }
  // textarea の高さを中身に合わせる(表示中のときだけ測れる)
  const fitTa = (ta) => { ta.style.height = "auto"; if (ta.scrollHeight) ta.style.height = ta.scrollHeight + 2 + "px"; };
  $("cfg").addEventListener("click", () => (dlg.hidden ? openDlg() : closeDlg()));
  $("dx").addEventListener("click", closeDlg);
  $("test").addEventListener("click", testConn);
  $("perm").addEventListener("click", () => chrome.runtime.sendMessage({ type: "gemma-perm", api: $("api").value }).catch(() => {}));
  $("save").addEventListener("click", saveDlg);
  $("def").addEventListener("click", () => { for (const k of FIELDS) $(k).value = Cfg.DEFAULTS[k]; $("debug").checked = Cfg.DEFAULTS.debug; $("cacheOnly").checked = Cfg.DEFAULTS.cacheOnly; $("jaFont").value = Cfg.DEFAULTS.jaFont; setTr("既定値を入れました(保存で反映)"); });
  $("cq").addEventListener("input", renderCache);
  $("cl").addEventListener("change", renderCache);
  $("cre").addEventListener("click", () => { reset(); schedule(); });
  $("cclr").addEventListener("click", async () => {
    if (!confirm(`翻訳キャッシュ ${centries.length} 件をすべて削除します。よろしいですか?`)) return;
    await Cfg.cache.clear(); centries = []; renderCache();
  });

  globalThis.__gemmaPage = { stop };
  msg("翻訳サーバーに接続中…");
  updateSwitch();
  Promise.all([chrome.storage.local.get(KEY).catch(() => ({})), Cfg.get()]).then(([v, S]) => {
    target = LABEL[v?.[KEY]] ? v[KEY] : "ja";
    MAX_ITEMS = S.maxItems; MAX_CHARS = S.maxChars;
    setDebug(S.debug); CACHE_ONLY = S.cacheOnly; setJaFont(S);
    $("tg").value = target;
    // ページ側の追加・差し替え(メニューを開いた・続きを読み込んだ等)で現れた部分も訳す。nodeValue の書き換えは childList に掛からない
    observer = new MutationObserver(() => { if (shown) schedule(); });
    observer.observe(document.body, { childList: true, subtree: true });
    addEventListener("scroll", onView, { capture: true, passive: true }); // 内側のスクロール領域も拾う
    addEventListener("resize", onView, { passive: true });
    pump();
  });
})();
