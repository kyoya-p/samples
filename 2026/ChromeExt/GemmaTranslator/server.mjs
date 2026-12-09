// 🤖 AI生成: Gemma 翻訳(独立アプリ)のローカルサーバー。依存パッケージなし(Node 組み込みのみ)。
// 画面(public/index.html)を 127.0.0.1 で配信し、翻訳要求はサーバー側から社内 llama.cpp(Gemma 4)へ送る。
// ブラウザから llama.cpp へ直接送らないため、llama.cpp の CORS 制限(--cors-origins)を受けない。
// 使い方: node server.mjs [--open]   環境変数: LT_PORT(既定 18081), LT_UPSTREAM(既定 http://b5401004l.win.sharp.co.jp:8080)
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const DIR = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.LT_PORT ?? 18081);
const UPSTREAM = new URL(process.env.LT_UPSTREAM ?? "http://b5401004l.win.sharp.co.jp:8080");
const MAX_TEXT = 50000; // 1 回の翻訳で受け付ける最大文字数
const agent = new http.Agent({ keepAlive: true }); // 環境変数のプロキシを使わず直結

const LANGS = {
  ja: "Japanese", en: "English", "zh-Hans": "Simplified Chinese", "zh-Hant": "Traditional Chinese",
  ko: "Korean", de: "German", fr: "French", es: "Spanish", vi: "Vietnamese", th: "Thai",
};

// 自動: 日本語(かな)を含む文は英語へ、それ以外は日本語へ
function resolveTarget(target, text) {
  if (target && target !== "auto") return LANGS[target] ? target : "ja";
  return /[぀-ヿ]/u.test(text) ? "en" : "ja";
}

function upstreamRequest(method, p, body, onRes, onErr) {
  const req = http.request({
    agent, hostname: UPSTREAM.hostname, port: UPSTREAM.port || 80, method, path: p,
    headers: body ? { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(body) } : {},
    timeout: 120000,
  }, onRes);
  req.on("timeout", () => req.destroy(new Error("timeout")));
  req.on("error", onErr);
  if (body) req.write(body);
  req.end();
  return req;
}

