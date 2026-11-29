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

  console.log('=== [1] Setup Board with Flatty, 2 Reserve Cores, Puffer on Field ===');
  // フラッティ (コスト2, 軽減1) ➔ 軽減後支払コスト1, 維持コア1
  // リザーブ 2個 ➔ 支払コスト(1個) + 維持コア(1個) の双方がリザーブから充足可能！
  const board = {
    version: 1,
    session: 'test_btn_enabled',
    deck1: 'deck-kogyo.yaml',
    deck2: 'deck-kogyo.yaml',
    savedAt: '261106-btn-enabled',
    state: {
      turn: 3,
      activePlayerId: 1,
      step: 'MAIN',
      player1: {
        playerId: 1,
        name: 'Player 1',
        life: 5,
        reserve: { normal: 2, soul: 0 },
        trash: { normal: 2, soul: 0 },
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
            lvBps: [1000, 3000],
            shinkai: false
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
        reserve: { normal: 4, soul: 0 },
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
      nextCardSeq: 10,
      evaluatedCount: 0
    }
  };

  const room = 'test_btn_enabled';
  await page.goto(`http://localhost:8090/playmat2?room=${room}`);
  await page.waitForTimeout(600);

  await page.evaluate(async ({ room, board }) => {
    const res = await fetch(`/api/load?room=${room}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(board)
    });
    return res.json();
  }, { room, board });

  await page.goto(`http://localhost:8090/playmat2?room=${room}`);
  await page.waitForTimeout(800);

  console.log('=== [2] Trigger startPendingSummon for Flatty (All Cores Automatically Fulfilled from Reserve) ===');
  await page.evaluate(() => {
    const cardEl = document.querySelector('#p1-hand-row .mat-card-hand');
    if (cardEl && cardEl._card) {
      window.startPendingSummon(cardEl._card);
    }
  });
  await page.waitForTimeout(600);

  // Check state: Both complete
  const stateCheck = await page.evaluate(() => {
    const pState = window.getPendingSummon ? window.getPendingSummon() : null;
    const isBoth = window.isPendingBothComplete ? window.isPendingBothComplete() : false;
    const confirmBtn = document.getElementById('btn-pending-confirm');
    return {
      step: pState?.step,
      reqCost: pState?.requiredPayCost,
      allocCost: pState?.allocatedPayDonors?.length,
      reqPlace: pState?.requiredPlaceCores,
      allocPlace: pState?.allocatedPlaceDonors?.length,
      isBothComplete: isBoth,
      btnDisabled: confirmBtn?.disabled,
      btnText: confirmBtn?.innerText?.trim(),
      btnClass: confirmBtn?.className
    };
  });
  console.log('All Fulfilled State Check:', JSON.stringify(stateCheck, null, 2));

  if (!stateCheck.isBothComplete) {
    throw new Error('Expected isPendingBothComplete to be true when all cores are fulfilled!');
  }
  if (stateCheck.btnDisabled !== false) {
    throw new Error(`Expected btn-pending-confirm to be enabled (disabled=false), but got disabled=${stateCheck.btnDisabled}`);
  }
  if (!stateCheck.btnText.includes('確定')) {
    throw new Error(`Expected button text to include 確定, got: ${stateCheck.btnText}`);
  }

  // Screenshot of enabled summon button HUD
  const hud = page.locator('.pending-summon-hud');
  const ssPath1 = path.join(ARTIFACT_DIR, 'summon_btn_enabled_all_fulfilled.png');
  await hud.screenshot({ path: ssPath1 });
  console.log('Saved screenshot 1 (Summon button enabled):', ssPath1);

  console.log('=== [3] Return one placement core so it becomes unfulfilled ===');
  // Return placed core
  await page.evaluate(() => {
    const pState = window.getPendingSummon();
    pState.allocatedPlaceDonors = [];
    window.render(window.current);
  });
  await page.waitForTimeout(400);

  const unfulfilledCheck = await page.evaluate(() => {
    const isBoth = window.isPendingBothComplete ? window.isPendingBothComplete() : false;
    const confirmBtn = document.getElementById('btn-pending-confirm');
    return {
      isBothComplete: isBoth,
      btnDisabled: confirmBtn?.disabled,
      btnText: confirmBtn?.innerText?.trim(),
      btnClass: confirmBtn?.className
    };
  });
  console.log('Unfulfilled State Check:', JSON.stringify(unfulfilledCheck, null, 2));

  if (unfulfilledCheck.isBothComplete !== false) {
    throw new Error('Expected isPendingBothComplete to be false when placement cores are missing!');
  }
  if (unfulfilledCheck.btnDisabled !== true) {
    throw new Error('Expected btn-pending-confirm to be disabled when unfulfilled!');
  }

  const ssPath2 = path.join(ARTIFACT_DIR, 'summon_btn_disabled_unfulfilled.png');
  await hud.screenshot({ path: ssPath2 });
  console.log('Saved screenshot 2 (Summon button disabled when unfulfilled):', ssPath2);

  console.log('=== [4] Re-allocate core to placement from Puffer (re-fulfills everything) ===');
  const pufferCard = page.locator('#p1-field-grid .mat-card:not(.pending-card)').first();
  await pufferCard.click();
  await page.waitForTimeout(500);

  const refulfilledCheck = await page.evaluate(() => {
    const isBoth = window.isPendingBothComplete ? window.isPendingBothComplete() : false;
    const confirmBtn = document.getElementById('btn-pending-confirm');
    return {
      isBothComplete: isBoth,
      btnDisabled: confirmBtn?.disabled,
      btnText: confirmBtn?.innerText?.trim(),
      btnClass: confirmBtn?.className
    };
  });
  console.log('Re-fulfilled State Check:', JSON.stringify(refulfilledCheck, null, 2));

  if (refulfilledCheck.isBothComplete !== true) {
    throw new Error('Expected isPendingBothComplete to be true after re-allocating core!');
  }
  if (refulfilledCheck.btnDisabled !== false) {
    throw new Error('Expected btn-pending-confirm to be re-enabled!');
  }

  console.log('=== [5] Click enabled Confirm button and verify summon executes ===');
  const confirmBtn = page.locator('#btn-pending-confirm');
  await confirmBtn.click();
  await page.waitForTimeout(1000);

  // Verify pending summon completed (ghost card gone, Flatty on field as active card)
  const finalCheck = await page.evaluate(() => {
    const pendingGhost = document.querySelector('.mat-card.pending-card');
    const p1FieldCards = Array.from(document.querySelectorAll('#p1-field-grid .mat-card:not(.pending-card)')).map(c => ({
      title: c.title,
      cardNo: c.dataset.cardNo,
      text: c.innerText
    }));
    return {
      hasPendingGhost: !!pendingGhost,
      p1FieldCards
    };
  });
  console.log('Post-Summon Final Check:', JSON.stringify(finalCheck, null, 2));

  if (finalCheck.hasPendingGhost) {
    throw new Error('Pending ghost card should be gone after summon confirmed!');
  }
  const hasFlatty = finalCheck.p1FieldCards.some(c => (c.title && c.title.includes('フラッティ')) || c.cardNo === '26RSD03-001');
  if (!hasFlatty) {
    throw new Error('Flatty should be present on field after summon!');
  }

  // Full page screenshot of completed summon
  const ssPath3 = path.join(ARTIFACT_DIR, 'playmat_summon_confirmed_context.png');
  await page.screenshot({ path: ssPath3, fullPage: true });
  console.log('Saved screenshot 3 (Full Playmat After Summon):', ssPath3);

  console.log('=== ALL ASSERTIONS PASSED ===');
  await browser.close();
}

main().catch(err => {
  console.error('Fatal Error:', err);
  process.exit(1);
});
