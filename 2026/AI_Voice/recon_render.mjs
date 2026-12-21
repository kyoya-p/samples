// 🤖 AI生成: scene.json と transcript.txt から Teams 風 HTML を生成しヘッドレス Chrome で 1624x842 PNG に描画
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { pathToFileURL } from 'node:url';

const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const segDir = process.argv[2];
if (!segDir) {
  console.error('Usage: node recon_render.mjs <segDir>');
  process.exit(1);
}

const scenePath = path.join(segDir, 'scene.json');
const transPath = path.join(segDir, 'transcript.txt');
const htmlPath = path.join(segDir, 'scene.html');
const pngPath = path.join(segDir, 'recon.png');

const scene = JSON.parse(fs.readFileSync(scenePath, 'utf8'));
const transcript = fs.existsSync(transPath) ? fs.readFileSync(transPath, 'utf8').trim() : '';

const esc = s => String(s ?? '')
  .replace(/&/g, '&amp;')
  .replace(/</g, '&lt;')
  .replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;')
  .replace(/'/g, '&#39;');

const PALETTE = [
  ['#f4e4ec', '#9b4d71'],
  ['#e4ecf4', '#486a8c'],
  ['#e3f1e8', '#427556'],
  ['#f4eee2', '#8c723f'],
  ['#eae5f4', '#63528c'],
  ['#e2f0f2', '#3f7680'],
  ['#f4e7e2', '#8c5a46'],
  ['#ebecee', '#5a616c'],
];

const participants = Array.isArray(scene.participants) ? scene.participants.slice(0, 12) : [];
const slide = scene.slide || { title: '', lines: [], logo: '', page: '' };
const rawLines = Array.isArray(slide.lines) ? slide.lines : [];
const cleanLines = rawLines
  .map(l => String(l ?? '').trim().replace(/^[-*•・]\s*/, ''))
  .filter(l => l.length > 0);
const hasSlide = Boolean(String(slide.title ?? '').trim() || cleanLines.length > 0);
const isShare = scene.view === 'screenshare' || hasSlide;
const captionsPanel = !!scene.captions_panel;
let captions = Array.isArray(scene.captions) ? scene.captions.slice(0, 10) : [];
if (captionsPanel && captions.length === 0 && transcript) {
  captions = [{ speaker: '', text: transcript }];
}

const cols = Math.max(1, Math.ceil(Math.sqrt(Math.max(1, participants.length))));

function renderTile(p, i, compact) {
  const [bg, fg] = PALETTE[i % PALETTE.length];
  const initial = (p.initial || (p.name ? p.name[0] : '?')).slice(0, 2);
  const activeCls = p.active ? ' active' : '';
  return `<div class="tile${compact ? ' compact' : ''}${activeCls}" style="background:${bg}">
    <div class="avatar" style="background:${bg};color:${fg}">${esc(initial)}</div>
    <div class="tname">${esc(p.name || '')}</div>
  </div>`;
}

let stageHtml = '';
if (isShare) {
  const stripHtml = participants.length
    ? `<div class="strip">${participants.map((p, i) => renderTile(p, i, true)).join('')}</div>`
    : '';
  const logoHtml = slide.logo ? `<div class="slogo">${esc(slide.logo)}</div>` : '';
  const pageHtml = slide.page ? `<div class="spage">${esc(slide.page)}</div>` : '';
  const linesHtml = cleanLines.map(l => `<li>${esc(l)}</li>`).join('');
  stageHtml = `<div class="share-wrap">
    ${stripHtml}
    <div class="slide">
      ${logoHtml}
      <div class="stitle">${esc(slide.title || '')}</div>
      <ul class="slines">${linesHtml}</ul>
      ${pageHtml}
    </div>
  </div>`;
} else {
  const tiles = participants.length
    ? participants.map((p, i) => renderTile(p, i, false)).join('')
    : '<div class="empty-msg">No participants</div>';
  stageHtml = `<div class="gallery" style="grid-template-columns:repeat(${cols},minmax(0,1fr))">${tiles}</div>`;
}

const capHtml = captionsPanel
  ? `<aside class="captions">
      <div class="cap-hd">Live Captions</div>
      <div class="cap-list">
        ${captions.map(c => `<div class="cap-item">
          ${c.speaker ? `<div class="cap-sp">${esc(c.speaker)}</div>` : ''}
          <div class="cap-tx">${esc(c.text || '')}</div>
        </div>`).join('')}
      </div>
    </aside>`
  : '';

const html = `<!doctype html>
<!-- 🤖 AI生成: recon_render.mjs -->
<html lang="ja">
<head>
<meta charset="utf-8">
<style>
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1624px;height:842px;overflow:hidden;font-family:"Segoe UI","Yu Gothic UI",Meiryo,sans-serif;background:#f5f5f5;color:#242424}
.app{display:flex;width:1624px;height:842px}
.rail{width:60px;flex:0 0 60px;background:#ebebeb;border-right:1px solid #dcdcdc;display:flex;flex-direction:column;align-items:center;padding:12px 0;gap:18px;color:#616161;font-size:10px}
.rail .ico{width:24px;height:24px;border-radius:6px;background:#d8d8d8}
.rail .ico.on{background:#5b5fc7}
.right{flex:1;display:flex;flex-direction:column;min-width:0}
.titlebar{height:44px;flex:0 0 44px;background:#ebebeb;border-bottom:1px solid #dcdcdc;display:flex;align-items:center;justify-content:center;position:relative;padding:0 16px}
.search{width:460px;height:28px;border-radius:6px;background:#ffffff;border:1px solid #d1d1d1;display:flex;align-items:center;padding:0 12px;color:#707070;font-size:12px}
.toolbar{height:56px;flex:0 0 56px;background:#f5f5f5;border-bottom:1px solid #e0e0e0;display:flex;align-items:center;justify-content:space-between;padding:0 16px}
.clock{font-size:13px;color:#424242;min-width:90px;font-variant-numeric:tabular-nums}
.ctrls{display:flex;align-items:center;gap:14px;font-size:11px;color:#424242}
.ctrl{display:flex;flex-direction:column;align-items:center;gap:2px;min-width:44px}
.ctrl .dot{width:18px;height:18px;border-radius:4px;border:1.5px solid #616161}
.ctrl.on .dot{background:#5b5fc7;border-color:#5b5fc7}
.leave{background:#c4314b;color:#fff;border-radius:4px;padding:7px 16px;font-size:12px;font-weight:600}
.body{flex:1;display:flex;min-height:0;background:#ffffff}
.stage{flex:1;min-width:0;min-height:0;padding:10px;background:#ffffff;display:flex;flex-direction:column}
.gallery{flex:1;display:grid;gap:8px;min-height:0}
.tile{position:relative;border-radius:6px;display:flex;align-items:center;justify-content:center;overflow:hidden;border:2px solid transparent}
.tile.active{border-color:#5b5fc7}
.tile .avatar{width:96px;height:96px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:36px;font-weight:600;border:2px solid rgba(0,0,0,.08);filter:brightness(.95)}
.tile.compact{width:136px;height:102px;flex:0 0 136px}
.tile.compact .avatar{width:46px;height:46px;font-size:18px}
.tname{position:absolute;left:8px;bottom:6px;background:rgba(36,36,36,.72);color:#fff;font-size:11px;padding:2px 6px;border-radius:3px;max-width:calc(100% - 16px);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tile.compact .tname{font-size:10px;left:4px;bottom:4px;padding:1px 4px}
.share-wrap{flex:1;display:flex;flex-direction:column;gap:8px;min-height:0}
.strip{display:flex;gap:6px;height:110px;flex:0 0 110px;align-items:center;overflow:hidden;padding:2px 0}
.slide{flex:1;position:relative;background:#ffffff;border:1px solid #d9d9d9;border-radius:4px;padding:34px 48px;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.06)}
.slogo{position:absolute;top:24px;right:36px;color:#e60012;font-size:22px;font-weight:800;letter-spacing:.04em}
.stitle{font-size:26px;font-weight:700;color:#1a1a1a;margin-bottom:24px;padding-right:160px;line-height:1.3}
.slines{list-style:disc;padding-left:28px;font-size:18px;line-height:1.75;color:#2b2b2b}
.slines li{margin-bottom:8px}
.spage{position:absolute;right:24px;bottom:16px;font-size:13px;color:#666}
.empty-msg{display:flex;align-items:center;justify-content:center;height:100%;color:#777;font-size:18px}
.captions{width:300px;flex:0 0 300px;border-left:1px solid #e0e0e0;background:#ffffff;display:flex;flex-direction:column;padding:12px 14px;overflow:hidden}
.cap-hd{font-size:14px;font-weight:700;color:#242424;padding-bottom:10px;border-bottom:1px solid #ececec;margin-bottom:10px}
.cap-list{flex:1;display:flex;flex-direction:column;gap:10px;overflow:hidden}
.cap-sp{font-size:11px;font-weight:700;color:#424242;margin-bottom:2px}
.cap-tx{font-size:12.5px;line-height:1.45;color:#242424}
</style>
</head>
<body>
<div class="app">
  <nav class="rail">
    <div class="ico"></div>
    <div class="ico on"></div>
    <div class="ico"></div>
    <div class="ico"></div>
    <div class="ico"></div>
    <div class="ico"></div>
  </nav>
  <div class="right">
    <div class="titlebar">
      <div class="search">Search or ask Copilot</div>
    </div>
    <div class="toolbar">
      <div class="clock">${esc(scene.clock || '')}</div>
      <div class="ctrls">
        <div class="ctrl"><div class="dot"></div><span>Mic</span></div>
        <div class="ctrl"><div class="dot"></div><span>Camera</span></div>
        <div class="ctrl"><div class="dot"></div><span>Share</span></div>
        <div class="ctrl"><div class="dot"></div><span>React</span></div>
        <div class="ctrl"><div class="dot"></div><span>Chat</span></div>
        <div class="ctrl"><div class="dot"></div><span>People</span></div>
        <div class="ctrl"><div class="dot"></div><span>Copilot</span></div>
        <div class="ctrl${captionsPanel ? ' on' : ''}"><div class="dot"></div><span>Captions</span></div>
        <div class="ctrl"><div class="dot"></div><span>More</span></div>
      </div>
      <div class="leave">Leave</div>
    </div>
    <div class="body">
      <main class="stage">${stageHtml}</main>
      ${capHtml}
    </div>
  </div>
</div>
</body>
</html>`;

fs.writeFileSync(htmlPath, html, 'utf8');

const userDataDir = path.join(os.tmpdir(), 'recon_chrome');
fs.mkdirSync(userDataDir, { recursive: true });
const fileUrl = pathToFileURL(path.resolve(htmlPath)).href;
const res = spawnSync(CHROME, [
  '--headless=new',
  '--disable-gpu',
  '--hide-scrollbars',
  '--force-device-scale-factor=1',
  '--window-size=1624,842',
  `--user-data-dir=${userDataDir}`,
  `--screenshot=${path.resolve(pngPath)}`,
  fileUrl,
], { encoding: 'utf8', timeout: 30000 });

if (res.status !== 0 || !fs.existsSync(pngPath)) {
  console.error('Chrome screenshot failed:', res.status, res.stderr || res.stdout);
  process.exit(1);
}
console.log('RENDERED:', pngPath);
