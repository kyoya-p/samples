// `agy -p "/usage"` の出力から 5時間枠・週次の残量を読み取り、usage_samples.jsonl に1行追記する
// 同じ行に、前回記録から今回までのモデル別トークン使用量（区間の増加分 byModel）も含める
// 出力形式:
// Gemini Models	Weekly Limit Remaining	100%	2026-10-23T00:57:45Z
// Gemini Models	Five Hour Limit Remaining	100%	2026-10-16T05:57:45Z
// Claude and GPT models	Weekly Limit Remaining	100%	2026-10-23T01:01:13Z
// Claude and GPT models	Five Hour Limit Remaining	100%	2026-10-16T06:01:13Z
// Gemini 4 Argon	Gemini 4 Argon Weekly Limit	95%	2026-10-23T00:56:44Z
// 🤖 hook (usage_hook.js) 経由以外の直接実行は即停止
if (!process.env.USAGE_GATE) process.exit(0);
const fs = require('fs'), path = require('path'), os = require('os');
const { execSync } = require('child_process');

const extraPaths = [
  path.join(os.homedir(), 'AppData', 'Local', 'mise', 'installs', 'antigravity-cli', 'latest'),
  path.join(os.homedir(), 'AppData', 'Local', 'Microsoft', 'WinGet', 'Links'),
  path.join(os.homedir(), 'AppData', 'Local', 'mise', 'shims'),
].filter(p => fs.existsSync(p) && !(process.env.PATH || '').includes(p));
if (extraPaths.length) {
  process.env.PATH = extraPaths.join(path.delimiter) + path.delimiter + (process.env.PATH || '');
}

function getBrainDirs() {
  const list = [];
  const agyBrain = path.join(os.homedir(), '.gemini', 'antigravity-cli', 'brain');
  if (fs.existsSync(agyBrain)) list.push(agyBrain);
  const t3Base = path.join(os.homedir(), '.t3', 'userdata', 'providers', 'antigravity');
  if (fs.existsSync(t3Base)) {
    try {
      for (const ent of fs.readdirSync(t3Base, { withFileTypes: true })) {
        if (!ent.isDirectory()) continue;
        const b = path.join(t3Base, ent.name, 'antigravity-acp', 'brain');
        if (fs.existsSync(b)) list.push(b);
      }
    } catch (_) {}
  }
  return list;
}

const MODEL_RE = /Model Selection` from .+? to ([^\n`]+?)(?: \(([^)]+)\))?\. No need to comment/;
const HARNESS_MODEL_RE = /through the Antigravity harness, as ([^\s<]+?)\./;