function json(res, code, obj) {
  res.writeHead(code, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" });
  res.end(JSON.stringify(obj));
}

// 自分自身(127.0.0.1 / localhost)以外のページからの呼び出しを拒否(DNS リバインディング・他サイトからの悪用対策)
function isSameOrigin(req) {
  const host = req.headers.host ?? "";
  if (host !== `127.0.0.1:${PORT}` && host !== `localhost:${PORT}`) return false;
  const origin = req.headers.origin;
  return !origin || origin === `http://${host}`;
}

function handleStatus(res) {
  upstreamRequest("GET", "/v1/models", null, (r) => {
    let s = ""; r.setEncoding("utf8");
    r.on("data", (c) => (s += c));
    r.on("end", () => {
      try {
        const j = JSON.parse(s);
        const id = j.data?.[0]?.id ?? j.models?.[0]?.name ?? "";
        json(res, 200, { ok: r.statusCode === 200, model: id.replace(/^models\//, "").replace(/\.gguf$/, ""), upstream: UPSTREAM.origin });
      } catch { json(res, 200, { ok: false, error: `HTTP ${r.statusCode}`, upstream: UPSTREAM.origin }); }
    });
  }, (e) => json(res, 200, { ok: false, error: e.message, upstream: UPSTREAM.origin }));
}

function handleTranslate(req, res) {
  let raw = "";
  req.setEncoding("utf8");
  req.on("data", (c) => { raw += c; if (raw.length > MAX_TEXT * 4) req.destroy(); });
  req.on("end", () => {
    let input;
    try { input = JSON.parse(raw); } catch { return json(res, 400, { error: "JSON が不正です" }); }
    const text = String(input.text ?? "");
    if (!text.trim()) return json(res, 400, { error: "テキストが空です" });
    if (text.length > MAX_TEXT) return json(res, 400, { error: `${MAX_TEXT} 文字以内にしてください` });
    const target = resolveTarget(input.target, text);
    const body = JSON.stringify({
      messages: [
        { role: "system", content: `You are a professional translator. Translate the user's text into ${LANGS[target]}. Output only the translation without explanations or notes. Keep line breaks, list markers, code, URLs, numbers and proper nouns as they are.` },
        { role: "user", content: text },
      ],
      temperature: 0.2,
      max_tokens: Math.min(16384, Math.max(256, text.length * 4)),
      stream: true,
      chat_template_kwargs: { enable_thinking: false }, // Gemma 4 の思考出力を止める(既定では思考で max_tokens を使い切る)
    });

    res.writeHead(200, { "Content-Type": "application/x-ndjson; charset=utf-8", "Cache-Control": "no-store", "X-Target": target });
    const send = (o) => res.write(JSON.stringify(o) + "\n");
    send({ target });
    let finished = false;
    const up = upstreamRequest("POST", "/v1/chat/completions", body, (r) => {
      if (r.statusCode !== 200) {
        let s = ""; r.setEncoding("utf8");
        r.on("data", (c) => (s += c));
        r.on("end", () => { let m = `HTTP ${r.statusCode}`; try { m = JSON.parse(s).error?.message ?? m; } catch {} send({ error: `翻訳サーバーのエラー: ${m}` }); res.end(); });
        return;
      }
      let buf = ""; r.setEncoding("utf8");
      r.on("data", (c) => {
        buf += c;
        const parts = buf.split(/\r?\n/); buf = parts.pop() ?? "";
        for (const line of parts) {
          const t = line.trim();
          if (!t.startsWith("data:")) continue;
          const p = t.slice(5).trim();
          if (p === "[DONE]") continue;
          try {
            const j = JSON.parse(p); const ch = j.choices?.[0];
            if (ch?.delta?.content) send({ t: ch.delta.content });
            if (ch?.finish_reason) { finished = true; send({ done: true, finish: ch.finish_reason }); }
          } catch {}
        }
      });
      r.on("end", () => { if (!finished) send({ error: "翻訳サーバーの応答が途中で終わりました" }); res.end(); });
    }, (e) => { if (!res.writableEnded) { send({ error: `翻訳サーバーに接続できません: ${e.message}` }); res.end(); } });
    res.on("close", () => { if (!res.writableFinished) up.destroy(); }); // 画面側の停止で上流も止める
  });
}

// 🤖 ページ翻訳(ブックマークレット)用: 文の配列をまとめて翻訳する。JSON スキーマで要素数を固定し、入力と同じ順・同じ数の訳を返させる
const MAX_BATCH_ITEMS = 100, MAX_BATCH_CHARS = 20000;
function handleTranslateBatch(req, res) {
  let raw = "";
  req.setEncoding("utf8");
  req.on("data", (c) => { raw += c; if (raw.length > MAX_BATCH_CHARS * 4) req.destroy(); });
  req.on("end", () => {
    let input;
    try { input = JSON.parse(raw); } catch { return json(res, 400, { error: "JSON が不正です" }); }
    const texts = input.texts;
    if (!Array.isArray(texts) || !texts.length || !texts.every((t) => typeof t === "string")) return json(res, 400, { error: "texts は文字列の配列にしてください" });
    const total = texts.reduce((a, t) => a + t.length, 0);
    if (texts.length > MAX_BATCH_ITEMS || total > MAX_BATCH_CHARS) return json(res, 400, { error: `1 回に ${MAX_BATCH_ITEMS} 件・${MAX_BATCH_CHARS} 文字以内にしてください` });
    const target = resolveTarget(input.target, texts.join("\n"));
    let closed = false, cur = null;
    res.on("close", () => { if (!res.writableFinished) { closed = true; cur?.destroy(); } });
    (async () => {
      const out = await batchCall(texts, target, (r) => (cur = r));
      // 識別子の多いまとまりでは文までそのまま返すことがあるため、訳されずに残った文(2 語以上)だけ再送する
      const untranslated = (s) => (target === "ja" ? /[A-Za-z]{2,}[^\n]*\s[A-Za-z]{2,}/.test(s) && !/[぀-ヿ]/.test(s) : /[぀-ヿ一-鿿]/.test(s));
      const retry = out.map((t, i) => (t === texts[i] && untranslated(t) ? i : -1)).filter((i) => i >= 0);
      if (retry.length && !closed) {
        try { const again = await batchCall(retry.map((i) => texts[i]), target, (r) => (cur = r)); retry.forEach((i, k) => (out[i] = again[k])); } catch {}
      }
      if (!closed) json(res, 200, { target, texts: out, retried: retry.length });
    })().catch((e) => { if (!closed && !res.writableEnded) json(res, 502, { error: e.message }); });
  });
}

function batchCall(texts, target, onReq) {
  const lang = LANGS[target];
  const total = texts.reduce((a, t) => a + t.length, 0);
  return new Promise((resolve, reject) => {
    const body = JSON.stringify({
      messages: [
        { role: "system", content: `You are a professional translator of web pages. Translate each string in the JSON array into ${lang}. Return a JSON array of the same length and order, one translation per input string. Do not merge, split, or drop items. Translate every item that contains natural language, including titles, headings, menu labels, button labels, and status values, even when they contain product names or abbreviations. Keep only people's names, product names, identifiers, numbers, URLs, and code as they are. Return an item unchanged only if it is already in ${lang} or has no natural-language words.` },
        { role: "user", content: JSON.stringify(texts) },
      ],
      temperature: 0.2,
      max_tokens: Math.min(16384, Math.max(256, total * 4 + texts.length * 16)),
      chat_template_kwargs: { enable_thinking: false },
      response_format: { type: "json_schema", json_schema: { name: "translations", schema: { type: "array", items: { type: "string" }, minItems: texts.length, maxItems: texts.length } } },
    });
    onReq(upstreamRequest("POST", "/v1/chat/completions", body, (r) => {
      let s = ""; r.setEncoding("utf8");
      r.on("data", (c) => (s += c));
      r.on("end", () => {
        let j; try { j = JSON.parse(s); } catch { return reject(new Error(`翻訳サーバーの応答が不正です(HTTP ${r.statusCode})`)); }
        if (r.statusCode !== 200) return reject(new Error(`翻訳サーバーのエラー: ${j.error?.message ?? `HTTP ${r.statusCode}`}`));
        const ch = j.choices?.[0];
        let out; try { out = JSON.parse(ch?.message?.content ?? ""); } catch {}
        if (!Array.isArray(out) || out.length !== texts.length) return reject(new Error(`訳の件数が合いません(finish_reason=${ch?.finish_reason})`));
        resolve(out.map((t, i) => (typeof t === "string" ? t : texts[i])));
      });
    }, (e) => reject(new Error(`翻訳サーバーに接続できません: ${e.message}`))));
  });
}

// 🤖 ブックマークレットの導入ページ(public/bookmarklet.js を javascript: URL にしてリンクにする)
function bookmarkletPage() {
  const src = fs.readFileSync(path.join(DIR, "public", "bookmarklet.js"), "utf8")
    .replace(/^\/\*[\s\S]*?\*\/\s*/, "").replace(/__ORIGIN__/g, `http://127.0.0.1:${PORT}`)
    .split(/\r?\n/).map((l) => l.trim()).filter((l) => l && !l.startsWith("//")).join("\n");
  const href = ("javascript:" + encodeURIComponent(src)).replace(/"/g, "&quot;");
  return `<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Gemma ページ翻訳</title>
<style>:root{--bg:#f7f7f8;--fg:#1f2328;--muted:#636c76;--line:#d0d7de;--acc:#0969da}@media (prefers-color-scheme:dark){:root{--bg:#16181c;--fg:#e6edf3;--muted:#9198a1;--line:#30363d;--acc:#4493f8}}
body{margin:0;padding:24px 16px;background:var(--bg);color:var(--fg);font:15px/1.7 system-ui,"Segoe UI","Yu Gothic UI",sans-serif}main{max-width:720px;margin:0 auto}
h1{font-size:20px;margin:0 0 12px}a.bm{display:inline-block;margin:8px 0 16px;padding:8px 16px;border:1px solid var(--acc);border-radius:6px;color:var(--acc);font-weight:600;text-decoration:none;cursor:grab}
ol,ul{padding-left:1.4em}li{margin:4px 0}.muted{color:var(--muted);font-size:13px}code{font-size:13px;padding:1px 4px;border:1px solid var(--line);border-radius:4px}</style></head>
<body><main><h1>Gemma ページ翻訳(ブックマークレット)</h1>
<p>次のボタンをブックマークバーへドラッグして登録します。</p>
<a class="bm" href="${href}" title="ブックマークバーへドラッグ">Gemma ページ翻訳</a>
<ol><li>翻訳サーバーを起動しておく(<code>mise run translator-serve</code>)</li>
<li>翻訳したいページでブックマークをクリック → 小さな中継ウィンドウが開き、ページの文が順に訳文へ置き換わる(画面に見えている部分から)</li>
<li>もう一度クリックすると原文と訳文を切り替える</li></ol>
<ul class="muted"><li>訳先は中継ウィンドウで「日本語へ」「英語へ」から選ぶ(既定は日本語へ。選択は次回も使う)。切り替えるとページを訳し直す</li>
<li>入力欄・コード・<code>translate="no"</code> の部分は訳さない。クリック後に読み込まれた部分は訳さない(もう一度読み込んでからクリック)</li>
<li>このページ上ではクリックしても動かない(ドラッグして登録する)</li></ul>
</main></body></html>`;
}

const STATIC = {
  "/": ["index.html", "text/html"], "/index.html": ["index.html", "text/html"], "/app.js": ["app.js", "text/javascript"],
  "/bridge.html": ["bridge.html", "text/html"], "/bridge.js": ["bridge.js", "text/javascript"],
};
const CSP = "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'";

const server = http.createServer((req, res) => {
  if (!isSameOrigin(req)) return json(res, 403, { error: "forbidden" });
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`);
  const st = req.method === "GET" && STATIC[url.pathname];
  if (st) {
    res.writeHead(200, { "Content-Type": `${st[1]}; charset=utf-8`, "Cache-Control": "no-store", ...(st[1] === "text/html" ? { "Content-Security-Policy": CSP } : {}) });
    return fs.createReadStream(path.join(DIR, "public", st[0])).pipe(res);
  }
  if (req.method === "GET" && url.pathname === "/bookmarklet.html") {
    res.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'" });
    return res.end(bookmarkletPage());
  }
  if (req.method === "GET" && url.pathname === "/api/status") return handleStatus(res);
  if (req.method === "POST" && url.pathname === "/api/translate") return handleTranslate(req, res);
  if (req.method === "POST" && url.pathname === "/api/translate-batch") return handleTranslateBatch(req, res);
  json(res, 404, { error: "not found" });
});

server.listen(PORT, "127.0.0.1", () => {
  const openArg = process.argv.find((a) => a === "--open" || a.startsWith("--open="));
  const url = `http://127.0.0.1:${PORT}${openArg?.startsWith("--open=") ? openArg.slice(7) : "/"}`;
  console.log(`Gemma 翻訳: http://127.0.0.1:${PORT}/  (upstream ${UPSTREAM.origin})`);
  if (openArg) {
    const [cmd, args] = process.platform === "win32" ? ["rundll32", ["url.dll,FileProtocolHandler", url]]
      : process.platform === "darwin" ? ["open", [url]] : ["xdg-open", [url]];
    spawn(cmd, args, { detached: true, stdio: "ignore" }).unref();
  }
});
