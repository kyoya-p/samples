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

  console.log('1. Navigating to http://localhost:8090/playmat2?room=test_place_3 ...');
  await page.goto('http://localhost:8090/playmat2?room=test_place_3');
  await page.waitForTimeout(1000);

  // Turn 1 の手札からスピリット（例: パッファー または ラスヘッド または ストラレイ）を召喚開始
  // リザーブには4個の通常コアがある。コスト支払い1〜3、配置コアを3個指定するテスト
  const testCardResult = await page.evaluate(() => {
    const p = current.player;
    // リザーブのコア数
    const card = p.hand.find(c => c.category === "SPIRIT") || p.hand[0];
    startPendingSummon(card);

    return {
      cardName: card.name,
      cardCost: card.cost,
      reqCost: pendingSummon.requiredPayCost,
      allocPay: pendingSummon.allocatedPayDonors.length
    };
  });
  console.log('Test card started:', testCardResult);

  // Step 2 へ進む
  await page.evaluate(() => {
    setPendingStep(2);
  });
  await page.waitForTimeout(300);

  // 配置コアを3個に設定する (setPendingPlacementByConfig または ➕ ボタン)
  console.log('Setting placement cores to 3...');
  const beforeConfirm = await page.evaluate(() => {
    // 3個配置ボタンまたは setPendingPlacementByConfig(3, 0)
    setPendingPlacementByConfig(3, 0);

    const ps = pendingSummon;
    const curOpt = getPendingCurrentOption();
    return {
      allocPlaceCount: ps.allocatedPlaceDonors.length,
      curOptIndex: curOpt?.index,
      curOptPlacementTotal: curOpt?.placement?.total,
      curOptDetail: curOpt?.detail
    };
  });
  console.log('Before confirm:', beforeConfirm);

  if (beforeConfirm.curOptPlacementTotal !== 3) {
    console.error('❌ Expected curOptPlacementTotal to be 3, but got:', beforeConfirm.curOptPlacementTotal);
    await browser.close();
    process.exit(1);
  }

  // 確定ボタンを押して召喚を実行
  console.log('Confirming summon...');
  await page.evaluate(() => {
    confirmPendingSummon();
  });

  await page.waitForTimeout(1200);

  // 召喚完了後のフィールドカードのコア数を検証
  const afterConfirm = await page.evaluate(() => {
    const p = current.player;
    const summoned = p.field[p.field.length - 1];
    return {
      name: summoned?.name,
      cores: summoned?.cores,
      lv: summoned?.lv
    };
  });
  console.log('After summon on field:', afterConfirm);

  // コア数が3個であることをアサート
  if (!afterConfirm.cores.includes('3')) {
    console.error('❌ Summoned card cores expected to be 3, but got:', afterConfirm.cores);
    await browser.close();
    process.exit(1);
  }

  console.log('✅ Successfully placed 3 cores on summoned card!');
  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/place_3_cores_verified.png', fullPage: true });

  await browser.close();
  console.log('Test passed.');
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
