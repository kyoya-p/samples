// 🤖 AI生成: usage hook をホームディレクトリへ配置して登録する。コードの配置場所に依存しない
// 使い方: node usage-install.mjs <claude|agy> [--t3-only]   (mise run on-hooks / claude-hook / agy-hook / t3code-hook)
//  1. 採取・集計スクリプトを ~/.claude/usage/bin (agy: ~/.gemini/usage/bin) へコピー
//  2. パネル HTML を ~/.claude/usage (agy: ~/.gemini/usage) へコピー。usage_data.js も同じ場所に生成される
//  3. hook の登録先にはホームディレクトリ側のパスを書く (再実行しても重複しない)
//  コードを更新したら再実行する
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const home = os.homedir();
const [tool, ...opts] = process.argv.slice(2);
const T = {
  claude: { src: 'ClaudeCodeTools', data: path.join(home, '.claude', 'usage'), html: 'claude-panel.html', env: { USAGE_SAMPLING: '1' } },
  agy: { src: 'AgyTools', data: path.join(home, '.gemini', 'usage'), html: 'agy-panel.html', env: { AGY_USAGE_SAMPLING: '1' } },
}[tool];
if (!T) { console.error('usage: node usage-install.mjs <claude|agy> [--t3-only]'); process.exit(1); }

// 1-2. コピー
const src = path.join(here, T.src), bin = path.join(T.data, 'bin');
fs.mkdirSync(bin, { recursive: true });
for (const f of ['usage_hook.js', 'usage_sample.js', 'usage_panel.js']) fs.copyFileSync(path.join(src, f), path.join(bin, f));
fs.copyFileSync(path.join(src, T.html), path.join(T.data, T.html));
console.log('installed', bin, '+', path.join(T.data, T.html));

// 3. 登録 (コマンドはホームディレクトリ側の usage_hook.js)
const cmd = 'node ' + path.join(bin, 'usage_hook.js').replace(/\\/g, '/');
const readJson = f => fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, 'utf8')) : {};
const writeJson = (f, j) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, JSON.stringify(j, null, 2) + '\n'); };
if (tool === 'claude') {
  const f = path.join(home, '.claude', 'settings.json'), j = readJson(f);
  j.hooks = j.hooks || {};
  for (const ev of ['UserPromptSubmit', 'Stop']) {
    j.hooks[ev] = (j.hooks[ev] || []).filter(x => !JSON.stringify(x).includes('usage_hook.js'));
    j.hooks[ev].unshift({ hooks: [{ type: 'command', command: cmd, timeout: 300, async: true }] });
  }
  writeJson(f, j); console.log('registered UserPromptSubmit/Stop in', f, '->', cmd);
} else {
  const reg = f => { const j = readJson(f); j['agy-usage'] = { Stop: [{ type: 'command', command: cmd, timeout: 300 }] }; writeJson(f, j); console.log('registered agy-usage Stop in', f, '->', cmd); };
  if (!opts.includes('--t3-only')) reg(path.join(home, '.gemini', 'config', 'hooks.json'));
  const t3 = path.join(home, '.t3', 'userdata', 'providers', 'antigravity');
  let n = 0;
  if (fs.existsSync(t3)) for (const d of fs.readdirSync(t3)) {
    const prof = path.join(t3, d);
    if (fs.existsSync(path.join(prof, 'antigravity-acp'))) { reg(path.join(prof, 'config', 'hooks.json')); n++; }
  }
  if (!n && opts.includes('--t3-only')) console.warn('No T3 Code Antigravity profile under', t3);
}

// パネルがすぐ表示できるよう usage_data.js を生成 (ローカルのログのみ読む)
try {
  execFileSync(process.execPath, [path.join(bin, 'usage_panel.js')], { env: { ...process.env, ...T.env, USAGE_GATE: '1' }, stdio: 'inherit', timeout: 150000 });
} catch (e) { console.warn('usage_data.js の生成に失敗:', e.message); }
