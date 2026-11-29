import { chromium } from 'playwright-core';

async function main() {
  const browser = await chromium.launch({
    headless: true,
    executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'
  });
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1
  });
  const page = await context.newPage();

  page.on('console', msg => console.log('PAGE LOG:', msg.text()));
  page.on('pageerror', err => console.log('PAGE ERROR:', err.message));

  console.log('1. Navigating to http://localhost:8090/playmat2?room=playmat2 ...');
  await page.goto('http://localhost:8090/playmat2?room=playmat2');
  await page.waitForSelector('#p1-field-grid .mat-card', { timeout: 10000 });
  await page.waitForTimeout(600);

  // 1. 手札の「深巣ダンテクレオ」をクリックして仮召喚を開始
  console.log('2. Starting pending summon for 深巣ダンテクレオ...');
  await page.evaluate(() => {
    const p = current.player;
    const dantecleo = p.hand.find(h => h.name.includes("ダンテクレオ"));
    startPendingSummon(dantecleo);
  });
  await page.waitForTimeout(600);
  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/summon_step0_start.png', fullPage: true });

  // 2. コスト支払い (Step 1):
  // ユーザーの指示: 「paffa-kara から1コアを使って」
  // #1 水泡群域 から 1個 (normal)
  // #2 パッファー から 1個 (normal) -> これがパッファーから1コア！
  // #5 パッファー から 1個 (normal)
  console.log('3. Allocating payment cores (Step 1): 水泡群域 1, #2パッファー 1, #5パッファー 1 ...');
  await page.evaluate(() => {
    handlePendingSummonCardDonorClick('fc_26RSD03-011_1', 'normal');
    handlePendingSummonCardDonorClick('fc_26RSD03-002_2', 'normal');
    handlePendingSummonCardDonorClick('fc_26RSD03-002_5', 'normal');
  });
  await page.waitForTimeout(600);
  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/summon_step1_cost_paid.png', fullPage: true });

  // 3. Step 2 (配置コア選択) へ進む
  console.log('4. Moving to Step 2 (配置コア選択)...');
  await page.evaluate(() => {
    setPendingStep(2);
  });
  await page.waitForTimeout(300);

  // #1 水泡群域 のソウルコアをクリックして維持コアに配置
  console.log('5. Allocating maintenance core from 水泡群域 (soul core)...');
  await page.evaluate(() => {
    handlePendingSummonCardDonorClick('fc_26RSD03-011_1', 'soul');
  });
  await page.waitForTimeout(600);
  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/summon_step2_core_placed.png', fullPage: true });

  // 4. 召喚確定ボタンの状態を確認してクリック
  const confirmBtnStatus = await page.evaluate(() => {
    const btn = document.getElementById('btn-pending-confirm');
    return {
      disabled: btn ? btn.disabled : true,
      text: btn ? btn.innerText.trim() : '',
      isBothComplete: isPendingBothComplete(),
      matchedOpt: getPendingMatchedOption()
    };
  });
  console.log('Confirm button status:', JSON.stringify(confirmBtnStatus, null, 2));

  console.log('6. Clicking 召喚確定 button...');
  await page.evaluate(() => {
    const btn = document.getElementById('btn-pending-confirm');
    if (btn && !btn.disabled) {
      btn.click();
    } else {
      confirmPendingSummon();
    }
  });

  // 召喚処理の完了を待機 (アニメーション/SSE反映)
  await page.waitForTimeout(2000);

  // 召喚完了後の状態をチェック
  const afterState = await page.evaluate(() => {
    const p = current.player;
    return {
      fieldCount: p.field.length,
      fieldCards: p.field.map(c => ({
        name: c.name,
        seq: c.seq,
        cores: c.cores,
        lv: c.lv,
        bp: c.bp
      })),
      trashCores: p.trash_cores,
      reserve: p.reserve,
      handCount: p.hand.length
    };
  });
  console.log('After summon state:', JSON.stringify(afterState, null, 2));

  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/summon_step3_confirmed.png', fullPage: true });

  await browser.close();
  console.log('GUI summon execution completed successfully.');
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
