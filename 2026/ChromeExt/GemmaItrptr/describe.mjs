#!/usr/bin/env node
// 🤖 AI生成: 動画ファイルから映像の説明(X.v.md)と音声の説明(X.a.md)を生成する CLI。
// 映像: ffmpeg でフレームを抜き、Gemma 4(llama.cpp の OpenAI 互換 API)に画像として送る。
// 音声: ffmpeg で wav 化 → whisper.cpp で文字起こし → Gemma 4 が要約。
// 使い方: node describe.mjs [options] <動画|フォルダ>...
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";

const run = promisify(execFile);
const E = process.env;
const VIDEO_EXT = new Set([".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".ts"]);

const HERE = import.meta.dirname;
const opt = {
  api: E.LT_UPSTREAM || "http://b5401004l.win.sharp.co.jp:8080",
  model: E.GEMMA_MODEL || "",
  whisperBin: E.WHISPER_BIN || path.join(HERE, "whisper", "Release", "whisper-cli.exe"),
  whisperModel: E.WHISPER_MODEL || path.join(HERE, "whisper", "models", "ggml-medium.bin"),
  lang: E.WHISPER_LANG || "ja",
  interval: 10, // フレーム間隔(秒)
  maxFrames: 48, // 1 動画あたりの上限(超えたら間隔を広げる)
  batch: 6, // 1 回の要求に載せるフレーム数
  width: 768,
  timeoutSec: 300,
  force: false,
  only: "", // "v" / "a"
};
const files = [];
const HELP = `使い方: node describe.mjs [options] <動画|フォルダ>...
  --only v|a        映像(.v.md)のみ / 音声(.a.md)のみ
  --interval SEC    フレーム間隔(既定 ${opt.interval})
  --max-frames N    1 動画の最大フレーム数(既定 ${opt.maxFrames})
  --batch N         1 回の要求に載せるフレーム数(既定 ${opt.batch})
  --lang CODE       音声の言語(既定 ${opt.lang}、auto で自動判定)
  --force           既存の .v.md / .a.md を上書き
環境変数: LT_UPSTREAM(llama.cpp の URL)GEMMA_MODEL  WHISPER_BIN  WHISPER_MODEL(ggml モデルのパス・音声に必須)WHISPER_LANG`;

const a = process.argv.slice(2);
for (let i = 0; i < a.length; i++) {
  const k = a[i], v = () => a[++i];
  if (k === "-h" || k === "--help") { console.log(HELP); process.exit(0); }
  else if (k === "--only") opt.only = v();
  else if (k === "--interval") opt.interval = +v();
  else if (k === "--max-frames") opt.maxFrames = +v();
  else if (k === "--batch") opt.batch = +v();
  else if (k === "--lang") opt.lang = v();
  else if (k === "--force") opt.force = true;
  else files.push(k);
}
if (!files.length) { console.log(HELP); process.exit(1); }

const exists = (p) => fs.access(p).then(() => true, () => false);
const fmt = (s) => { s = Math.round(s); const p = (n) => String(n).padStart(2, "0"); return `${p(Math.floor(s / 3600))}:${p(Math.floor(s / 60) % 60)}:${p(s % 60)}`; };

async function collect(p) {
  const st = await fs.stat(p);
  if (st.isFile()) return [p];
  const out = [];
  for (const e of await fs.readdir(p, { withFileTypes: true })) {
    const f = path.join(p, e.name);
    if (e.isDirectory()) out.push(...await collect(f));
    else if (VIDEO_EXT.has(path.extname(e.name).toLowerCase())) out.push(f);
  }
  return out;
}

async function probe(file) {
  const { stdout } = await run("ffprobe", ["-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", file], { maxBuffer: 1 << 24 });
  const j = JSON.parse(stdout);
  return {
    duration: +j.format?.duration || 0,
    hasVideo: j.streams?.some((s) => s.codec_type === "video"),
    hasAudio: j.streams?.some((s) => s.codec_type === "audio"),
  };
}

// Gemma 4 へ 1 回問い合わせる(思考出力は止める)
async function chat(content, maxTokens = 1500) {
  const r = await fetch(opt.api.replace(/\/+$/, "") + "/v1/chat/completions", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      ...(opt.model ? { model: opt.model } : {}),
      messages: [{ role: "user", content }],
      temperature: 0.2,
      max_tokens: maxTokens,
      chat_template_kwargs: { enable_thinking: false },
    }),
    signal: AbortSignal.timeout(opt.timeoutSec * 1000),
  });
  if (!r.ok) throw new Error(`Gemma API ${r.status}: ${(await r.text()).slice(0, 200)}`);
  const j = await r.json();
  return (j.choices?.[0]?.message?.content ?? "").trim();
}

