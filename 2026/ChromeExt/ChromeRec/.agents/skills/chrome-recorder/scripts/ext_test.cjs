// 🤖 AI: ChromeRec (旧 ChromeRecorder) 拡張の動作確認 (Playwright)。2026-12-04 書き直し版 (2026-12-01 の録画ページ) 向けに更新
// 使い方: node ext_test.cjs <ブラウザ exe> <拡張ディレクトリ> <出力ディレクトリ> <FAKE|MANUAL>
//   playwright-core は PW_CORE (パス) または通常の require で解決。ROUNDS (既定 2) 回、ページを再読み込みして録画
//   各回: ⏺ → 4 秒 → ⏺ (分割) → 4 秒 → ■。最後に「停止処理中の例外で保存中のまま残らないこと」を確認
//   Windows で Temp の ACL が壊れている環境では TEMP/TMP を別ディレクトリにして実行 (browser.close が戻らない)
const { chromium } = require(process.env.PW_CORE || "playwright-core");
const fs = require("fs"), path = require("path");
const [exe, src, outDir, sel] = process.argv.slice(2);
const prof = process.env.PW_PROFILE || path.join(require("os").tmpdir(), "chrome-recorder-test-" + path.basename(exe, ".exe"));
const rounds = Number(process.env.ROUNDS || 2);

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  // 自動再生制限を外すフラグは付けない (本番との差になるため)。試験音はボタンのクリックで鳴らす
  const ctx = await chromium.launchPersistentContext(prof, {
    executablePath: exe, headless: false,
    args: [`--disable-extensions-except=${src}`, `--load-extension=${src}`, ...(sel === "FAKE" ? ["--use-fake-ui-for-media-stream"] : [])],
  });
  let ok = true;
  const check = (cond, msg) => { console.log(`${cond ? "OK " : "NG "} ${msg}`); if (!cond) ok = false; };
  try {
    let sw = ctx.serviceWorkers()[0];
    if (!sw) sw = await ctx.waitForEvent("serviceworker", { timeout: 10000 }).catch(() => null);
    if (!sw) { console.log("EXT_NOT_LOADED"); process.exitCode = 1; return; }
    const id = new URL(sw.url()).host;
    console.log("ext id", id);

    // 試験音のタブ: 440Hz、音量 0.02 (実スピーカーに出るため小さく)
    const tone = await ctx.newPage();
    await tone.setContent(`<button id="b">tone</button><script>
      b.onclick = () => { const c = new AudioContext(), o = c.createOscillator(), g = c.createGain(); g.gain.value = 0.02; o.frequency.value = 440; o.connect(g).connect(c.destination); o.start(); b.textContent = c.state; };
    </script>`);
    await tone.click("#b");
    console.log("tone", await tone.textContent("#b"));

    const p = await ctx.newPage();
    // フォルダ選択ダイアログは自動操作できないため、OPFS のルートを返す (呼び出し回数を数える)
    let picks = 0;
    await p.exposeFunction("__picked", () => ++picks);
    await p.addInitScript(() => { window.showDirectoryPicker = async () => { await window.__picked(); return navigator.storage.getDirectory(); }; });
    const logText = () => p.textContent("#log");
    const waitLog = (re, timeout = 15000) => p.waitForFunction((s) => new RegExp(s).test(document.getElementById("log").textContent), re.source, { timeout });
    const st = () => p.evaluate(() => state); // recorder.js のグローバル let
    const saved = [];

    for (let r = 1; r <= rounds; r++) {
      await p.goto(`chrome-extension://${id}/recorder.html`);
      console.log(`--- round ${r} 保存フォルダ表示: ${await p.textContent("#dir")}`);
      const before = picks;
      await p.click("#start");
      if (sel === "MANUAL") console.log("共有ダイアログで画面を選んでください (90 秒)");
      await waitLog(/保存先:|保存を許可|エラー/, sel === "MANUAL" ? 90000 : 15000);
      check(await st() === "recording", `round ${r}: 録画中 (state=${await st()})`);
      // 🤖 AI: 2026-12-18 開始に 5 秒以上かかるとクリックの効力 (transient activation) が切れ、保存フォルダの選択・許可を出せずに
      // 「📁 保存を許可」待ち (メモリ録画) になる (PC の負荷が高いとき・画面が静止していて最初のフレームが遅いとき)。その場合は ⏺ を 1 回押して許可してから進む
      if (await p.evaluate(() => !!sess?.pending)) { console.log(`  round ${r}: 保存の許可待ちになったため ⏺ (保存を許可) を押す`); await p.click("#start"); await waitLog(/保存先:/, 15000); }
      if (r > 1) check(picks === before, `round ${r}: フォルダ選択なし (記憶したフォルダを使用)`);
      await p.waitForTimeout(4000);
      await p.click("#start"); // 分割
      await waitLog(/分割:/, 10000).catch(() => {});
      await p.waitForTimeout(4000);
      await p.click("#stop");
      await p.waitForFunction(() => state === "idle", null, { timeout: 15000 }).catch(() => {});
      const t = await logText();
      console.log(t);
      const names = [...t.matchAll(/保存完了: (\S+)/g)].map((m) => m[1]);
      check(names.length === 2, `round ${r}: 分割で 2 ファイル (${names.join(", ")})`);
      check(!/エラー/.test(t), `round ${r}: ログにエラーなし`);
      saved.push(...names);
    }

    // 停止処理中の例外: 保存中のまま残らず idle に戻り、⏺ が押せること
    await p.click("#start");
    await waitLog(/保存先:|保存を許可/, 15000);
    await p.evaluate(() => { rec.stop = async () => { throw new Error("試験: 停止中の例外"); }; });
    await p.click("#stop");
    await p.waitForFunction(() => state !== "stopping", null, { timeout: 5000 }).catch(() => {});
    check(await st() === "idle", `停止中の例外後: state=${await st()}`);
    check(!(await p.isDisabled("#start")) && await p.isDisabled("#stop"), "停止中の例外後: ⏺ 有効・■ 無効");
    check(/エラー: 停止: Error: 試験: 停止中の例外/.test(await logText()), "停止中の例外がログに出る");

    // OPFS から読み出してディスクへ
    for (const name of saved) {
      const b64 = await p.evaluate(async (n) => {
        const d = await navigator.storage.getDirectory();
        const u = new Uint8Array(await (await (await d.getFileHandle(n)).getFile()).arrayBuffer()); let s = "";
        for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000));
        return btoa(s);
      }, name);
      const o = path.join(outDir, name);
      fs.writeFileSync(o, Buffer.from(b64, "base64")); console.log("saved", o, fs.statSync(o).size);
    }
  } finally { await ctx.close(); }
  console.log(ok ? "ALL OK" : "FAILED");
  if (!ok) process.exitCode = 1;
})().catch((e) => { console.error("ERR", e.message); process.exit(1); });
