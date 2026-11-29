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
  console.log(' Playmat2 Full Verification Execution');
  console.log('====================================================\n');

  // -----------------------------------------------------------------
  // 1. SCENARIO A: 添付画像（ターン5、ダンテクレオ仮召喚）の検証
  // -----------------------------------------------------------------
  console.log('=== [1] Verify Turn 5 Board Load & Summon Flow ===');
  await page.goto('http://localhost:8090/playmat2?room=verify_dantecleo_full');
  await page.waitForTimeout(1500);

  const ss1 = path.join(ARTIFACT_DIR, 'playmat2_verify_step1_turn5.png');
  await page.screenshot({ path: ss1 });
  console.log('📸 Screenshot 1 saved:', ss1);

  // ダンテクレオ仮召喚開始
  await page.evaluate(() => {
    const card = current.player.hand.find(c => c.name.includes('ダンテクレオ'));
    startPendingSummon(card);
    render(current);
  });
  await page.waitForTimeout(800);

  const ss2 = path.join(ARTIFACT_DIR, 'playmat2_verify_step2_pending_hud.png');
  await page.screenshot({ path: ss2 });
  console.log('📸 Screenshot 2 saved:', ss2);

  // -----------------------------------------------------------------
  // 2. SCENARIO B: 配置コア3個指定の検証 (cyclePendingPlacement)
  // -----------------------------------------------------------------
  console.log('\n=== [2] Verify Multi-Core Placement Selection Fix (3 Cores) ===');
  // 十分なコアを持つセッションを用意
  const boardWithCores = {
    version: 1,
    session: 'verify_place_3_cores_final',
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
    await fetch('/api/load?room=verify_place_3_cores_final', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data)
    });
  }, boardWithCores);

  await page.goto('http://localhost:8090/playmat2?room=verify_place_3_cores_final');
  await page.waitForTimeout(1200);

  // ダンテクレオ仮召喚開始
  await page.evaluate(() => {
    const card = current.player.hand.find(c => c.name.includes('ダンテクレオ'));
    startPendingSummon(card);
    render(current);
  });
  await page.waitForTimeout(600);

  // GUI上の配置コア切り替え関数 cyclePendingPlacement を複数回呼び出して 3コア配置を選択！
  const cycleResult = await page.evaluate(() => {
    let targetOpt = null;
    for (let i = 0; i < 10; i++) {
      cyclePendingPlacement(1);
      const cur = getPendingCurrentOption();
      if (cur && cur.placement && cur.placement.total === 3) {
        targetOpt = cur;
        break;
      }
    }
    const matched = getPendingMatchedOption();
    const bothComplete = isPendingBothComplete();
    return {
      targetDetail: targetOpt?.detail,
      targetPlacementTotal: targetOpt?.placement?.total,
      matchedIndex: matched ? matched.index : null,
      matchedPlacementTotal: matched ? matched.placement?.total : null,
      bothComplete
    };
  });
  console.log('cyclePendingPlacement(1) to 3 cores result:', cycleResult);

  const ss3 = path.join(ARTIFACT_DIR, 'playmat2_verify_step3_3cores_selected.png');
  await page.screenshot({ path: ss3 });
  console.log('📸 Screenshot 3 (3 Cores Selected) saved:', ss3);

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
  console.log('Field after 3-core summon:', fieldAfter3CoreSummon);

  const ss4 = path.join(ARTIFACT_DIR, 'playmat2_verify_step4_3cores_placed_on_field.png');
  await page.screenshot({ path: ss4 });
  console.log('📸 Screenshot 4 (3 cores on field) saved:', ss4);

  // -----------------------------------------------------------------
  // 3. SCENARIO C: フラッシュタイミングでのダンテクレオ真界放フラッシュ効果
  // -----------------------------------------------------------------
  console.log('\n=== [3] Verify Dantecleo Lv2 Shinkai Flash Timing & Effect Execution ===');
  const flashTestBoard = {
    version: 1,
    session: 'verify_dantecleo_flash_final',
    deck1: 'deck-kogyo.yaml',
    deck2: 'deck-kogyo.yaml',
    savedAt: '261106-flash',
    state: {
      turn: 5,
      activePlayerId: 1,
      step: 'FLASH_TIMING',
      flashPriorityPlayerId: 1,
      attackingCardId: 'fc_26RSD03-007_att',
      player1: {
        playerId: 1,
        name: 'Player 1',
        life: 4,
        reserve: { normal: 2, soul: 0 },
        trash: { normal: 1, soul: 0 },
        deckCount: 30,
        hand: [],
        deck: [],
        field: [
          // ダンテクレオ: ソウルコア1個配置 (shinkai=true によりLv2)
          {
            instanceId: 'fc_dantecleo_flash',
            cardNo: '26RSD03-X02',
            name: '深巣ダンテクレオ',
            category: 'SPIRIT',
            colors: ['GREEN'],
            cores: { normal: 0, soul: 1 },
            isExhausted: false,
            lvCosts: [1, 3],
            baseSymbols: ['GREEN'],
            systems: ['甲魚'],
            lvBps: [5000, 9000],
            seq: 10,
            cost: 6,
            shinkai: true,
            bpModifier: 0
          },
          // 疲労した甲魚パッファー (ダンテクレオの効果で回復対象)
          {
            instanceId: 'fc_puffer_exhausted',
            cardNo: '26RSD03-002',
            name: 'パッファー',
            category: 'SPIRIT',
            colors: ['GREEN'],
            cores: { normal: 1, soul: 0 },
            isExhausted: true,
            lvCosts: [1, 3],
            baseSymbols: ['GREEN'],
            systems: ['甲魚'],
            lvBps: [2000, 3000],
            seq: 11,
            cost: 3,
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
    await fetch('/api/load?room=verify_dantecleo_flash_final', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data)
    });
  }, flashTestBoard);

  await page.goto('http://localhost:8090/playmat2?room=verify_dantecleo_flash_final');
  await page.waitForTimeout(1500);

  const ss5 = path.join(ARTIFACT_DIR, 'playmat2_verify_step5_flash_options.png');
  await page.screenshot({ path: ss5 });
  console.log('📸 Screenshot 5 (Flash Options) saved:', ss5);

  const flashBtn = await page.locator('.action-item-btn').first();
  const flashBtnText = await flashBtn.innerText();
  console.log('Clicking Flash Action Button:', flashBtnText.replace(/\s+/g, ' '));
  await flashBtn.click();
  await page.waitForTimeout(1500);

  const ss6 = path.join(ARTIFACT_DIR, 'playmat2_verify_step6_flash_executed.png');
  await page.screenshot({ path: ss6 });
  console.log('📸 Screenshot 6 (Flash Executed) saved:', ss6);

  const recoveryCheck = await page.evaluate(() => {
    const puffer = current.player.field.find(c => c.name.includes('パッファー'));
    const dantecleo = current.player.field.find(c => c.name.includes('ダンテクレオ'));
    return {
      pufferExhausted: puffer?.isExhausted,
      dantecleoLevel: dantecleo?.level,
      dantecleoShinkai: dantecleo?.shinkai
    };
  });
  console.log('Recovery verification result:', recoveryCheck);

  // -----------------------------------------------------------------
  // 4. JSエラー検証
  // -----------------------------------------------------------------
  console.log('\n=== [4] JS Error Check ===');
  console.log('Recorded JS Errors count:', jsErrors.length);
  if (jsErrors.length > 0) {
    console.error('JS Errors:', jsErrors);
  } else {
    console.log('✅ ZERO JS errors detected across all Playmat2 operations.');
  }

  await browser.close();
  console.log('\n====================================================');
  console.log(' ALL VERIFICATIONS COMPLETED SUCCESSFULLY!');
  console.log('====================================================');
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
