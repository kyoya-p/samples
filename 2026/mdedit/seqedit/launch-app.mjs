// 🤖 AI生成: seqedit.html を Chrome のアプリケーションモード (--app) で起動する / ショートカットを作る。OS 非依存
// 使い方: node launch-app.mjs [--shortcut] [html]   (mise run app / mise run shortcut)
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, writeFileSync, chmodSync } from 'node:fs';
import { resolve, dirname, basename, join } from 'node:path';
import { homedir } from 'node:os';
import { pathToFileURL, fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const mkShortcut = args.includes('--shortcut');
const html = resolve(here, args.find(a => !a.startsWith('--')) || 'seqedit.html');
const env = process.env;
const cands = {
  win32: [`${env.ProgramFiles}\\Google\\Chrome\\Application\\chrome.exe`, `${env['ProgramFiles(x86)']}\\Google\\Chrome\\Application\\chrome.exe`, `${env.LOCALAPPDATA}\\Google\\Chrome\\Application\\chrome.exe`],
  darwin: ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'],
  linux: ['/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium', '/usr/bin/chromium-browser'],
}[process.platform] || [];
const chrome = [env.CHROME, ...cands].find(p => p && existsSync(p));
if (!chrome) { console.error('Chrome が見つからない。環境変数 CHROME に実行ファイルのパスを指定'); process.exit(1); }
if (!existsSync(html)) { console.error('HTML が見つからない: ' + html); process.exit(1); }
const url = pathToFileURL(html).href;
const chromeArgs = [`--app=${url}`, '--window-size=1400,900'];
const name = basename(html, '.html');

if (!mkShortcut) {
  spawn(chrome, chromeArgs, { detached: true, stdio: 'ignore' }).unref();
  console.log(`起動: ${chrome} ${chromeArgs.join(' ')}`);
} else if (process.platform === 'win32') {
  // デスクトップ (OneDrive リダイレクト対応) に .lnk を作成
  const q = s => s.replace(/'/g, "''");
  const ps = `$d=[Environment]::GetFolderPath('Desktop');$p=Join-Path $d '${q(name)}.lnk';` +
    `$s=(New-Object -ComObject WScript.Shell).CreateShortcut($p);$s.TargetPath='${q(chrome)}';` +
    `$s.Arguments='${q(chromeArgs.map(a => `"${a}"`).join(' '))}';$s.WorkingDirectory='${q(here)}';$s.IconLocation='${q(chrome)},0';$s.Description='${q(name)} (Chrome app mode)';$s.Save();$p`;
  const r = spawnSync('powershell', ['-NoProfile', '-NonInteractive', '-Command', ps], { encoding: 'utf8' });
  if (r.status !== 0) { console.error(r.stderr); process.exit(1); }
  console.log('作成: ' + r.stdout.trim());
} else if (process.platform === 'linux') {
  const dir = join(homedir(), '.local/share/applications'); mkdirSync(dir, { recursive: true });
  const p = join(dir, `${name}.desktop`);
  writeFileSync(p, `[Desktop Entry]\nType=Application\nName=${name}\nExec="${chrome}" ${chromeArgs.map(a => `"${a}"`).join(' ')}\nTerminal=false\n`);
  console.log('作成: ' + p);
} else if (process.platform === 'darwin') {
  const p = join(homedir(), 'Desktop', `${name}.command`);
  writeFileSync(p, `#!/bin/sh\nopen -na "Google Chrome" --args ${chromeArgs.map(a => `'${a}'`).join(' ')}\n`); chmodSync(p, 0o755);
  console.log('作成: ' + p);
} else { console.error('未対応 OS: ' + process.platform); process.exit(1); }
