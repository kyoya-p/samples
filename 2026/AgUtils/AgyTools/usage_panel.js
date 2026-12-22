// 🤖[AI 生成・編集を含む (Claude)]
// セッションログ(~/.gemini/antigravity-cli/brain/*/transcript.jsonl)のトークン使用量と usage_samples.jsonl を集計し、
// usage_data.js に書き出す（HTML は静的ファイル agy-panel.html を直接編集。動的生成しない）
// 🤖 hook (usage_hook.js) 経由以外の直接実行は即停止
if (!process.env.USAGE_GATE) process.exit(0);
const fs = require('fs'), path = require('path'), os = require('os');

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

function buildData() {
const t3Resolver = loadT3ModelResolver();

// サブエージェントのモデル継承解決用
const cidModel = {}, parentOf = {}, sessionDirs = [];
for (const bDir of getBrainDirs()) {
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

const seen = new Set(), rows = [];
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
      const key = `${item.cid}|${j.step_index}|${j.created_at}`;
      if (seen.has(key)) continue;
      seen.add(key);
      const parts = {
        input: j.input_tokens || 0,
        cacheRead: j.cache_read_tokens || 0,
        output: j.output_tokens || 0,
      };
      if (parts.input + parts.cacheRead + parts.output <= 0) continue;
      const ts = Date.parse(j.created_at) || 0;
      const t3Hit = !hasExplicitModelSelection ? resolveT3At(item.cid, ts) : null;
      rows.push({
        model: t3Hit ? t3Hit.model : curModel,
        effort: t3Hit ? t3Hit.eff : curEff,
        day: (j.created_at || '').slice(0, 10),
        ts,
        ...parts,
      });
    }
  } catch { /* skip */ }
}

const sum = arr => arr.reduce((s, r) => s + r.input + r.cacheRead + r.output, 0);
const agg = arr => ({
  req: arr.length,
  total: sum(arr),
  input: arr.reduce((s, r) => s + r.input, 0),
  cacheRead: arr.reduce((s, r) => s + r.cacheRead, 0),
  output: arr.reduce((s, r) => s + r.output, 0),
});
const group = keyFn => {
  const g = {};
  for (const r of rows) { const k = keyFn(r); (g[k] = g[k] || []).push(r); }
  return Object.entries(g).map(([k, v]) => ({ key: k, ...agg(v) })).sort((a, b) => b.total - a.total);
};
const days = group(r => r.day || 'unknown').sort((a, b) => a.key.localeCompare(b.key));

const samplesPath = path.join(os.homedir(), '.gemini', 'usage', 'usage_samples.jsonl');
const samples = fs.existsSync(samplesPath)
  ? fs.readFileSync(samplesPath, 'utf8').trim().split('\n').filter(Boolean).map(l => JSON.parse(l)).sort((a, b) => Date.parse(a.ts) - Date.parse(b.ts))
  : [];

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
  if (last.limits) {
    latestUsageText = Object.values(last.limits).map(l => l.group + '\t' + l.type + '\t' + l.pct + '%\t' + (l.reset || '')).join('\n');
  }
}
const mTime = latestUsageText.match(/^\[取得日時:\s*([^\]]+)\]/);
if (mTime) {
  latestUsageTime = mTime[1].trim();
} else if (latestUsageTime) {
  latestUsageText = '[取得日時: ' + latestUsageTime + ']\n' + latestUsageText;
}

// 🤖 AI追加: 1970-01-01(未使用ダミー)を除き、リセット時刻を過ぎた枠を期限切れ判定
const isExpired = (lim, tsMs) => {
  const r = lim?.reset ? Date.parse(lim.reset) : NaN;
  return Number.isFinite(r) && r > 0 && r <= tsMs;
};

// 🤖 AI変更: 期限切れの引き継ぎ値を除外したうえで、欠損している有効枠を前方補完する（usage_samples.jsonl は書き換えない）
let lastRunningLimits = {};
for (const s of samples) {
  const sTs = Date.parse(s.ts) || 0;
  if (s.limits) {
    for (const [k, lim] of Object.entries(s.limits)) {
      if (isExpired(lim, sTs)) delete s.limits[k];
    }
    for (const [k, lim] of Object.entries(lastRunningLimits)) {
      if (!s.limits[k] && lim && !isExpired(lim, sTs)) s.limits[k] = { ...lim };
    }
    for (const [k, lim] of Object.entries(s.limits)) {
      if (lim && typeof lim.pct === 'number' && !isExpired(lim, sTs)) lastRunningLimits[k] = { ...lim };
    }
  }
}

// byModel が未記録、または unknown を含む過去行があれば rows から補完・再解決
for (const s of samples) {
  const hasUnknown = s.byModel && (s.byModel.unknown || Object.values(s.byModel).some(a => a?.effort?.unknown));
  if (!s.byModel || hasUnknown) {
    const fromMs = Date.parse(s.from) || 0, toMs = Date.parse(s.ts) || 0;
    const bm = {};
    for (const r of rows) {
      if (r.ts <= fromMs || r.ts > toMs) continue;
      const a = bm[r.model] = bm[r.model] || { req: 0, total: 0, input: 0, cacheRead: 0, output: 0, effort: {} };
      const tot = r.input + r.cacheRead + r.output;
      a.req++; a.input += r.input; a.cacheRead += r.cacheRead; a.output += r.output; a.total += tot;
      a.effort[r.effort] = (a.effort[r.effort] || 0) + tot;
    }
    if (!s.byModel || Object.keys(bm).length > 0) {
      s.byModel = bm;
    }
  }
}
const modelSamples = samples.filter(s => s.byModel && Object.keys(s.byModel).length > 0);

