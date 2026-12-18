// 🤖 AI: ChromeRec (旧 ChromeRecorder) の録画内容の検証 (Playwright + ffmpeg)。2026-12-04 作成
// 使い方: node content_test.cjs <ブラウザ exe> <拡張ディレクトリ> <出力ディレクトリ>
//   録画ページ内で合成の画面 (320x180 canvas) と音 (440Hz、スピーカーには出さない) を作り addSource() で一覧へ入れる。
//   映像: 上部 16 ブロック = 経過時間 (10ms 単位、16bit の白黒)、中央の白い四角 = 音が鳴っている間
//   A: 連続音で手動録画 → 分割 → 停止。つなぎ目の映像の時刻・音声の途切れを確認
//   B: 自動開始。A の音を止めた直後に待機 → 無音 15 秒 (即時に録画が始まらないこと) → 音 ON → 検知で録画開始 → 6 秒後に音 OFF → 2 秒後に停止。
//      ファイルの先頭が音 ON より前 (待機中のバッファ = キュー) から始まり、音 ON の位置が映像・音声で一致することを確認
//   C: 音が鳴っている最中に待機 → 1 秒続いてから検知、ファイル先頭 = 待機開始 (取れる最も古い位置) であることを確認
//   PW_CORE / PW_PROFILE / TEMP は ext_test.cjs と同じ
const { chromium } = require(process.env.PW_CORE || "playwright-core");
const fs = require("fs"), path = require("path"), { execFileSync, spawnSync } = require("child_process");
const [exe, src, outDir] = process.argv.slice(2);
const prof = process.env.PW_PROFILE || path.join(require("os").tmpdir(), "chrome-recorder-content-" + Date.now());
const W = 320, H = 180;
let ok = true;
const check = (cond, msg) => { console.log(`${cond ? "OK " : "NG "} ${msg}`); if (!cond) ok = false; };

