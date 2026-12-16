// 🤖 AI 生成 (2026-12-17): 案 b「1 ファイル統合」の mdedit_b.html を生成する。
// mdedit_a.html (インライン埋め込み) に seqedit/seqedit.html・table/table.html の全文を <script type="text/html" id="ed-…"> として取り込み、
// 実行時は srcdoc の iframe で開く (mdedit_a.html の edDoc / embReload)。エディタ側を直したら再実行する。
// 使い方: node build-b.mjs   (mdedit/ で実行。出力 mdedit_b.html は直接編集しない)
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const read = p => readFileSync(join(here, p), 'utf8');
const SENT = '';   // スクリプト要素を閉じる並び (</script, <!--) を崩す目印。実行時に取り除く
const editors = [['ed-seq', 'seqedit/seqedit.html'], ['ed-table', 'table/table.html']];

let page = read('mdedit_a.html');
const head = page.match(/^<!--[^\n]*?-->\r?\n/);
if (!head || !head[0].includes('案 a')) throw new Error('mdedit_a.html の先頭コメントが見つからない');
const nl = page.includes('\r\n') ? '\r\n' : '\n';
page = page.replace(head[0], '<!-- 生成物: build-b.mjs が mdedit_a.html + seqedit/seqedit.html + table/table.html から生成した案 b「1 ファイル統合」。直接編集しない (元ファイルを直して node build-b.mjs) -->' + nl);

const blocks = editors.map(([id, path]) => {
  const src = read(path);
  if (src.includes(SENT)) throw new Error(path + ' に目印文字 U+E0FF が含まれている');
  return `<script type="text/html" id="${id}" data-from="${path}">` + src.replace(/<(\/script|!--)/gi, '<' + SENT + '$1') + '</script>' + nl;
}).join('');

const at = page.search(/<script>\r?\n"use strict";/);
if (at < 0) throw new Error('mdedit_a.html の本体スクリプトが見つからない');
page = page.slice(0, at) + blocks + page.slice(at);
writeFileSync(join(here, 'mdedit_b.html'), page);
console.log('mdedit_b.html', (page.length / 1024).toFixed(0) + ' KB');
