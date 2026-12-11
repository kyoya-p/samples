// 🤖 AI生成: Gemma 翻訳(Chrome 拡張)の設定と翻訳キャッシュ。background.js(importScripts)と page.js(executeScript で先に注入)で共有する。
// キャッシュは ChromeExt/NanoTranslator/prompt.js の辞書キャッシュに倣う: chrome.storage.local に 原文 s・訳文 t・訳先 l・最終参照日時 ts を保存し、
// 鍵は cyrb53(53bit)を種違いで 2 回(HTTP ページでも使えるよう crypto.subtle は使わない)。読み出し時に原文一致も確認する。
// 保存上限(cacheMax)を超えたら参照日時の古い順に 8 割まで削除(50 件保存ごとに確認)。cacheMaxLen を超える原文は保存しない。
// プロンプトを変えたら CACHE_PREFIX の版を上げて無効化する。
(() => {
  if (globalThis.GemmaCfg) return;
  const SETTINGS_KEY = "gt.settings";
  // api: 翻訳サーバー(llama.cpp の OpenAI 互換 API)/ model: 要求に載せるモデル名(空ならサーバー既定)/ timeoutSec: 1 回の要求の待ち時間
  // maxItems・maxChars: ページ翻訳で 1 回にまとめて訳す件数・文字数 / cacheMax: キャッシュ保存上限(件)/ cacheMaxLen: 保存する原文の最大文字数
  // jaScale: 訳文の日本語の字の大きさ(%、100 で無調整。和文は同じ文字サイズの英大文字より約 1.1〜1.3 倍高いため縮小も可)/ jaFont: そのときの日本語フォント(既定 Meiryo。空なら 游ゴシック → メイリオ → Noto Sans JP)/ jaLineHeight: 日本語訳の行の高さ(倍率、0 で無調整)
  const DEFAULTS = { api: "http://b5401004l.win.sharp.co.jp:8080", model: "", timeoutSec: 180, maxItems: 20, maxChars: 1000, cacheMax: 60000, cacheMaxLen: 20000, debug: false, cacheOnly: false, jaScale: 100, jaFont: "Meiryo", jaLineHeight: 0 };
  const MINIMUMS = { timeoutSec: 5, maxItems: 1, maxChars: 100, cacheMax: 10, cacheMaxLen: 1, jaScale: 50 };

  function normApi(v) {
    try { const u = new URL(String(v).trim()); return /^https?:$/.test(u.protocol) ? u.origin + u.pathname.replace(/\/+$/, "") : null; } catch { return null; }
  }
  async function get() {
    let o = {};
    try { o = (await chrome.storage.local.get(SETTINGS_KEY))[SETTINGS_KEY] || {}; } catch { /* 既定値 */ }
    const r = { ...DEFAULTS };
    r.api = normApi(o.api) || DEFAULTS.api;
    r.model = typeof o.model === "string" ? o.model.trim() : "";
    r.cacheOnly = o.cacheOnly === true; // キャッシュのみ(翻訳サーバーへ送らない)
    r.debug = o.debug === true; // デバッグ表示(ページ翻訳のバッジに内訳・キャッシュのハイライト)
    for (const k of Object.keys(MINIMUMS)) {
      const v = Math.floor(Number(o[k]));
      if (Number.isFinite(v) && v >= MINIMUMS[k]) r[k] = v;
    }
    r.jaScale = Math.min(100, r.jaScale);
    r.jaFont = typeof o.jaFont === "string" ? o.jaFont.trim() : DEFAULTS.jaFont; // 未設定なら既定(Meiryo)、空文字は自動選択
    const lh = Number(o.jaLineHeight);
    r.jaLineHeight = Number.isFinite(lh) && lh >= 0 ? Math.min(4, Math.round(lh * 100) / 100) : DEFAULTS.jaLineHeight;
    return r;
  }
  async function set(patch) {
    const cur = (await chrome.storage.local.get(SETTINGS_KEY))[SETTINGS_KEY] || {};
    await chrome.storage.local.set({ [SETTINGS_KEY]: { ...cur, ...patch } });
    return get();
  }

  // ---- 翻訳キャッシュ ----
  const CACHE_PREFIX = "gtc1:";
  function cyrb53(str, seed) {
    let h1 = 0xdeadbeef ^ seed, h2 = 0x41c6ce57 ^ seed;
    for (let i = 0; i < str.length; i++) {
      const ch = str.charCodeAt(i);
      h1 = Math.imul(h1 ^ ch, 2654435761);
      h2 = Math.imul(h2 ^ ch, 1597334677);
    }
    h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
    h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
    return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(16).padStart(14, "0");
  }
  const keyOf = (target, text) => { const s = `${target}\n${text}`; return CACHE_PREFIX + cyrb53(s, 1) + cyrb53(s, 2); };
  let writes = 0;
  const cache = {
    keyOf,
    // texts の訳文(無ければ undefined)の配列。当たったものは参照日時を更新(待たない)
    async getMany(target, texts) {
      const keys = texts.map((s) => keyOf(target, s));
      let got = {};
      try { got = await chrome.storage.local.get(keys); } catch { return texts.map(() => undefined); }
      const now = Date.now(), touch = {};
      const out = texts.map((s, i) => {
        const e = got[keys[i]];
        if (!e || e.s !== s || typeof e.t !== "string") return undefined;
        touch[keys[i]] = { ...e, ts: now };
        return e.t;
      });
      if (Object.keys(touch).length) chrome.storage.local.set(touch).catch(() => {});
      return out;
    },
    async setMany(target, pairs) { // pairs: [[原文, 訳文], ...]
      const { cacheMaxLen } = await get(), now = Date.now(), add = {};
      for (const [s, t] of pairs) if (typeof t === "string" && t.trim() && s.length <= cacheMaxLen) add[keyOf(target, s)] = { s, t, l: target, ts: now };
      const n = Object.keys(add).length;
      if (!n) return;
      try {
        await chrome.storage.local.set(add);
        const before = writes; writes += n;
        if (Math.floor(writes / 50) !== Math.floor(before / 50)) await cache.prune();
      } catch { /* 容量超過などは無視 */ }
    },
    async entries() {
      const all = await chrome.storage.local.get(null);
      return Object.entries(all).filter(([k]) => k.startsWith(CACHE_PREFIX));
    },
    async prune() {
      const { cacheMax } = await get();
      const list = await cache.entries();
      if (list.length <= cacheMax) return 0;
      list.sort((a, b) => a[1].ts - b[1].ts);
      const del = list.slice(0, list.length - Math.floor(cacheMax * 0.8)).map(([k]) => k);
      await chrome.storage.local.remove(del);
      return del.length;
    },
    async update(k, t) { const e = (await chrome.storage.local.get(k))[k]; if (e) await chrome.storage.local.set({ [k]: { ...e, t, ts: Date.now() } }); },
    async remove(k) { await chrome.storage.local.remove(k); },
    async clear() { await chrome.storage.local.remove((await cache.entries()).map(([k]) => k)); },
  };

  globalThis.GemmaCfg = { SETTINGS_KEY, DEFAULTS, MINIMUMS, normApi, get, set, cache };
})();
