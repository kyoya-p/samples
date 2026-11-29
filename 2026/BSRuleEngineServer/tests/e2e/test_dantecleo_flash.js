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

  // 現在の選択肢一覧を確認
  const flashGroups = await page.evaluate(() => {
    return current.groups.map(g => ({
      category: g.category,
      card_no: g.card_no,
      target_instance_id: g.target_instance_id,
      options: g.options.map(o => ({
        index: o.index,
        detail: o.detail
      }))
    }));
  });

  console.log('Action Groups in current flash timing:', JSON.stringify(flashGroups, null, 2));

  // ダンテクレオのフラッシュ効果グループを検索
  const dantecleoGroup = flashGroups.find(g => g.category.includes('真界放') || g.category.includes('ダンテクレオ'));
  if (!dantecleoGroup) {
    console.error('❌ Dantecleo flash action group NOT FOUND!');
    await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/dantecleo_flash_missing.png', fullPage: true });
    await browser.close();
    process.exit(1);
  }

  console.log('✅ Found Dantecleo flash group:', dantecleoGroup);

  // 画面スクリーンショット
  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/dantecleo_flash_available.png', fullPage: true });

  // 1番目の回復オプション（例: #2パッファー回復）を実行
  const targetOpt = dantecleoGroup.options[0];
  console.log(`Executing option ${targetOpt.index}: ${targetOpt.detail}...`);

  await page.evaluate((actIdx) => {
    return fetch(`/api/step?sid=playmat2&act=${actIdx}`).then(r => r.json());
  }, targetOpt.index);

  await page.waitForTimeout(1000);

  // 実行後の盤面を確認
  const afterState = await page.evaluate(() => {
    return {
      turn: current.turn,
      step: current.step,
      phase: current.phase,
      field: current.player.field.map(c => ({
        name: c.name,
        seq: c.seq,
        lv: c.lv,
        cores: c.cores,
        exhausted: c.exhausted
      })),
      historyLast: current.history?.[current.history.length - 1]
    };
  });

  console.log('After flash effect execution:', JSON.stringify(afterState, null, 2));

  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/dantecleo_flash_executed.png', fullPage: true });

  await browser.close();
  console.log('Test completed successfully.');
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
