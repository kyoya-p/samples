// 🤖[AI 生成・編集を含む (Claude)]
// セッションログ(~/.claude/projects/**/*.jsonl)のトークン使用量を集計し、usage_data.js に書き出す（HTML は静的ファイル claude-panel.html を直接編集。動的生成しない）
// 集計ロジックは usage_dashboard.js と同一(重複除外・synthetic除外)
// 🤖 hook (usage_hook.js) 経由以外の直接実行は即停止
if (!process.env.USAGE_GATE) process.exit(0);
const fs = require('fs'), path = require('path'), os = require('os');
function buildData() {
const root = path.join(os.homedir(), '.claude', 'projects');
const files = [];
(function walk(d) {
  if (!fs.existsSync(d)) return;
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p = path.join(d, e.name);
    if (e.isDirectory()) walk(p);
    else if (e.name.endsWith('.jsonl')) files.push(p);
  }
})(root);
const seen = new Set(); const rows = [];
for (const f of files) for (const line of fs.readFileSync(f, 'utf8').split('\n')) {
  if (!line.includes('"usage"')) continue;
  let j; try { j = JSON.parse(line); } catch { continue; }
  const m = j.message || j; const u = m.usage; const model = m.model || j.model;
  if (!u || typeof u.input_tokens !== 'number' || model === '<synthetic>') continue;
  const key = (j.requestId || '') + '|' + (m.id || '') + '|' + JSON.stringify(u);
  if (seen.has(key)) continue; seen.add(key);
  const parts = { input: u.input_tokens, cacheCreate: u.cache_creation_input_tokens || 0, cacheRead: u.cache_read_input_tokens || 0, output: u.output_tokens || 0 };
  rows.push({ model, effort: j.effort || m.effort || j.perTurnEffort || 'unknown', day: (j.timestamp || '').slice(0, 10), ts: Date.parse(j.timestamp) || 0, ...parts });
}
const sum = (arr) => arr.reduce((s, r) => s + r.input + r.cacheCreate + r.cacheRead + r.output, 0);
const agg = (arr) => ({ req: arr.length, total: sum(arr), input: arr.reduce((s, r) => s + r.input, 0), cacheCreate: arr.reduce((s, r) => s + r.cacheCreate, 0), cacheRead: arr.reduce((s, r) => s + r.cacheRead, 0), output: arr.reduce((s, r) => s + r.output, 0) });
const group = (keyFn) => { const g = {}; for (const r of rows) { const k = keyFn(r); (g[k] = g[k] || []).push(r); } return Object.entries(g).map(([k, v]) => ({ key: k, ...agg(v) })).sort((a, b) => b.total - a.total); };
const days = group(r => r.day || 'unknown').sort((a, b) => a.key.localeCompare(b.key));
// usage_sample.js が記録した使用率（5時間枠・週次）
const samplesPath = path.join(os.homedir(), '.claude', 'usage', 'usage_samples.jsonl');
const samples = fs.existsSync(samplesPath) ? fs.readFileSync(samplesPath, 'utf8').split('\n').filter(Boolean).map(l => JSON.parse(l)).sort((a, b) => Date.parse(a.ts) - Date.parse(b.ts)) : [];

const latestTxtPath = path.join(path.dirname(samplesPath), 'latest_usage.txt');
let latestUsageText = '', latestUsageTime = '';
if (fs.existsSync(latestTxtPath)) {
  try {
    latestUsageText = fs.readFileSync(latestTxtPath, 'utf8').trim();
    const stat = fs.statSync(latestTxtPath);
    latestUsageTime = new Date(stat.mtimeMs).toLocaleString('ja-JP');
  } catch (_) {}
}
if (!latestUsageText && samples.length) {
  const last = samples[samples.length - 1];
  latestUsageTime = last.ts ? new Date(last.ts).toLocaleString('ja-JP') : '';
  const lines = [];
  if (typeof last.sessionPct === 'number') lines.push('Current session: ' + last.sessionPct + '% used · resets ' + (last.sessionResets || ''));
  if (typeof last.weekPct === 'number') lines.push('Current week (all models): ' + last.weekPct + '% used · resets ' + (last.weekResets || ''));
  if (typeof last.weekAltPct === 'number') lines.push('Current week (' + (last.weekAltLabel || '') + '): ' + last.weekAltPct + '% used · resets ' + (last.weekAltResets || ''));
  latestUsageText = lines.join('\n');
}
const mTime = latestUsageText.match(/^\[取得日時:\s*([^\]]+)\]/);
if (mTime) {
  latestUsageTime = mTime[1].trim();
} else if (latestUsageTime) {
  latestUsageText = '[取得日時: ' + latestUsageTime + ']\n' + latestUsageText;
}