// ---------- 解析 ----------
function analyze(file) {
  const fr = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-select_streams", "v", "-show_entries", "frame=pts_time", "-of", "json", file])).frames.map((f) => Number(f.pts_time));
  const raw = execFileSync("ffmpeg", ["-v", "error", "-i", file, "-map", "0:v", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-"], { maxBuffer: 1 << 30 });
  const n = Math.floor(raw.length / (W * H));
  const frames = [];
  for (let k = 0; k < n; k++) {
    const o = k * W * H; let v = 0;
    for (let i = 0; i < 16; i++) v = v * 2 + (raw[o + 20 * W + i * 20 + 10] > 128 ? 1 : 0);
    frames.push({ pts: fr[k], tc: v * 10, box: raw[o + 120 * W + 160] > 128 });
  }
  const errs = spawnSync("ffmpeg", ["-v", "error", "-i", file, "-f", "null", "-"], { encoding: "utf8" }).stderr;
  const se = spawnSync("ffmpeg", ["-i", file, "-map", "0:a", "-af", "silencedetect=noise=-40dB:d=0.05", "-f", "null", "-"], { encoding: "utf8" }).stderr;
  const silences = [...se.matchAll(/silence_start: ([\d.]+)[\s\S]*?(?:silence_end: ([\d.]+)|$)/g)].map((m) => ({ s: Number(m[1]), e: m[2] ? Number(m[2]) : null }));
  const adur = Number((se.match(/time=(\d+):(\d+):([\d.]+)/g) || []).pop()?.replace(/time=(\d+):(\d+):([\d.]+)/, (_, h, m, s) => String(h * 3600 + m * 60 + Number(s))) || NaN);
  const gaps = frames.slice(1).map((f, i) => f.tc - frames[i].tc);
  return { frames, silences, adur, errs: errs.trim(), maxGap: Math.max(...gaps), back: gaps.filter((g) => g < 0).length };
}
const fmt = (x) => (typeof x === "number" ? x.toFixed(3) : x);

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  const ctx = await chromium.launchPersistentContext(prof, {
    executablePath: exe, headless: false,
    args: [`--disable-extensions-except=${src}`, `--load-extension=${src}`],
  });
  try {
    let sw = ctx.serviceWorkers()[0] || await ctx.waitForEvent("serviceworker", { timeout: 10000 }).catch(() => null);
    if (!sw) { console.log("EXT_NOT_LOADED"); process.exitCode = 1; return; }
    const id = new URL(sw.url()).host;
    const p = await ctx.newPage();
    await p.addInitScript(() => { window.showDirectoryPicker = async () => navigator.storage.getDirectory(); });
    await p.goto(`chrome-extension://${id}/recorder.html`);
    await p.click("#chdir"); // 保存フォルダ = OPFS ルート (記憶させる)
    await p.waitForFunction(() => /保存フォルダ:/.test(document.getElementById("log").textContent));
    await p.click("main"); // 音声再生の許可 (ユーザー操作)
    // 合成の画面と音
    await p.evaluate(async ({ W, H }) => {
      const c = Object.assign(document.createElement("canvas"), { width: W, height: H }), g = c.getContext("2d");
      const ac = new AudioContext(); await ac.resume();
      const o = ac.createOscillator(), gain = ac.createGain(), dest = ac.createMediaStreamDestination();
      o.frequency.value = 440; gain.gain.value = 0; o.connect(gain).connect(dest); o.start();
      const t0 = performance.now();
      window.__syn = { t0, on: false, onAt: null, set(on) { this.on = on; gain.gain.value = on ? 0.1 : 0; if (on) this.onAt = performance.now() - t0; return performance.now() - t0; }, now: () => performance.now() - t0 };
      const draw = () => {
        const v = Math.floor((performance.now() - t0) / 10) & 0xffff;
        g.fillStyle = "#000"; g.fillRect(0, 0, W, H);
        g.fillStyle = "#fff"; for (let i = 0; i < 16; i++) if ((v >> (15 - i)) & 1) g.fillRect(i * 20, 0, 20, 40);
        if (window.__syn.on) g.fillRect(100, 80, 120, 80);
        if (window.__syn.motion) for (let y = 40; y < H; y += 16) for (const x0 of [0, 220]) for (let x = x0; x < x0 + 100; x += 16) { g.fillStyle = Math.random() < 0.5 ? "#000" : "#fff"; g.fillRect(x, y, 16, 16); } // 画面の動き (左右の乱数ブロック)
      };
      setInterval(draw, 20); draw();
      const stream = new MediaStream([c.captureStream(50).getVideoTracks()[0], dest.stream.getAudioTracks()[0]]);
      addSource(stream, null, "合成"); sourcesChanged();
    }, { W, H });
    await p.fill("#changePct", "100"); // 画面の動きでは開始しない (音だけで判定)
    await p.fill("#soundPct", "25");
    await p.waitForFunction(() => typeof mixer !== "undefined" && mixer, null, { timeout: 10000 });
    const logText = () => p.textContent("#log");
    const waitLog = (re, timeout = 20000) => p.waitForFunction((s) => new RegExp(s).test(document.getElementById("log").textContent), re.source, { timeout });
    const savedNames = async () => [...(await logText()).matchAll(/保存完了: (\S+)/g)].map((m) => m[1]);
    const fetchFile = async (name) => {
      const b64 = await p.evaluate(async (n) => {
        const d = await navigator.storage.getDirectory();
        const u = new Uint8Array(await (await (await d.getFileHandle(n)).getFile()).arrayBuffer()); let s = "";
        for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000));
        return btoa(s);
      }, name);
      const o = path.join(outDir, name); fs.writeFileSync(o, Buffer.from(b64, "base64")); return o;
    };

    // ---------- A: 連続音で手動録画 → 分割 → 停止 ----------
    console.log("=== A: 手動録画 + 分割 (連続音)");
    await p.evaluate(() => __syn.set(true));
    await p.waitForTimeout(1500);
    await p.click("#start"); await waitLog(/保存先:/);
    await p.waitForTimeout(5000);
    await p.click("#start"); await waitLog(/分割:/);
    await p.waitForTimeout(5000);
    await p.click("#stop"); await p.waitForFunction(() => state === "idle", null, { timeout: 15000 });
    await p.evaluate(() => __syn.set(false));
    const aNames = await savedNames();
    check(aNames.length === 2, `A: 2 ファイル (${aNames.join(", ")})`);
    const aRes = [];
    for (const nm of aNames) {
      const r = analyze(await fetchFile(nm)); aRes.push(r);
      const f = r.frames;
      console.log(`  ${nm}: 映像 ${f.length} フレーム tc ${f[0].tc}→${f.at(-1).tc} ms (pts ${fmt(f[0].pts)}→${fmt(f.at(-1).pts)})、最大間隔 ${r.maxGap} ms、逆行 ${r.back}、音声 ${fmt(r.adur)} 秒、無音区間 ${JSON.stringify(r.silences)}、ffmpeg ${r.errs || "エラーなし"}`);
      check(r.back === 0 && r.maxGap <= 300, `A: ${nm} 映像の時刻が単調・欠落なし (最大間隔 ${r.maxGap} ms)`);
      check(r.silences.every((s) => s.s < 0.05 && s.e !== null && s.e < 0.1), `A: ${nm} 音声の途切れなし (先頭 0.1 秒以内を除く)`);
      check(Math.abs(r.adur - (f.at(-1).pts - f[0].pts)) < 0.3, `A: ${nm} 音声 ${fmt(r.adur)} 秒 ≒ 映像 ${fmt(f.at(-1).pts - f[0].pts)} 秒`);
    }
    if (aRes.length === 2) {
      // 🤖 AI: 2026-12-18 分割は前ファイル末尾の約 10 秒を次ファイルの先頭に重複させる (2026-12-10 実装) ため、
      // 2 ファイル目の先頭は 1 ファイル目の末尾より前 (重複 = 0〜12.5 秒、1 ファイル目の先頭より前には戻らない)。以前の「0〜200ms 後」の確認は重複なしの頃のもの
      const d = aRes[0].frames.at(-1).tc - aRes[1].frames[0].tc;
      check(d >= 0 && d <= 12500 && aRes[1].frames[0].tc >= aRes[0].frames[0].tc, `A: つなぎ目の重複 ${d} ms (2 ファイル目の先頭が 1 ファイル目の末尾より前、1 ファイル目の範囲内)`);
    }

    const st = () => p.evaluate(() => state); // recorder.js のグローバル let
    const newNames = async (seen) => (await savedNames()).filter((n) => !seen.includes(n));

    // ---------- B: 自動開始 (待機中のバッファ = キューを含むか) ----------
    // A の音を止めた直後 (30 秒以内) に待機を始める: 待機した瞬間に録画が始まらず、新たな音から検知されること
    console.log("=== B: 自動開始 (音を止めた直後に待機、無音 15 秒 → 音 ON)");
    await p.check("#autoStart"); await waitLog(/自動録画: 待機中/);
    await p.waitForTimeout(15000); // 無音で待機 (バッファが 10 秒以上たまる)
    check(await st() === "armed", `B: 音 ON の直前まで待機中 (state=${await st()})`);
    const tOn = await p.evaluate(() => __syn.set(true));
    await waitLog(/音声検知/, 10000);
    const tDetect = await p.evaluate(() => __syn.now());
    await p.waitForTimeout(6000);
    const tOff = await p.evaluate(() => __syn.set(false));
    await p.waitForTimeout(2000);
    await p.click("#stop"); await p.waitForFunction(() => state === "idle", null, { timeout: 15000 });
    let t = await logText();
    const span = Number((t.match(/音声検知: 先頭 ([\d.]+) 秒分/) || [])[1]);
    const bNames = await newNames(aNames);
    console.log(t.split("\n").slice(-8).join("\n"));
    check(bNames.length === 1, `B: 1 ファイル (${bNames.join(", ")})`);
    if (bNames.length) {
      const r = analyze(await fetchFile(bNames[0])), f = r.frames;
      const first = f[0], boxOn = f.find((x) => x.box), boxOff = boxOn && f.find((x) => x.pts > boxOn.pts && !x.box);
      const aOn = r.silences[0]?.e, aOff = r.silences[1]?.s;
      console.log(`  ${bNames[0]}: 映像 ${f.length} フレーム tc ${first.tc}→${f.at(-1).tc} ms、最大間隔 ${r.maxGap} ms、逆行 ${r.back}、音声 ${fmt(r.adur)} 秒、ffmpeg ${r.errs || "エラーなし"}`);
      console.log(`  音 ON ${fmt(tOn)} ms / 検知 ${fmt(tDetect)} ms (ログ: 先頭 ${span} 秒分) / 音 OFF ${fmt(tOff)} ms`);
      console.log(`  先頭フレーム tc ${first.tc} ms → 音 ON までのキュー ${fmt((tOn - first.tc) / 1000)} 秒`);
      console.log(`  ファイル内: 四角 ON ${fmt(boxOn?.pts)} 秒 (tc ${boxOn?.tc}) / 音声 ON ${fmt(aOn)} 秒、四角 OFF ${fmt(boxOff?.pts)} 秒 / 音声 OFF ${fmt(aOff)} 秒`);
      check(r.back === 0 && r.maxGap <= 300, `B: 映像の時刻が単調・欠落なし (最大間隔 ${r.maxGap} ms)`);
      check((tOn - first.tc) / 1000 >= 8, `B: ファイル先頭が音 ON の ${fmt((tOn - first.tc) / 1000)} 秒前 (キューを含む、8 秒以上)`);
      check(span > 0 && Math.abs((tDetect - first.tc) / 1000 - span) < 1.5, `B: 先頭〜検知 ${fmt((tDetect - first.tc) / 1000)} 秒 ≒ ログの先頭 ${span} 秒分`);
      check(boxOn && Math.abs(boxOn.pts - first.pts - (tOn - first.tc) / 1000) < 0.2, `B: 四角 ON のファイル位置 ${fmt(boxOn?.pts - first.pts)} 秒 ≒ 音 ON の時刻 ${fmt((tOn - first.tc) / 1000)} 秒`);
      check(aOn !== undefined && boxOn && Math.abs(aOn - boxOn.pts) < 0.2, `B: 音声 ON ${fmt(aOn)} 秒 と 四角 ON ${fmt(boxOn?.pts)} 秒 の差 ${fmt(aOn - boxOn?.pts)} 秒 (0.2 秒未満)`);
      check(aOff !== undefined && boxOff && Math.abs(aOff - boxOff.pts) < 0.2, `B: 音声 OFF ${fmt(aOff)} 秒 と 四角 OFF ${fmt(boxOff?.pts)} 秒 の差 ${fmt(aOff - boxOff?.pts)} 秒`);
      check(Math.abs(r.adur - (f.at(-1).pts - first.pts)) < 0.3, `B: 音声 ${fmt(r.adur)} 秒 ≒ 映像 ${fmt(f.at(-1).pts - first.pts)} 秒`);
    }

    // ---------- C: 音が鳴っている最中に待機を始める ----------
    // 変化は待機前から続いているため、取れる最も古い位置 = 待機開始から録画され、検知は待機後 1 秒続いてから
    console.log("=== C: 自動開始 (音が鳴っている最中に待機)");
    await p.evaluate(() => __syn.set(true));
    await p.waitForTimeout(2000);
    const tArm = await p.evaluate(() => __syn.now());
    await p.check("#autoStart");
    await p.waitForFunction(() => state === "recording", null, { timeout: 10000, polling: 10 }).catch(() => {});
    const tDetC = await p.evaluate(() => __syn.now());
    await p.waitForTimeout(4000);
    await p.evaluate(() => __syn.set(false));
    await p.waitForTimeout(1000);
    await p.click("#stop"); await p.waitForFunction(() => state === "idle", null, { timeout: 15000 });
    t = await logText();
    console.log(t.split("\n").slice(-7).join("\n"));
    const cNames = await newNames([...aNames, ...bNames]);
    check(cNames.length === 1, `C: 1 ファイル (${cNames.join(", ")})`);
    check((tDetC - tArm) / 1000 >= 0.9, `C: 待機開始から検知まで ${fmt((tDetC - tArm) / 1000)} 秒 (即時ではなく 1 秒続いてから)`);
    if (cNames.length) {
      const r = analyze(await fetchFile(cNames[0])), f = r.frames;
      console.log(`  ${cNames[0]}: 映像 ${f.length} フレーム tc ${f[0].tc}→${f.at(-1).tc} ms、最大間隔 ${r.maxGap} ms、音声 ${fmt(r.adur)} 秒、無音区間 ${JSON.stringify(r.silences)}、待機開始 ${fmt(tArm)} ms`);
      check(f[0].tc >= tArm - 100 && f[0].tc <= tArm + 700, `C: ファイル先頭 tc ${f[0].tc} ms ≒ 待機開始 ${fmt(tArm)} ms (待機開始からのキューを含む)`);
      check(r.silences.length >= 1 && r.silences[0].s > 1, `C: 先頭から音あり (最初の無音 ${fmt(r.silences[0]?.s)} 秒 = 音 OFF 後)`);
      check(r.back === 0 && r.maxGap <= 300, `C: 映像の時刻が単調・欠落なし (最大間隔 ${r.maxGap} ms)`);
    }

    // ---------- D: 音声 → 画面の動きへ引き継いでも 1 本のカウントで開始 (どちらかがしきい値を超えてからカウント) ----------
    // 音 ON (0 秒) → 動き ON (0.3 秒) → 音 OFF (0.6 秒)。音声だけ・動きだけでは 1 秒続かないが、合わせて 1 秒で開始すること
    console.log("=== D: 音声 + 画面の動きの合算カウント");
    // 🤖 AI: 2026-12-18 しきい値 12% → 18%。時刻ブロックだけでも桁上がりの瞬間に 12.5〜13.9% になる (40 秒の計測で変更前のコード 1 回・変更後 3 回、平均は 5%) ため、
    // 12% では音より先に「画面の動き」でカウントが始まり、きっかけが「画面の動き」になって不合格になることがあった。動き (乱数ブロック) は 24% 以上
    await p.fill("#changePct", "18");
    await p.waitForFunction(() => runActive === 0, null, { timeout: 10000 });
    await p.check("#autoStart"); await waitLog(/自動録画: 待機中/);
    await p.waitForTimeout(12000);
    const idleDisp = await p.evaluate(() => ({ s: curSound.textContent, c: curChange.textContent, n: count.textContent }));
    console.log(`  待機中の表示: 音声 ${idleDisp.s} / 画面 ${idleDisp.c} / ${idleDisp.n}`);
    check(/待機中/.test(idleDisp.n) && /%$/.test(idleDisp.s) && /%$/.test(idleDisp.c), "D: 待機中に音声・画面のレベルとカウント状態を表示");
    const seen = await savedNames();
    const tOnD = await p.evaluate(() => __syn.set(true));
    await p.waitForTimeout(200);
    const sDisp = await p.evaluate(() => ({ s: curSound.textContent, over: curSound.classList.contains("over"), n: count.textContent }));
    await p.waitForTimeout(100);
    await p.evaluate(() => { __syn.motion = true; });
    await p.waitForTimeout(300);
    await p.evaluate(() => __syn.set(false));
    await p.waitForTimeout(150);
    const mDisp = await p.evaluate(() => ({ s: curSound.textContent, c: curChange.textContent, over: curChange.classList.contains("over"), n: count.textContent, st: state }));
    console.log(`  音 ON 0.2 秒後: 音声 ${sDisp.s} (太字 ${sDisp.over}) / ${sDisp.n}`);
    console.log(`  音 OFF 後 (動きのみ): 音声 ${mDisp.s} / 画面 ${mDisp.c} (太字 ${mDisp.over}) / ${mDisp.n} / state=${mDisp.st}`);
    check(sDisp.over && /開始まで .* \(音声から\)/.test(sDisp.n), "D: 音 ON で音声が太字、「開始まで … (音声から)」");
    check(mDisp.over && /開始まで .* \(音声から\)/.test(mDisp.n) && mDisp.st === "armed", "D: 音 OFF 後も動きでカウント継続 (きっかけは音声のまま)");
    await p.waitForFunction(() => state === "recording", null, { timeout: 5000, polling: 10 }).catch(() => {});
    const tDetD = await p.evaluate(() => __syn.now());
    check((tDetD - tOnD) / 1000 >= 0.9 && (tDetD - tOnD) / 1000 < 1.3, `D: 音 ON から ${fmt((tDetD - tOnD) / 1000)} 秒で開始 (合算 1 秒。動きだけなら 1.3 秒以降)`);
    await p.waitForTimeout(2000);
    const recDisp = await p.evaluate(() => count.textContent);
    await p.evaluate(() => { __syn.motion = false; });
    for (let i = 0; i < 6; i++) { // 静止後の推移
      await p.waitForTimeout(500);
      console.log("   ", JSON.stringify(await p.evaluate(() => ({ t: (__syn.now() / 1000).toFixed(1), lv: curSound.textContent, change: (change * 100).toFixed(1), quiet: sess?.quiet, n: count.textContent }))));
    }
    const quietDisp = await p.evaluate(() => count.textContent);
    console.log(`  録画中の表示: ${recDisp} → 静止 3 秒後: ${quietDisp}`);
    check(/無音・静止 0 \/ 30 秒/.test(recDisp) && /無音・静止 [23] \/ 30 秒/.test(quietDisp), "D: 録画中は無音・静止のカウントを表示");
    await p.click("#stop"); await p.waitForFunction(() => state === "idle", null, { timeout: 15000 });
    t = await logText();
    console.log(t.split("\n").slice(-7).join("\n"));
    check(/音声検知: 先頭/.test(t.split("\n").slice(-7).join("\n")), "D: ログ「音声検知: 先頭 … 秒分」");
    const dNames = await newNames(seen);
    check(dNames.length === 1, `D: 1 ファイル (${dNames.join(", ")})`);
    if (dNames.length) {
      const r = analyze(await fetchFile(dNames[0])), f = r.frames;
      console.log(`  ${dNames[0]}: 映像 ${f.length} フレーム tc ${f[0].tc}→${f.at(-1).tc} ms、音 ON ${fmt(tOnD)} ms、最大間隔 ${r.maxGap} ms`);
      check((tOnD - f[0].tc) / 1000 >= 8, `D: ファイル先頭が音 ON の ${fmt((tOnD - f[0].tc) / 1000)} 秒前 (キューを含む)`);
    }
  } finally { await ctx.close(); }
  console.log(ok ? "ALL OK" : "FAILED");
  if (!ok) process.exitCode = 1;
})().catch((e) => { console.error("ERR", e.stack); process.exit(1); });
