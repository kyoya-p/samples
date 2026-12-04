// 🤖 AI生成: public/ の画面(index.html, app.js)をプロジェクト直下(拡張のルート)へ複製する(拡張は自ディレクトリ外を参照できないため)
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const html = fs.readFileSync(path.join(root, "public", "index.html"), "utf8")
  .replace("<!-- 🤖 AI生成: Gemma 翻訳(独立アプリ)の画面。server.mjs が 127.0.0.1 で配信する -->",
           "<!-- 🤖 AI生成: public/index.html の複製(tools/sync-extension.mjs が生成。直接編集しない) -->");
fs.writeFileSync(path.join(root, "translate.html"), html);
fs.copyFileSync(path.join(root, "public", "app.js"), path.join(root, "app.js"));
console.log("synced public/{index.html,app.js} -> ./{translate.html,app.js}");