// 過去サンプルで枠情報が欠損している場合、直前の値を引き継ぐ（チャートの連続性確保）
let lastRunning = {};
for (const s of samples) {
  if (typeof s.sessionPct !== 'number' && typeof lastRunning.sessionPct === 'number') {
    s.sessionPct = lastRunning.sessionPct;
    s.sessionResets = lastRunning.sessionResets || '';
  }
  if (typeof s.weekPct !== 'number' && typeof lastRunning.weekPct === 'number') {
    s.weekPct = lastRunning.weekPct;
    s.weekResets = lastRunning.weekResets || '';
  }
  if (typeof s.weekAltPct !== 'number' && typeof lastRunning.weekAltPct === 'number') {
    s.weekAltPct = lastRunning.weekAltPct;
    s.weekAltLabel = lastRunning.weekAltLabel || '';
    s.weekAltResets = lastRunning.weekAltResets || '';
  }
  if (typeof s.weekAltPct === 'number') {
    lastRunning.weekAltPct = s.weekAltPct;
    lastRunning.weekAltLabel = s.weekAltLabel;
    if (s.weekAltResets) lastRunning.weekAltResets = s.weekAltResets;
  }
  if (typeof s.sessionPct === 'number') lastRunning.sessionPct = s.sessionPct;
  if (s.sessionResets) lastRunning.sessionResets = s.sessionResets;
  if (typeof s.weekPct === 'number') lastRunning.weekPct = s.weekPct;
  if (s.weekResets) lastRunning.weekResets = s.weekResets;
}