// 残量0%（使用率100%）到達の予測（推定）: 使用率 usedPct = 100 - pct（残量）を基準に直線外挿
const WEEK_MS = 7 * 86400000;
const FIVE_H_MS = 5 * 3600000;
const BUCKETS = [
  ['gemini_5h', FIVE_H_MS],
  ['gemini_week', WEEK_MS],
  ['gemini_argon_week', WEEK_MS],
  ['claude_gpt_5h', FIVE_H_MS],
  ['claude_gpt_week', WEEK_MS],
];
const usedOf = (s, key) => {
  const lim = s?.limits?.[key];
  if (!lim) return null;
  return typeof lim.usedPct === 'number' ? lim.usedPct : (100 - (lim.pct ?? 100));
};
const resetOf = (s, key) => {
  const r = s?.limits?.[key]?.reset;
  return r ? (Date.parse(r) || null) : null;
};

const proj = {};
const lastS = samples[samples.length - 1];
if (lastS) {
  const ts = Date.parse(lastS.ts);
  for (const [key, lenMs] of BUCKETS) {
    const reset = resetOf(lastS, key);
    const pct = usedOf(lastS, key);
    if (!reset || pct === null) continue;
    const start = reset - lenMs;
    const rate = ts > start ? pct / (ts - start) : 0; // %/ms
    const isWeek = lenMs === WEEK_MS;
    const lookbackMs = isWeek ? 86400000 : 3600000;
    const lookbackLabel = isWeek ? '1日' : '1時間';
    const sameWindow = s => {
      const r = resetOf(s, key);
      return r !== null && Math.abs(r - reset) < 15 * 60000;
    };
    // 🤖 AI変更: 基準時刻 tb = ts - lb の使用率を枠開始(0%)と同一枠サンプルの線形補間で算出し、直近短時間区間の誤外挿を防ぐ
    const mkRecent = lb => {
      const tb = ts - lb;
      if (tb < start) return null;
      const pts = samples
        .filter(s => sameWindow(s) && usedOf(s, key) !== null)
        .map(s => ({ t: Date.parse(s.ts), v: usedOf(s, key) }))
        .filter(q => q.t >= start && q.t <= ts);
      let a = { t: start, v: 0 }, b = null;
      for (const q of pts) {
        if (q.t <= tb) a = q;
        else { b = q; break; }
      }
      const v0 = b ? a.v + (b.v - a.v) * (tb - a.t) / (b.t - a.t) : a.v;
      if (!(pct > v0)) return null;
      const rr = (pct - v0) / (ts - tb);
      return { ts0: tb, pct0: Math.round(v0 * 10) / 10, t100: rr > 0 ? Math.round(ts + (100 - pct) / rr) : null };
    };
    const h1 = mkRecent(lookbackMs);
    proj[key] = {
      ts, pct, remainPct: 100 - pct, start, reset,
      t100: rate > 0 ? Math.round(ts + (100 - pct) / rate) : null,
      h1,
      h1Reason: h1 ? null : (ts - start < lookbackMs ? `枠開始から${lookbackLabel}未満` : `${lookbackLabel}前から増加なし`),
    };
  }
}

// 過去を含む全ての枠: 使用が発生した（usedPct > 0）サンプルのリセット時刻ごとに [リセット時刻-枠長, リセット時刻]。グラフの背景帯に使う
// 未使用（残量100%）の間はリセット時刻が現在時刻+枠長でスライドするだけなので、session無しの区間として除外する
// リセット表記は分単位で揺れるため、15 分以内は同一の枠とみなす
const windows = {};
for (const [key, lenMs] of BUCKETS) {
  windows[key] = [];
  for (const s of samples) {
    const used = usedOf(s, key);
    if (!(used > 0)) continue;
    const reset = resetOf(s, key);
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
  files: sessionDirs.length,
  samples,
  modelSamples,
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

// 🤖 AI変更: HTML(agy-panel.html)は静的ソースとして直接編集する。ここでは動的生成せず、usage_data.js のみ書き出す
function writePanel(data = buildData()) {
  const outPath = path.join(os.homedir(), '.gemini', 'usage', 'usage_data.js'); // 🤖 ホームディレクトリ相対 (コードの配置場所に依存しない。パネル HTML も同じ場所に置く)
  fs.writeFileSync(outPath, 'window.__USAGE = ' + JSON.stringify(data) + ';\n', 'utf8'); // ページが再読込せずに読み直すデータ
  return { outPath, data };
}

module.exports = { buildData, writePanel };

if (require.main === module) {
  const { outPath, data } = writePanel();
  console.log('written', outPath, 'conversations=' + data.files, 'requests=' + data.requests, 'total=' + data.total.total);
}