function loadT3ModelResolver() {
  const t3User = path.join(os.homedir(), '.t3', 'userdata');
  const nameMap = {};
  try {
    const mmPath = path.join(t3User, 'model-manifest.json');
    if (fs.existsSync(mmPath)) {
      const mm = JSON.parse(fs.readFileSync(mmPath, 'utf8'));
      for (const m of (mm?.manifest?.providers?.antigravity?.models || [])) {
        if (m.slug && m.name) {
          nameMap[m.slug] = m.name.replace(/\s*\([^)]*\)\s*$/, '').trim();
        }
      }
    }
  } catch { /* skip */ }

  const formatSlug = (slug) => {
    if (!slug) return 'unknown';
    if (nameMap[slug]) return nameMap[slug];
    return slug
      .replace(/-(\d+)-(\d+)$/, ' $1.$2')
      .split('-')
      .map(w => w ? w[0].toUpperCase() + w.slice(1) : w)
      .join(' ');
  };
  const formatEff = (eff) => eff ? eff[0].toUpperCase() + eff.slice(1) : 'unknown';

  const runsByProviderThread = {}, runsByThread = {}, nativeToInfo = {}, threadFallback = {};
  try {
    const dbPath = path.join(t3User, 'statev2.sqlite');
    if (fs.existsSync(dbPath)) {
      const { DatabaseSync } = require('node:sqlite');
      const db = new DatabaseSync(dbPath, { readOnly: true });
      try {
        for (const r of db.prepare("SELECT provider_thread_id, thread_id, payload_json FROM orchestration_v2_projection_provider_threads WHERE driver='antigravity'").all()) {
          try {
            const p = JSON.parse(r.payload_json);
            const nid = p?.nativeThreadRef?.nativeId;
            if (nid) nativeToInfo[nid] = { threadId: r.thread_id, providerThreadId: r.provider_thread_id };
          } catch { /* skip */ }
        }
        for (const r of db.prepare("SELECT thread_id, provider_thread_id, requested_at, completed_at, payload_json FROM orchestration_v2_projection_runs WHERE provider='antigravity' ORDER BY ordinal ASC").all()) {
          try {
            const p = JSON.parse(r.payload_json);
            const ms = p?.modelSelection;
            if (!ms?.model) continue;
            const effVal = (ms.options || []).find(o => o.id === 'thinking_level')?.value;
            const entry = {
              reqMs: Date.parse(p.requestedAt || r.requested_at) || 0,
              compMs: Date.parse(p.completedAt || r.completed_at) || Infinity,
              model: formatSlug(ms.model),
              eff: effVal ? formatEff(effVal) : 'Default',
            };
            if (r.provider_thread_id) {
              (runsByProviderThread[r.provider_thread_id] = runsByProviderThread[r.provider_thread_id] || []).push(entry);
            }
            if (r.thread_id) {
              (runsByThread[r.thread_id] = runsByThread[r.thread_id] || []).push(entry);
            }
          } catch { /* skip */ }
        }
        for (const r of db.prepare("SELECT thread_id, payload_json FROM orchestration_v2_projection_threads WHERE provider_instance_id='antigravity'").all()) {
          try {
            const p = JSON.parse(r.payload_json);
            const ms = p?.modelSelection;
            if (!ms?.model) continue;
            const effVal = (ms.options || []).find(o => o.id === 'thinking_level')?.value;
            threadFallback[r.thread_id] = {
              model: formatSlug(ms.model),
              eff: effVal ? formatEff(effVal) : 'Default',
            };
          } catch { /* skip */ }
        }
      } finally {
        db.close();
      }
    }
  } catch { /* skip */ }

  return {
    formatSlug,
    resolveAt(cid, tsMs) {
      const info = nativeToInfo[cid];
      if (!info) return null;
      const list = runsByProviderThread[info.providerThreadId] || runsByThread[info.threadId];
      if (list && list.length) {
        let best = null;
        for (const e of list) {
          if (tsMs >= e.reqMs && tsMs <= e.compMs) return { model: e.model, eff: e.eff };
          if (e.reqMs <= tsMs) best = e;
        }
        return best || list[0];
      }
      return threadFallback[info.threadId] || null;
    }
  };
}

