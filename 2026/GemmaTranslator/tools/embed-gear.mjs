// 🤖 AI生成: icons/gear.png を base64 にして page.js の GEAR_PNG 行へ埋め込む(page.js は拡張の再読み込みなしでも新しくなるため、background に頼らず歯車を描けるようにする)
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const b64 = fs.readFileSync(path.join(root, "icons", "gear.png")).toString("base64");
const file = path.join(root, "page.js");
const src = fs.readFileSync(file, "utf8");
const re = /^(\s*const GEAR_PNG = ")[^"]*(";.*)$/m;
if (!re.test(src)) throw new Error("page.js に GEAR_PNG 行がありません");
fs.writeFileSync(file, src.replace(re, `$1${b64}$2`));
console.log(`embedded icons/gear.png (${b64.length} chars) -> page.js`);
