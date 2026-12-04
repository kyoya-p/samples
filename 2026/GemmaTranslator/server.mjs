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

const server = http.createServer((req, res) => {
  if (!isSameOrigin(req)) return json(res, 403, { error: "forbidden" });
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`);
  if (req.method === "GET" && (url.pathname === "/" || url.pathname === "/index.html")) {
    res.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store",
      "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'" });
    return fs.createReadStream(path.join(DIR, "public", "index.html")).pipe(res);
  }
  if (req.method === "GET" && url.pathname === "/app.js") {
    res.writeHead(200, { "Content-Type": "text/javascript; charset=utf-8", "Cache-Control": "no-store" });
    return fs.createReadStream(path.join(DIR, "public", "app.js")).pipe(res);
  }
  if (req.method === "GET" && url.pathname === "/api/status") return handleStatus(res);
  if (req.method === "POST" && url.pathname === "/api/translate") return handleTranslate(req, res);
  json(res, 404, { error: "not found" });
});

server.listen(PORT, "127.0.0.1", () => {
  const url = `http://127.0.0.1:${PORT}/`;
  console.log(`Gemma 翻訳: ${url}  (upstream ${UPSTREAM.origin})`);
  if (process.argv.includes("--open")) {
    const [cmd, args] = process.platform === "win32" ? ["rundll32", ["url.dll,FileProtocolHandler", url]]
      : process.platform === "darwin" ? ["open", [url]] : ["xdg-open", [url]];
    spawn(cmd, args, { detached: true, stdio: "ignore" }).unref();
  }
});
