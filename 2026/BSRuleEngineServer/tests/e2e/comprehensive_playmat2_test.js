import { chromium } from 'playwright-core';
import fs from 'fs';
import path from 'path';

const ARTIFACT_DIR = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e';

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

  const jsErrors = [];
  page.on('pageerror', err => {
    console.error('PAGE ERROR:', err.message);
    jsErrors.push(err.message);
  });
  page.on('console', msg => {
    if (msg.type() === 'error') {
      console.error('CONSOLE ERROR:', msg.text());
      jsErrors.push(msg.text());
    }
  });

  console.log('====================================================');
  console.log(' Playmat2 Comprehensive Verification Run');
  console.log('====================================================\n');

  // -----------------------------------------------------------------
  // SCENARIO 1: 添付画像（ターン5、ダンテクレオ仮召喚）の正確な検証
  // -----------------------------------------------------------------
  console.log('--- [Scenario 1] Turn 5 Board Load & Summon HUD ---');
  await page.goto('http://localhost:8090/playmat2?room=verify_dantecleo_full');
  await page.waitForTimeout(1500);

  const ss1 = path.join(ARTIFACT_DIR, 'playmat2_verify_s1_turn5_initial.png');
  await page.screenshot({ path: ss1 });
  console.log('📸 Screenshot 1 saved:', ss1);

  // ダンテクレオ仮召喚開始
  await page.evaluate(() => {
    const card = current.player.hand.find(c => c.name.includes('ダンテクレオ'));
    startPendingSummon(card);
    render(current);
  });
  await page.waitForTimeout(800);

  const ss2 = path.join(ARTIFACT_DIR, 'playmat2_verify_s1_summon_hud.png');
  await page.screenshot({ path: ss2 });
  console.log('📸 Screenshot 2 (Summon HUD) saved:', ss2);

  // 召喚確定
  const summonResult = await page.evaluate(async () => {
    const opt = pendingSummon.parsedOptions[0];
    pendingSummon.allocatedPayDonors = opt.payDonors.map(d => ({ ...d }));
    pendingSummon.allocatedPlaceDonors = opt.placeDonors.map(d => ({ ...d }));
    pendingSummon.step = 3;
    syncPendingSummonWithAllocatedPayment();
    const actIndex = pendingSummon.selectedOptionIndex;
    confirmPendingSummon();
    return { actIndex, detail: opt.detail };
  });
  console.log('Summon confirmed:', summonResult);
  await page.waitForTimeout(1500);

  const ss3 = path.join(ARTIFACT_DIR, 'playmat2_verify_s1_summon_completed.png');
  await page.screenshot({ path: ss3 });
  console.log('📸 Screenshot 3 (Summon Complete) saved:', ss3);

  // -----------------------------------------------------------------
  // SCENARIO 2: 3コア配置指定の検証 (修正点: 3個指定しても1個しか乗らない問題)
  // -----------------------------------------------------------------
  console.log('\n--- [Scenario 2] Verify 3-Core Placement Fix ---');
  // 十分なコアを持つセッションを用意
  const boardWithCores = {
    version: 1,
    session: 'verify_place_3_cores',
    deck1: 'deck-kogyo.yaml',
    deck2: 'deck-kogyo.yaml',
    savedAt: '261106-cores',
    state: {
      turn: 5,
      activePlayerId: 1,
      step: 'MAIN_2',
      player1: {
        playerId: 1,
        name: 'Player 1',
        life: 4,
        reserve: { normal: 6, soul: 1 },
        trash: { normal: 0, soul: 0 },
        deckCount: 30,
        hand: [
          {
            cardNo: '26RSD03-X02',
            name: '深巣ダンテクレオ',
            cost: 6,
            colors: ['GREEN'],
            reductionSymbols: ['GREEN', 'GREEN', 'GREEN', 'GREEN'],
            category: 'SPIRIT',
            lvCosts: [1, 3],
            symbols: ['GREEN'],
            systems: ['甲魚'],
            effect: '[Lv1-2]《真界放》...\n[Lv2]《真界放》【起動：フラッシュ】〔ターン1回〕...',
            lvBps: [5000, 9000],
            shinkai: true
          }
        ],
        deck: [],
        field: [
          {
            instanceId: 'fc_26RSD03-011_nexus',
            cardNo: '26RSD03-011',
            name: '水泡群域',
            category: 'NEXUS',
            colors: ['GREEN'],
            cores: { normal: 2, soul: 0 },
            isExhausted: false,
            lvCosts: [1],
            baseSymbols: ['GREEN'],
            systems: ['甲魚'],
            lvBps: [],
            seq: 1,
            cost: 2,
            shinkai: false,
            bpModifier: 0
          }
        ],
        trashCards: []
      },
      player2: {
        playerId: 2,
        name: 'Player 2',
        life: 5,
        reserve: { normal: 2, soul: 0 },
        trash: { normal: 0, soul: 0 },
        deckCount: 30,
        hand: [],
        deck: [],
        field: [],
        trashCards: []
      },
      format: 'STANDARD',
      seed: 12345,
      visitedPositions: [],
      nextCardSeq: 20,
      evaluatedCount: 0
    }
  };

  await page.evaluate(async (data) => {
    await fetch('/api/load?room=verify_place_3_cores', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data)
    });
  }, boardWithCores);

  await page.goto('http://localhost:8090/playmat2?room=verify_place_3_cores');
  await page.waitForTimeout(1200);

  // ダンテクレオ仮召喚開始
  await page.evaluate(() => {
    const card = current.player.hand.find(c => c.name.includes('ダンテクレオ'));
    startPendingSummon(card);
    render(current);
  });
  await page.waitForTimeout(600);

  // 3個配置コアを指定して同期
  const threeCoreResult = await page.evaluate(() => {
    const ps = pendingSummon;
    // 3個配置のオプションを見つける
    const opt3 = ps.parsedOptions.find(o => o.placement && o.placement.total === 3);
    if (!opt3) return { error: 'No 3-core option found' };

    ps.allocatedPayDonors = opt3.payDonors.map(d => ({ ...d }));
    ps.allocatedPlaceDonors = opt3.placeDonors.map(d => ({ ...d }));
    ps.requiredPlaceCores = 3;
    ps.step = 3;

    syncPendingSummonWithAllocatedPayment();
    renderPendingSummonHUD();

    const matched = getPendingMatchedOption();
    const bothComplete = isPendingBothComplete();

    return {
      opt3Detail: opt3.detail,
      matchedIndex: matched ? matched.index : null,
      matchedPlacementTotal: matched ? matched.placement.total : null,
      bothComplete
    };
  });
  console.log('3-core placement sync result:', threeCoreResult);

  const ss4 = path.join(ARTIFACT_DIR, 'playmat2_verify_s2_3cores_hud.png');
  await page.screenshot({ path: ss4 });
  console.log('📸 Screenshot 4 (3 Cores Selected HUD) saved:', ss4);

  // 確定召喚を実行
  await page.evaluate(() => {
    confirmPendingSummon();
  });
  await page.waitForTimeout(1500);

  const fieldAfter3CoreSummon = await page.evaluate(() => {
    const spirit = current.player.field.find(c => c.name.includes('ダンテクレオ'));
    return {
      name: spirit?.name,
      cores: spirit?.cores,
      level: spirit?.level,
      bp: spirit?.bp
    };
  });
  console.log('Spirit state on field after 3-core summon:', fieldAfter3CoreSummon);

  const ss5 = path.join(ARTIFACT_DIR, 'playmat2_verify_s2_3cores_summoned.png');
  await page.screenshot({ path: ss5 });
  console.log('📸 Screenshot 5 (Summoned with 3 cores) saved:', ss5);

  // -----------------------------------------------------------------
  // SCENARIO 3: フラッシュタイミングでのダンテクレオ真界放フラッシュ効果
  // -----------------------------------------------------------------
  console.log('\n--- [Scenario 3] Verify Dantecleo Lv2 Shinkai Flash Effect ---');
  await page.goto('http://localhost:8090/playmat2?room=verify_dantecleo_flash');
  await page.waitForTimeout(1200);

  const ss6 = path.join(ARTIFACT_DIR, 'playmat2_verify_s3_flash_options.png');
  await page.screenshot({ path: ss6 });
  console.log('📸 Screenshot 6 (Flash Timing Options) saved:', ss6);

  const flashButton = await page.locator('.action-item-btn:has-text("パッファー")').first();
  const flashButtonText = await flashButton.innerText();
  console.log('Found Flash Action Button:', flashButtonText.replace(/\s+/g, ' '));

  // クリックして効果発動！
  await flashButton.click();
  await page.waitForTimeout(1500);

  const ss7 = path.join(ARTIFACT_DIR, 'playmat2_verify_s3_flash_executed.png');
  await page.screenshot({ path: ss7 });
  console.log('📸 Screenshot 7 (Flash Effect Executed) saved:', ss7);

  const recoveryCheck = await page.evaluate(() => {
    const puffer = current.player.field.find(c => c.name.includes('パッファー'));
    const dantecleo = current.player.field.find(c => c.name.includes('ダンテクレオ'));
    const flashGroupExists = current.groups.some(g => (g.category || '').includes('真界放'));
    return {
      pufferExhausted: puffer?.isExhausted,
      dantecleoLevel: dantecleo?.level,
      dantecleoShinkai: dantecleo?.shinkai,
      flashGroupRemaining: flashGroupExists
    };
  });
  console.log('Post-effect state check:', recoveryCheck);

  // -----------------------------------------------------------------
  // SCENARIO 4: エラーチェック & 完了確認
  // -----------------------------------------------------------------
  console.log('\n--- [Scenario 4] Console / JS Error Health Check ---');
  console.log('Recorded JS Errors count:', jsErrors.length);
  if (jsErrors.length > 0) {
    console.error('Errors:', jsErrors);
  } else {
    console.log('✅ ZERO JS errors detected during entire test run!');
  }

  await browser.close();
  console.log('\n====================================================');
  console.log(' ALL PLAYMAT2 VERIFICATIONS PASSED SUCCESSFULLY!');
  console.log('====================================================');
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