// セッションログ（brain/*/transcript.jsonl）から期間 (fromMs, toMs] のモデル別使用量を集計
function modelUsage(fromMs, toMs) {
  const brainDirs = getBrainDirs();
  if (brainDirs.length === 0) return {};

  const t3Resolver = loadT3ModelResolver();
  const cidModel = {}, parentOf = {}, sessionDirs = [];
  for (const bDir of brainDirs) {
    let subDirs = [];
    try {
      subDirs = fs.readdirSync(bDir, { withFileTypes: true }).filter(d => d.isDirectory()).map(d => ({ bDir, cid: d.name }));
    } catch { continue; }
    for (const item of subDirs) {
      sessionDirs.push(item);
      const tFile = path.join(item.bDir, item.cid, '.system_generated', 'logs', 'transcript.jsonl');
      if (!fs.existsSync(tFile)) continue;
      try {
        const txt = fs.readFileSync(tFile, 'utf8');
        const m = txt.match(MODEL_RE);
        if (m) cidModel[item.cid] = { model: m[1].trim(), eff: (m[2] || 'unknown').trim() };
        for (const sub of txt.matchAll(/conversationId[":\s\\]+([0-9a-f-]{36})/gi)) {
          if (sub[1] !== item.cid) parentOf[sub[1]] = item.cid;
        }
      } catch { /* skip */ }
    }
  }

  const resolveModel = (cid, depth = 0) => {
    if (cidModel[cid]) return cidModel[cid];
    if (parentOf[cid] && depth < 5) return resolveModel(parentOf[cid], depth + 1);
    return { model: 'unknown', eff: 'unknown' };
  };
  const resolveT3At = (cid, tsMs, depth = 0) => {
    const hit = t3Resolver.resolveAt(cid, tsMs);
    if (hit) return hit;
    if (parentOf[cid] && depth < 5) return resolveT3At(parentOf[cid], tsMs, depth + 1);
    return null;
  };

  const seen = new Set(), byModel = {};
  for (const item of sessionDirs) {
    const tFile = path.join(item.bDir, item.cid, '.system_generated', 'logs', 'transcript.jsonl');
    if (!fs.existsSync(tFile)) continue;
    let { model: curModel, eff: curEff } = resolveModel(item.cid);
    let hasExplicitModelSelection = Boolean(cidModel[item.cid]);
    try {
      for (const line of fs.readFileSync(tFile, 'utf8').split('\n')) {
        if (line.includes('Model Selection')) {
          const m = line.match(MODEL_RE);
          if (m) { curModel = m[1].trim(); curEff = (m[2] || 'unknown').trim(); hasExplicitModelSelection = true; }
        }
        if (!hasExplicitModelSelection && line.includes('through the Antigravity harness, as ')) {
          const hm = line.match(HARNESS_MODEL_RE);
          if (hm) curModel = t3Resolver.formatSlug(hm[1]);
        }
        if (!line.includes('"PLANNER_RESPONSE"')) continue;
        let j; try { j = JSON.parse(line); } catch { continue; }
        if (j.type !== 'PLANNER_RESPONSE') continue;
        const ts = Date.parse(j.created_at) || 0;
        if (ts <= fromMs || ts > toMs) continue;
        const key = `${item.cid}|${j.step_index}|${j.created_at}`;
        if (seen.has(key)) continue;
        seen.add(key);
        const parts = {
          input: j.input_tokens || 0,
          cacheRead: j.cache_read_tokens || 0,
          output: j.output_tokens || 0,
        };
        const partTotal = parts.input + parts.cacheRead + parts.output;
        if (partTotal <= 0) continue;
        const t3Hit = !hasExplicitModelSelection ? resolveT3At(item.cid, ts) : null;
        const model = t3Hit ? t3Hit.model : curModel;
        const eff = t3Hit ? t3Hit.eff : curEff;
        const a = byModel[model] = byModel[model] || { req: 0, total: 0, input: 0, cacheRead: 0, output: 0 };
        a.req++;
        for (const [k, v] of Object.entries(parts)) { a[k] += v; a.total += v; }
        a.effort = a.effort || {};
        a.effort[eff] = (a.effort[eff] || 0) + partTotal;
      }
    } catch { /* skip */ }
  }
  return byModel;
}

const samplesPath = path.join(os.homedir(), '.gemini', 'usage', 'usage_samples.jsonl');
fs.mkdirSync(path.dirname(samplesPath), { recursive: true });
const prevLines = fs.existsSync(samplesPath) ? fs.readFileSync(samplesPath, 'utf8').trim().split('\n').filter(Boolean) : [];
const prev = prevLines.length ? JSON.parse(prevLines[prevLines.length - 1]) : null;
const prevTs = prev ? Date.parse(prev.ts) : 0;

// 過去の記録から各枠の最後の既知の値を抽出（情報がない usage の継続用）
const lastKnownLimits = {};
for (let i = prevLines.length - 1; i >= 0; i--) {
  try {
    const s = JSON.parse(prevLines[i]);
    if (s.limits) {
      for (const [k, lim] of Object.entries(s.limits)) {
        if (!lastKnownLimits[k] && lim && typeof lim.pct === 'number') {
          lastKnownLimits[k] = { ...lim };
        }
      }
    }
  } catch { /* skip */ }
}

let out = '';
let agyErr = '';
try {
  out = execSync('agy -p "/usage"', { encoding: 'utf8', timeout: 120000, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true, env: { ...process.env, AGY_USAGE_SAMPLING: '1' } });
} catch (e) {
  agyErr = e.message + (e.stderr ? ' | ' + String(e.stderr).trim() : '');
  console.error('agy /usage error:', agyErr);
}
if (out.trim()) {
  try {
    const latestTxtPath = path.join(path.dirname(samplesPath), 'latest_usage.txt');
    const header = '[取得日時: ' + new Date().toLocaleString('ja-JP') + ']';
    fs.writeFileSync(latestTxtPath, header + '\n' + out.trim() + '\n', 'utf8');
  } catch (_) {}
}

const lines = out.trim().split('\n').map(l => l.trim()).filter(Boolean);

const nowMs = Date.now();
// 🤖 AI追加: 1970-01-01(未使用ダミー)を除き、リセット時刻を過ぎた枠を期限切れ判定
const isExpired = (lim, tsMs) => {
  const r = lim?.reset ? Date.parse(lim.reset) : NaN;
  return Number.isFinite(r) && r > 0 && r <= tsMs;
};

const parsed = {};
const disabledKeys = new Set();
let parsedCount = 0;
for (const line of lines) {
  const parts = line.split('\t').map(p => p.trim());
  if (parts.length < 3) continue;
  const [modelGroup, limitType, pctStr, resetStr = ''] = parts;
  const g = modelGroup.toLowerCase();
  const prefix = g.includes('argon') ? 'gemini_argon' : g.includes('gemini') ? 'gemini' : 'claude_gpt';
  const key = prefix + (limitType.toLowerCase().includes('five') ? '_5h' : '_week');
  if (pctStr.toLowerCase() === 'disabled') {
    disabledKeys.add(key);
    continue;
  }
  const remainPct = parseInt(pctStr.replace('%', ''), 10);
  if (isNaN(remainPct)) {
    disabledKeys.add(key);
    continue;
  }
  const pct = remainPct;
  parsed[key] = {
    group: modelGroup,
    type: limitType,
    pct,               // 残量 (%)
    usedPct: 100 - pct, // 使用率 (%)
    reset: resetStr
  };
  parsedCount++;
}

// 🤖 AI変更: disabled 明示枠およびリセット期限切れ枠は前方補完しない
for (const [k, lim] of Object.entries(lastKnownLimits)) {
  if (!parsed[k] && !disabledKeys.has(k) && lim && !isExpired(lim, nowMs)) {
    parsed[k] = { ...lim };
  }
}

// agy から1行も取得できなかった場合は、前回値の使い回しを記録せず失敗として終了する（偽の値を残さない）
if (parsedCount === 0) {
  const msg = 'Failed to get agy /usage (no rows). ' + (agyErr || 'output: ' + JSON.stringify(out.slice(0, 500))) + ' | PATH=' + (process.env.PATH || '').slice(0, 300);
  try { fs.appendFileSync(path.join(path.dirname(samplesPath), 'sample_error.log'), new Date().toISOString() + ' ' + msg + '\n'); } catch { /* ignore */ }
  console.error(msg);
  process.exit(1);
}

// フック経由（USAGE_GATE）では、前回記録から10分未満かつ残量が増えていない（リセットでない）なら追記しない
if (process.env.USAGE_GATE && prev) {
  const reset = Object.keys(parsed).some(k => prev.limits?.[k] && parsed[k].pct > prev.limits[k].pct);
  if (!reset && Date.now() - prevTs < 10 * 60 * 1000) {
    console.log('skipped');
    process.exit(0);
  }
}

const nowIso = new Date(nowMs).toISOString();
const byModel = modelUsage(prevTs, Date.parse(nowIso));
const tokens = Object.values(byModel).reduce((acc, a) => ({
  total: acc.total + a.total,
  input: acc.input + a.input,
  cacheRead: acc.cacheRead + a.cacheRead,
  output: acc.output + a.output,
  req: acc.req + a.req,
}), { total: 0, input: 0, cacheRead: 0, output: 0, req: 0 });

const sample = {
  ts: nowIso,
  from: new Date(prevTs).toISOString(),
  limits: parsed,
  tokens,
  byModel,
};

fs.appendFileSync(samplesPath, JSON.stringify(sample) + '\n', 'utf8');
console.log('appended', JSON.stringify(sample));
