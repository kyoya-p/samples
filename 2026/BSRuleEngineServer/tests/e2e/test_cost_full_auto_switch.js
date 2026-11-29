import { chromium } from 'playwright-core';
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

  console.log('=== [1] Setup Board with Spirit in Hand, 0 Cores in Reserve, 3 Cores on Field Spirits ===');
  // リザーブ0個、フィールドにパッファー(コア3個)がある盤面
  // フラッティ召喚コスト: 軽減後1 (自陣に緑シンボル1つ)
  // リザーブが0個なので初期支払いは0個 (不足1個) ➔ 初期ステップは必ずStep 1 (支払コスト指定)
  const board = {
    version: 1,
    session: 'test_auto_switch',
    deck1: 'deck-kogyo.yaml',
    deck2: 'deck-kogyo.yaml',
    savedAt: '261106-switch',
    state: {
      turn: 3,
      activePlayerId: 1,
      step: 'MAIN',
      player1: {
        playerId: 1,
        name: 'Player 1',
        life: 4,
        reserve: { normal: 0, soul: 0 },
        trash: { normal: 1, soul: 0 },
        deckCount: 30,
        hand: [
          {
            cardNo: '26RSD03-001',
            name: 'フラッティ',
            cost: 2,
            colors: ['GREEN'],
            reductionSymbols: ['GREEN'],
            category: 'SPIRIT',
            lvCosts: [1, 3],
            symbols: ['GREEN'],
            systems: ['甲魚'],
            effect: '',
            lvBps: [1000, 3000]
          }
        ],
        deck: [],
        field: [
          {
            instanceId: 'fc_p1_puffer',
            cardNo: '26RSD03-002',
            name: 'パッファー',
            category: 'SPIRIT',
            colors: ['GREEN'],
            cores: { normal: 3, soul: 0 },
            isExhausted: false,
            lvCosts: [1, 3],
            baseSymbols: ['GREEN'],
            systems: ['甲魚'],
            lvBps: [2000, 3000],
            seq: 1,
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

  const room = 'test_auto_switch';
  await page.goto(`http://localhost:8090/playmat2?room=${room}`);
  await page.waitForTimeout(600);

  console.log('Posting state to /api/load...');
  await page.evaluate(async ({ room, board }) => {
    const res = await fetch(`/api/load?room=${room}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(board)
    });
    return res.json();
  }, { room, board });

  await page.goto(`http://localhost:8090/playmat2?room=${room}`);
  await page.waitForTimeout(1000);
  await page.waitForSelector('#p1-hand-row .mat-card-hand');

  console.log('=== [2] Drag or Click Hand Card to Field to Start Pending Summon ===');
  await page.evaluate(() => {
    const cardEl = document.querySelector('#p1-hand-row .mat-card-hand');
    if (cardEl && cardEl._card) {
      window.startPendingSummon(cardEl._card);
    }
  });
  await page.waitForTimeout(600);

  // Check Step 1 (Cost NOT yet fulfilled)
  const step1State = await page.evaluate(() => {
    const ps = window.getPendingSummon ? window.getPendingSummon() : null;
    const trashEnc = document.getElementById('trash-pending-pay-enclosure');
    const placeEnc = document.querySelector('.card-pending-place-enclosure');
    return {
      step: ps?.step,
      reqCost: ps?.requiredPayCost,
      allocatedPayCount: ps?.allocatedPayDonors?.length,
      trashClass: trashEnc ? trashEnc.className : null,
      placeClass: placeEnc ? placeEnc.className : null
    };
  });
  console.log('Step 1 State (Cost shortage):', JSON.stringify(step1State, null, 2));

  if (step1State.step !== 1) throw new Error(`Expected Step 1 due to cost shortage, got ${step1State.step}`);
  if (!step1State.trashClass.includes('is-active')) throw new Error('Expected trash enclosure to have is-active (orange highlight)');
  if (!step1State.placeClass.includes('is-idle')) throw new Error('Expected place enclosure to have is-idle (no orange highlight)');

  const ss1 = path.join(ARTIFACT_DIR, 'core_frame_highlight_1_step1_pay.png');
  await page.screenshot({ path: ss1, fullPage: false });
  console.log('📸 Screenshot 1 saved (Step 1 Pay Active):', ss1);

  console.log('=== [3] Click Field Card (Puffer) to Pay Cost (Cost Becomes Fulfilled) ===');
  // パッファーをクリックしてコア1個をトラッシュへ仮支払い
  const pufferCard = page.locator('#p1-field-grid .mat-card').first();
  await pufferCard.click();
  await page.waitForTimeout(800);

  // Check Step 2 (Auto-switched to placement because cost is fulfilled!)
  const step2State = await page.evaluate(() => {
    const ps = window.getPendingSummon ? window.getPendingSummon() : null;
    const trashEnc = document.getElementById('trash-pending-pay-enclosure');
    const placeEnc = document.querySelector('.card-pending-place-enclosure');
    return {
      step: ps?.step,
      reqCost: ps?.requiredPayCost,
      allocatedPayCount: ps?.allocatedPayDonors?.length,
      trashClass: trashEnc ? trashEnc.className : null,
      placeClass: placeEnc ? placeEnc.className : null
    };
  });
  console.log('Step 2 State (After cost fulfilled):', JSON.stringify(step2State, null, 2));

  if (step2State.step !== 2) throw new Error(`Expected Step 2 after cost fulfilled, got ${step2State.step}`);
  if (!step2State.placeClass.includes('is-active')) throw new Error('Expected place enclosure to have is-active (orange highlight)');
  if (!step2State.trashClass.includes('is-completed')) throw new Error('Expected trash enclosure to have is-completed (green/calm)');

  const ss2 = path.join(ARTIFACT_DIR, 'core_frame_highlight_2_step2_place.png');
  await page.screenshot({ path: ss2, fullPage: false });
  console.log('📸 Screenshot 2 saved (Step 2 Place Active):', ss2);

  console.log('=== [4] Return Paid Core (Cost Insufficient Again -> Auto-switch Back to Step 1) ===');
  // トラッシュ囲い内のコアをクリックして戻す
  const paidGemInTrash = page.locator('#trash-pending-pay-enclosure .pending-trash-gem').first();
  await paidGemInTrash.click();
  await page.waitForTimeout(800);

  const fallbackState = await page.evaluate(() => {
    const ps = window.getPendingSummon ? window.getPendingSummon() : null;
    const trashEnc = document.getElementById('trash-pending-pay-enclosure');
    const placeEnc = document.querySelector('.card-pending-place-enclosure');
    return {
      step: ps?.step,
      reqCost: ps?.requiredPayCost,
      allocatedPayCount: ps?.allocatedPayDonors?.length,
      trashClass: trashEnc ? trashEnc.className : null,
      placeClass: placeEnc ? placeEnc.className : null
    };
  });
  console.log('Fallback State (After returning paid core):', JSON.stringify(fallbackState, null, 2));

  if (fallbackState.step !== 1) throw new Error(`Expected fallback to Step 1, got ${fallbackState.step}`);
  if (!fallbackState.trashClass.includes('is-active')) throw new Error('Expected trash enclosure to have is-active');
  if (!fallbackState.placeClass.includes('is-idle')) throw new Error('Expected place enclosure to have is-idle');

  const ss3 = path.join(ARTIFACT_DIR, 'core_frame_highlight_3_fallback_step1.png');
  await page.screenshot({ path: ss3, fullPage: false });
  console.log('📸 Screenshot 3 saved (Fallback to Step 1):', ss3);

  console.log('=== [5] Re-pay Cost & Allocate Placement Core & Confirm Summon ===');
  // 再度パッファーをクリックして支払い充足 ➔ 自動でStep 2へ
  await pufferCard.click();
  await page.waitForTimeout(600);

  // Step 2でさらにパッファーをクリックして維持コア1個を仮配置
  await pufferCard.click();
  await page.waitForTimeout(600);

  // 召喚確定
  const confirmBtn = page.locator('#btn-pending-confirm');
  await confirmBtn.click();
  await page.waitForTimeout(1200);

  const finalState = await page.evaluate(async (room) => {
    const res = await fetch(`/api/state?room=${room}&viewer=1`);
    return res.json();
  }, room);

  console.log('Final Field Cards:', finalState.player.field.map(c => `${c.name} (${c.cores} cores)`));
  const flatty = finalState.player.field.find(c => c.card_no === '26RSD03-001' || c.name === 'フラッティ');
  if (!flatty) throw new Error('Flatty was not summoned to field');
  console.log('SUCCESS: Flatty on field with cores:', flatty.cores);

  const ss4 = path.join(ARTIFACT_DIR, 'core_frame_highlight_4_summon_confirmed.png');
  await page.screenshot({ path: ss4, fullPage: false });
  console.log('📸 Screenshot 4 saved (Summon Confirmed):', ss4);

  await browser.close();

  if (jsErrors.length > 0) {
    console.error('FAILED with JS errors:', jsErrors);
    process.exit(1);
  }
  console.log('ALL AUTO-SWITCH AND HIGHLIGHT TESTS PASSED!');
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