// usage_samples.jsonl のうち、モデル別の区間値（byModel）を持つ記録だけを使う
const modelSamples = samples.filter(s => s.byModel);
// 週次上限の推定（推定値）: 最新の週次使用率 = 週ウィンドウ内トークン ÷ 上限 から逆算。使用率は整数丸めのため誤差あり
const WEEK_MS = 7 * 86400000;
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
// "Oct 19, 7am (Asia/Tokyo)" → UTC ms（JST=UTC+9）
const parseReset = (s, year) => { const m = s.match(/(\w{3}) (\d{1,2}), (\d{1,2})(?::(\d{2}))?(am|pm)/); if (!m) return null; const h = (+m[3] % 12) + (m[5] === 'pm' ? 12 : 0); return Date.UTC(year, MONTHS.indexOf(m[1]), +m[2], h - 9, +(m[4] || 0)); };
// 🤖 AI追加: リセット表記が欠けた記録 (2026-12-11〜12 の /usage 形式変更で取得漏れ) を、後の記録のリセット時刻で補う
//   条件: 使用率 > 0、後の記録の使用率以下 (途中でリセットされていない)、記録時刻がその枠の期間内。ファイル (jsonl) は変更しない
//   最後の記録より後の起点として、毎回更新される latest_usage.txt の値も使う
let latestTxtMs = 0;
try { latestTxtMs = fs.statSync(latestTxtPath).mtimeMs; } catch (_) {}
for (const [pctKey, resetKey, lenMs, re] of [
  ['sessionPct', 'sessionResets', 5 * 3600000, /Current session:\s*(\d+)% used(?:[^\n]*?·\s*resets\s*([^\n]+))?/i],
  ['weekPct', 'weekResets', WEEK_MS, /Current week(?:\s*\(all models\))?:\s*(\d+)% used(?:[^\n]*?·\s*resets\s*([^\n]+))?/i],
  ['weekAltPct', 'weekAltResets', WEEK_MS, /Current week\s*\((?!all models)[^)]+\):\s*(\d+)% used(?:[^\n]*?·\s*resets\s*([^\n]+))?/i],
]) {
  let next = null;
  const lm = latestTxtMs && samples.length && latestTxtMs >= Date.parse(samples[samples.length - 1].ts) ? latestUsageText.match(re) : null;
  if (lm && lm[2]) { const r = parseReset(lm[2].trim(), new Date(latestTxtMs).getUTCFullYear()); if (r) next = { str: lm[2].trim(), reset: r, pct: +lm[1] }; }
  for (let i = samples.length - 1; i >= 0; i--) {
    const s = samples[i], ts = Date.parse(s.ts), pct = s[pctKey];
    if (s[resetKey]) { const r = parseReset(s[resetKey], new Date(ts).getUTCFullYear()); next = r ? { str: s[resetKey], reset: r, pct } : null; continue; }
    if (!next || typeof pct !== 'number' || !(pct > 0) || pct > next.pct || ts <= next.reset - lenMs || ts >= next.reset) { next = null; continue; }
    s[resetKey] = next.str; next.pct = pct;
  }
}
let weekCap = null;
const lastW = [...samples].reverse().find(s => s.weekPct > 0);
if (lastW) {
  const end = parseReset(lastW.weekResets, new Date(lastW.ts).getUTCFullYear());
  if (end) {
    const start = end - WEEK_MS;
    const used = rows.filter(r => r.ts >= start && r.ts < end).reduce((s, r) => s + r.input + r.cacheCreate + r.cacheRead + r.output, 0);
    if (used > 0) weekCap = { tokens: Math.round(used / (lastW.weekPct / 100)), used, pct: lastW.weekPct, start, end };
  }
}
// 100% 到達の予測（推定）: 最新記録の使用率から直線外挿する。ペースの基準は2種
//   t100   : 枠の開始(=リセット時刻-枠長、開始時0%)からの平均ペース
//   h1.t100: 5h枠は1時間前、7d枠は1日前（週次グラフの表示期間3d以下では、ブラウザ側で now-1h の値を起点に再計算）のサンプル(同一枠内・使用率が現在値より小さいもの)からの直近ペース
const proj = {};
const lastS = samples[samples.length - 1];
if (lastS) {
  const ts = Date.parse(lastS.ts), year = new Date(ts).getUTCFullYear();
  for (const [key, pctKey, resetKey, lenMs] of [['session', 'sessionPct', 'sessionResets', 5 * 3600000], ['week', 'weekPct', 'weekResets', WEEK_MS], ['weekAlt', 'weekAltPct', 'weekAltResets', WEEK_MS]]) {
    const reset = parseReset(lastS[resetKey] || '', year);
    if (!reset || typeof lastS[pctKey] !== 'number') continue;
    const start = reset - lenMs, pct = lastS[pctKey];
    const rate = ts > start ? pct / (ts - start) : 0; // %/ms
    const isWeek = lenMs === WEEK_MS;
    const lookbackMs = isWeek ? 86400000 : 3600000;
    const lookbackLabel = isWeek ? '1日' : '1時間';
    // 基準時間以上前で最も新しく、同一枠(リセット表記が一致)かつ使用率が現在値より小さいサンプル
    // 同一枠の判定はリセット時刻の一致（表記は分単位で揺れるため15分以内を同一とみなす）
    const sameWindow = s => Math.abs(parseReset(s[resetKey] || '', year) - reset) < 15 * 60000;
    // 基準時間以上前の記録が無い場合は、同一枠で基準時間以内の最も古い記録（現在値より小さいもの）を起点にする
    // 🤖 AI変更: 基準時刻 tb = ts - lb の使用率を枠開始(0%)と同一枠サンプルの線形補間で算出し、直近短時間区間の誤外挿を防ぐ
    const mkRecent = lb => {
      const tb = ts - lb;
      if (tb < start) return null;
      const pts = samples
        .filter(s => sameWindow(s) && typeof s[pctKey] === 'number')
        .map(s => ({ t: Date.parse(s.ts), v: s[pctKey] }))
        .filter(q => q.t >= start && q.t <= ts);
      let a = { t: start, v: 0 }, b = null;
      for (const q of pts) {
        if (q.t <= tb) a = q;
        else { b = q; break; }
      }
      const v0 = b ? a.v + (b.v - a.v) * (tb - a.t) / (b.t - a.t) : a.v;
      if (!(pct > v0)) return null;
      const rr = (pct - v0) / (ts - tb); // %/ms
      return { ts0: tb, pct0: Math.round(v0 * 10) / 10, t100: rr > 0 ? Math.round(ts + (100 - pct) / rr) : null };
    };
    const h1 = mkRecent(lookbackMs);
    proj[key] = {
      ts, pct, start, reset,
      t100: rate > 0 ? Math.round(ts + (100 - pct) / rate) : null,
      h1,
      // 基準が出せない理由（表示用）
      h1Reason: h1 ? null : (ts - start < lookbackMs ? `枠開始から${lookbackLabel}未満` : `${lookbackLabel}前から増加なし`),
    };
    if (key === 'weekAlt') proj[key].label = lastS.weekAltLabel || '';
  }
}
// 過去を含む全ての枠 (5h / 週次): 使用が発生した（pct > 0）サンプルのリセット時刻ごとに [リセット時刻-枠長, リセット時刻]。グラフの背景帯に使う
// 未使用（残量100%）の間はリセット時刻がスライドするだけなので、session無しの区間として除外する
// リセット表記は分単位で揺れるため、15 分以内は同一の枠とみなす
const windows = { session: [], week: [] };
for (const [key, pctKey, resetKey, lenMs] of [['session', 'sessionPct', 'sessionResets', 5 * 3600000], ['week', 'weekPct', 'weekResets', WEEK_MS]]) {
  for (const s of samples) {
    if (!((s[pctKey] || 0) > 0)) continue;
    const reset = parseReset(s[resetKey] || '', new Date(s.ts).getUTCFullYear());
    if (reset && !windows[key].some(w => Math.abs(w.reset - reset) < 15 * 60000)) windows[key].push({ start: reset - lenMs, reset });
  }
  windows[key].sort((a, b) => a.reset - b.reset);
  // 実際の終了: 次の枠が期日より前に始まっていたら (期日前にリセットされた) その開始まで。枠の重なりを避ける
  for (let i = 0; i < windows[key].length; i++) {
    const w = windows[key][i];
    const nextStart = windows[key].slice(i + 1).map(n => n.start).filter(st => st > w.start && st < w.reset);
    w.end = nextStart.length ? Math.min(...nextStart) : w.reset;
  }
}
return {
  generated: new Date().toISOString(),
  files: files.length,
  samples,
  modelSamples,
  weekCap,
  proj,
  windows,
  latestUsageText,
  latestUsageTime,
  total: agg(rows),
  byModel: group(r => r.model),
  byModelEffort: group(r => r.model + ' / ' + r.effort),
  byDay: days,
  requests: rows.length,
};
}
// 🤖 AI変更: HTML(claude-panel.html)は静的ソースとして直接編集する。ここでは動的生成せず、usage_data.js のみ書き出す
function writePanel(data = buildData()) {
  const outPath = path.join(os.homedir(), '.claude', 'usage', 'usage_data.js'); // 🤖 ホームディレクトリ相対 (コードの配置場所に依存しない。パネル HTML も同じ場所に置く)
  fs.writeFileSync(outPath, 'window.__USAGE = ' + JSON.stringify(data) + ';\n', 'utf8'); // ページが再読込せずに読み直すデータ
  return { outPath, data };
}

module.exports = { buildData, writePanel };
if (require.main === module) {
  const { outPath, data } = writePanel();
  console.log('written', outPath, 'files=' + data.files, 'requests=' + data.requests, 'total=' + data.total.total);
}
