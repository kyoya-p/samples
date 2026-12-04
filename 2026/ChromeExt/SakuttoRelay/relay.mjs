// 🤖 AI生成: Sakutto(Chrome 拡張)→ 社内 llama.cpp(Gemma 4)の中継。
// llama.cpp は Origin ヘッダー付きの要求を 403(Cross-origin request not allowed (see --cors-origins))で拒否するため、
// 127.0.0.1 で受けて Origin / Referer を外し、上流へそのまま転送する。認証の付与・プロキシ経由はしない。
// 使い方: node relay.mjs [listenPort] [upstream]   既定: 18080, http://b5401004l.win.sharp.co.jp:8080
import http from "node:http";

const PORT = Number(process.argv[2] ?? process.env.RELAY_PORT ?? 18080);
const UPSTREAM = new URL(process.argv[3] ?? process.env.RELAY_UPSTREAM ?? "http://b5401004l.win.sharp.co.jp:8080");
const DROP = new Set(["origin", "referer", "host", "cookie", "connection", "proxy-authorization"]);
const agent = new http.Agent({ keepAlive: true }); // 環境変数のプロキシを使わない直結用

http.createServer((req, res) => {
  if (!req.url.startsWith("/v1/")) { res.writeHead(404); res.end(); return; }
  const headers = Object.fromEntries(Object.entries(req.headers).filter(([k]) => !DROP.has(k.toLowerCase())));
  const up = http.request({
    agent, protocol: UPSTREAM.protocol, hostname: UPSTREAM.hostname, port: UPSTREAM.port,
    method: req.method, path: req.url, headers: { ...headers, host: UPSTREAM.host },
  }, (r) => {
    res.writeHead(r.statusCode ?? 502, r.headers);
    r.pipe(res);
  });
  up.on("error", (e) => {
    if (!res.headersSent) res.writeHead(502, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: { message: `relay: ${e.message}`, code: 502 } }));
  });
  req.on("aborted", () => up.destroy());
  res.on("close", () => { if (!res.writableEnded) up.destroy(); });
  req.pipe(up);
}).listen(PORT, "127.0.0.1", () => console.log(`relay 127.0.0.1:${PORT} -> ${UPSTREAM.origin} (Origin/Referer removed)`));
