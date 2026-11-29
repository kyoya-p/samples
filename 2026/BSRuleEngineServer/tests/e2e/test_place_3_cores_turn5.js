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

  console.log('Navigating to http://localhost:8090/playmat2 ...');
  await page.goto('http://localhost:8090/playmat2?room=test_dantecleo_place3');
  await page.waitForTimeout(1000);

  // ダンテクレオの選択肢がある盤面を直接テストするため、
  // parsedOptions を持った mock pendingSummon をブラウザ内で検証
  const testSyncResult = await page.evaluate(() => {
    // 20個のオプションを持つグループを模したテスト
    // コスト支払い3個、配置コア1個・2個・3個のオプションを用意
    const sampleOptions = [
      {
        index: 37,
        detail: "コスト🔷🔷🔷, 配置コア🔷 ⚠️#2 パッファー消滅, (支払:#2 パッファー:🔷🔷🔷, 配置:#1 水泡群域:🔷)"
      },
      {
        index: 52,
        detail: "コスト🔷🔷🔶, 配置コア🔷🔷 ⚠️#2 パッファー消滅, (支払:#1 水泡群域:🔶, #2 パッファー:🔷🔷, 配置:#1 水泡群域:🔷, #2 パッファー:🔷)"
      },
      {
        index: 55,
        detail: "コスト🔷🔷🔷, 配置コア🔷🔷🔶 ⚠️#2 パッファー・#5 パッファー消滅, (支払:#2 パッファー:🔷🔷, #5 パッファー:🔷, 配置:#1 水泡群域:🔷🔶, #2 パッファー:🔷)"
      }
    ];

    const parsedOptions = sampleOptions.map(o => parseSummonOption(o));

    pendingSummon = {
      card: { name: "深巣ダンテクレオ", cost: 6, card_no: "26RSD03-X02" },
      group: { category: "🎴【召喚】 深巣ダンテクレオ", options: sampleOptions },
      parsedOptions,
      requiredPayCost: 3,
      // コスト支払いは #2 パッファー 2個, #5 パッファー 1個
      allocatedPayDonors: [
        { sourceId: "fc_26RSD03-002_2", sourceSeq: 2, sourceName: "#2 パッファー", coreType: "normal" },
        { sourceId: "fc_26RSD03-002_2", sourceSeq: 2, sourceName: "#2 パッファー", coreType: "normal" },
        { sourceId: "fc_26RSD03-002_5", sourceSeq: 5, sourceName: "#5 パッファー", coreType: "normal" }
      ],
      requiredPlaceCores: 1,
      // 配置コアに 3個 (#1 水泡群域 2個[通常1+ソウル1], #2 パッファー 1個) を割り当て！
      allocatedPlaceDonors: [
        { sourceId: "fc_26RSD03-011_1", sourceSeq: 1, sourceName: "#1 水泡群域", coreType: "normal" },
        { sourceId: "fc_26RSD03-011_1", sourceSeq: 1, sourceName: "#1 水泡群域", coreType: "soul" },
        { sourceId: "fc_26RSD03-002_2", sourceSeq: 2, sourceName: "#2 パッファー", coreType: "normal" }
      ],
      selectedOptionIndex: -1,
      step: 2
    };

    // 同期関数を実行
    syncPendingSummonWithAllocatedPayment();

    const curOpt = getPendingCurrentOption();
    const isBoth = isPendingBothComplete();

    return {
      selectedOptionIndex: pendingSummon.selectedOptionIndex,
      matchedOptIndex: curOpt ? curOpt.index : null,
      matchedOptDetail: curOpt ? curOpt.detail : null,
      matchedPlacementTotal: curOpt ? curOpt.placement.total : null,
      isBothComplete: isBoth
    };
  });

  console.log('Sync result with 3 placement cores:', JSON.stringify(testSyncResult, null, 2));

  if (testSyncResult.matchedPlacementTotal !== 3) {
    console.error('❌ FAILED: Matched placement total is not 3! Got:', testSyncResult.matchedPlacementTotal);
    await browser.close();
    process.exit(1);
  }

  if (testSyncResult.matchedOptIndex !== 55) {
    console.error('❌ FAILED: Expected option 55 (3 cores), but got option:', testSyncResult.matchedOptIndex);
    await browser.close();
    process.exit(1);
  }

  console.log('✅ SUCCESS: Option 55 (3 placement cores) was precisely matched and selected!');
  await browser.close();
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