async function describeVideo(file, info) {
  let interval = opt.interval;
  if (info.duration / interval > opt.maxFrames) interval = Math.ceil(info.duration / opt.maxFrames);
  // ffmpeg が .cmd 経由だと % を含むファイル名が壊れるので、MJPEG を標準出力へ流して JPEG ごとに分ける
  const { stdout } = await run("ffmpeg", ["-v", "error", "-i", file, "-vf", `fps=1/${interval},scale='min(${opt.width},iw)':-2`, "-q:v", "4", "-f", "image2pipe", "-c:v", "mjpeg", "-"], { maxBuffer: 1 << 30, encoding: "buffer" });
  const frames = [];
  for (let s = -1, i = 0; i <= stdout.length - 3; i++) {
    if (stdout[i] === 0xff && stdout[i + 1] === 0xd8 && stdout[i + 2] === 0xff) { if (s >= 0) frames.push(stdout.subarray(s, i)); s = i; }
  }
  { const s = stdout.lastIndexOf(Buffer.from([0xff, 0xd8, 0xff])); if (s >= 0) frames.push(stdout.subarray(s)); }
  const parts = [];
  for (let i = 0; i < frames.length; i += opt.batch) {
    const grp = frames.slice(i, i + opt.batch);
    const content = [{ type: "text", text: `次の画像は動画から ${interval} 秒間隔で抜いた連続フレームです。時刻は ${grp.map((_, k) => fmt((i + k) * interval)).join(", ")} です。映っているもの・人物の動き・場面の変化・画面内の文字を、日本語で時刻つきの箇条書きにしてください。推測は避け、見えるものだけを書いてください。` }];
    for (const f of grp) {
      const b64 = f.toString("base64");
      content.push({ type: "image_url", image_url: { url: `data:image/jpeg;base64,${b64}` } });
    }
    console.log(`  映像 ${Math.min(i + opt.batch, frames.length)}/${frames.length} フレーム`);
    parts.push(await chat(content));
  }
  const summary = await chat(`次は動画の場面ごとの説明です。動画全体の内容を日本語で 3〜6 文に要約してください。\n\n${parts.join("\n")}`, 800);
  return `<!-- 🤖 AI生成 -->\n# ${path.basename(file)} — 映像の説明\n\n- 長さ: ${fmt(info.duration)} / フレーム間隔: ${interval} 秒 / ${frames.length} フレーム\n\n## 要約\n\n${summary}\n\n## 場面ごとの説明\n\n${parts.join("\n\n")}\n`;
}

async function describeAudio(file, info, tmp) {
  if (!opt.whisperModel) throw new Error("WHISPER_MODEL(ggml モデルのパス)が未設定です");
  const wav = path.join(tmp, "audio.wav");
  await run("ffmpeg", ["-v", "error", "-i", file, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav], { maxBuffer: 1 << 24 });
  console.log("  音声 文字起こし中…");
  const { stdout } = await run(opt.whisperBin, ["-m", opt.whisperModel, "-f", wav, "-l", opt.lang, "-np"], { maxBuffer: 1 << 28 });
  // 行形式: [00:00:00.000 --> 00:00:05.000]  text
  const lines = stdout.split(/\r?\n/).map((l) => l.match(/^\[(\d\d:\d\d:\d\d)\.\d+ --> [\d:.]+]\s*(.*)$/)).filter(Boolean).map((m) => `[${m[1]}] ${m[2].trim()}`).filter((l) => !/^\[[\d:]+]\s*(\[.*]|\(.*\))?$/.test(l));
  if (!lines.length) return `<!-- 🤖 AI生成 -->\n# ${path.basename(file)} — 音声の説明\n\n発話は検出されませんでした。\n`;
  const transcript = lines.join("\n");
  console.log("  音声 要約中…");
  // 長い書き起こしは分割して要約 → 統合
  const chunks = [];
  for (let i = 0, cur = ""; i <= lines.length; i++) {
    if (i === lines.length || cur.length + lines[i].length > 6000) { if (cur) chunks.push(cur); cur = ""; }
    if (i < lines.length) cur += lines[i] + "\n";
  }
  const partial = [];
  for (const c of chunks) partial.push(await chat(`次は動画の音声の文字起こし(時刻つき)です。話の内容・話題の流れ・話者や状況の推測できる点を、日本語で時刻つきの箇条書きにまとめてください。聞き取りの誤りらしい箇所は断定しないでください。\n\n${c}`));
  const summary = await chat(`次は動画の音声の内容メモです。音声全体の内容を日本語で 3〜6 文に要約してください。\n\n${partial.join("\n")}`, 800);
  return `<!-- 🤖 AI生成 -->\n# ${path.basename(file)} — 音声の説明\n\n- 長さ: ${fmt(info.duration)} / 言語: ${opt.lang}\n\n## 要約\n\n${summary}\n\n## 内容(時刻順)\n\n${partial.join("\n\n")}\n\n## 文字起こし\n\n\`\`\`\n${transcript}\n\`\`\`\n`;
}

async function main() {
  const targets = [];
  for (const p of files) targets.push(...await collect(p));
  if (!targets.length) { console.error("動画が見つかりません"); process.exit(1); }
  let failed = 0;
  for (const file of targets) {
    const base = file.slice(0, file.length - path.extname(file).length);
    console.log(file);
    const tmp = await fs.mkdtemp(path.join(os.tmpdir(), "describe-"));
    try {
      const info = await probe(file);
      for (const [kind, ext, ok, fn] of [["v", ".v.md", info.hasVideo, describeVideo], ["a", ".a.md", info.hasAudio, describeAudio]]) {
        if (opt.only && opt.only !== kind) continue;
        if (!ok) { console.log(`  ${kind === "v" ? "映像" : "音声"}トラックなし → スキップ`); continue; }
        if (!opt.force && await exists(base + ext)) { console.log(`  ${base + ext} は既存 → スキップ(--force で上書き)`); continue; }
        try { await fs.writeFile(base + ext, await fn(file, info, tmp)); console.log(`  → ${base + ext}`); }
        catch (e) { failed++; console.error(`  ✗ ${ext}: ${e.message}`); }
      }
    } catch (e) { failed++; console.error(`  ✗ ${e.message}`); }
    finally { await fs.rm(tmp, { recursive: true, force: true }); }
  }
  process.exit(failed ? 1 : 0);
}
main();
