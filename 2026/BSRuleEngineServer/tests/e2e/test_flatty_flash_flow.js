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

  console.log('=== [1] Setup Board with Flatty in Hand during Flash Timing ===');
  const board = {
    version: 1,
    session: 'flatty_flash_test',
    deck1: 'deck-kogyo.yaml',
    deck2: 'deck-kogyo.yaml',
    savedAt: '261106-flatty',
    state: {
      turn: 8,
      activePlayerId: 2,
      step: 'FLASH_TIMING',
      attackingCardId: 'fc_p2_attacker',
      flashPassCount: 0,
      player1: {
        playerId: 1,
        name: 'Player 1',
        life: 3,
        reserve: { normal: 3, soul: 1 },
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
            effect: '【フラッシュ召喚】',
            lvBps: [1000, 3000]
          }
        ],
        deck: [],
        field: [
          {
            instanceId: 'fc_p1_nexus',
            cardNo: '26RSD03-011',
            name: '水泡群域',
            category: 'NEXUS',
            colors: ['GREEN'],
            cores: { normal: 1, soul: 0 },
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
        life: 4,
        reserve: { normal: 2, soul: 0 },
        trash: { normal: 1, soul: 0 },
        deckCount: 30,
        hand: [],
        deck: [],
        field: [
          {
            instanceId: 'fc_p2_attacker',
            cardNo: '26RSD03-004',
            name: 'アタッカー',
            category: 'SPIRIT',
            colors: ['GREEN'],
            cores: { normal: 2, soul: 0 },
            isExhausted: true,
            lvCosts: [1, 3],
            baseSymbols: ['GREEN'],
            systems: ['甲魚'],
            lvBps: [3000, 5000],
            seq: 1,
            cost: 3,
            shinkai: false,
            bpModifier: 0
          }
        ],
        trashCards: []
      },
      format: 'STANDARD',
      seed: 12345,
      visitedPositions: [],
      nextCardSeq: 20,
      evaluatedCount: 0
    }
  };

  const room = 'flatty_flash_test';
  await page.goto(`http://localhost:8090/playmat2?room=${room}`);
  await page.waitForTimeout(800);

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
  await page.waitForTimeout(1200);
  await page.waitForSelector('#p1-hand-row .mat-card-hand');

  // Verify options from state
  const optionsData = await page.evaluate(async (room) => {
    const res = await fetch(`/api/state?room=${room}`);
    return res.json();
  }, room);

  console.log('Action options groups count:', optionsData.groups.length);
  const flattyGroup = optionsData.groups.find(g => (g.category || '').includes('フラッティ'));
  console.log('Flatty group category:', flattyGroup?.category);
  console.log('Flatty options count:', flattyGroup?.options.length);
  flattyGroup?.options.forEach((opt, idx) => {
    console.log(`  Option ${idx}: [${opt.index}] ${opt.type} | ${opt.detail}`);
  });

  const ss1Path = path.join(ARTIFACT_DIR, 'flatty_flash_1_initial.png');
  await page.screenshot({ path: ss1Path, fullPage: false });
  console.log('Saved initial screenshot:', ss1Path);

  console.log('=== [2] Click Flatty in Hand to Open Summon HUD ===');
  await page.locator('#p1-hand-row .mat-card-hand').first().click();
  await page.waitForTimeout(600);

  const pendingInfo = await page.evaluate(() => {
    const ps = window.getPendingSummon ? window.getPendingSummon() : null;
    const hud = document.getElementById('pending-summon-hud');
    return {
      hasPendingSummon: !!ps,
      cardName: ps?.card?.name,
      step: ps?.step,
      reqCost: ps?.requiredPayCost,
      reqPlace: ps?.requiredPlaceCores,
      isComplete: typeof window.isPendingBothComplete === 'function' ? window.isPendingBothComplete() : false,
      allocatedPayDonors: ps?.allocatedPayDonors,
      allocatedPlaceDonors: ps?.allocatedPlaceDonors,
      hudVisible: hud ? window.getComputedStyle(hud).display !== 'none' : false,
      confirmBtnText: document.getElementById('btn-pending-confirm')?.textContent
    };
  });
  console.log('Pending Summon State:', JSON.stringify(pendingInfo, null, 2));

  const ss2Path = path.join(ARTIFACT_DIR, 'flatty_flash_2_hud.png');
  await page.screenshot({ path: ss2Path, fullPage: false });
  console.log('Saved HUD screenshot:', ss2Path);

  console.log('=== [3] Advance to Step 2: Placement Cores ===');
  const nextBtn = page.locator('#btn-wizard-next');
  if (await nextBtn.isVisible()) {
    console.log('Clicking #btn-wizard-next...');
    await nextBtn.click();
    await page.waitForTimeout(500);
  } else {
    console.log('Setting step 2 via setPendingStep(2)...');
    await page.evaluate(() => window.setPendingStep(2));
    await page.waitForTimeout(500);
  }

  const ss2bPath = path.join(ARTIFACT_DIR, 'flatty_flash_2b_placement_step.png');
  await page.screenshot({ path: ss2bPath, fullPage: false });
  console.log('Saved Step 2 screenshot:', ss2bPath);

  console.log('=== [4] Confirm Summon via Playmat2 HUD ===');
  const confirmBtn = page.locator('#btn-pending-confirm');
  await confirmBtn.click();
  await page.waitForTimeout(1200);

  const finalState = await page.evaluate(async (room) => {
    const res = await fetch(`/api/state?room=${room}&viewer=1`);
    return res.json();
  }, room);

  console.log('=== Final Verification ===');
  const p1 = finalState.player;
  console.log('Player 1 hand size:', p1.hand.length);
  console.log('Player 1 field cards:', p1.field.map(c => `${c.name} (${c.cores} cores)`));
  console.log('Player 1 reserve:', p1.reserve);

  const ss3Path = path.join(ARTIFACT_DIR, 'flatty_flash_3_executed.png');
  await page.screenshot({ path: ss3Path, fullPage: false });
  console.log('Saved executed screenshot:', ss3Path);

  // Assertions
  if (p1.hand.length !== 0) throw new Error(`Expected hand to be empty, got ${p1.hand.length}`);
  const summoned = p1.field.find(c => c.card_no === '26RSD03-001' || c.name === 'フラッティ');
  if (!summoned) throw new Error('Flatty was not found on field');
  console.log('SUCCESS: Flatty is on field with cores:', summoned.cores);
  if (summoned.cores !== '1' && summoned.cores !== 1) throw new Error(`Expected 1 core on Flatty, got ${summoned.cores}`);
  if (p1.reserve !== '2s') throw new Error(`Expected reserve to be 2s (1 normal + 1 soul), got ${p1.reserve}`);

  await browser.close();

  if (jsErrors.length > 0) {
    console.error('FAILED with JS errors:', jsErrors);
    process.exit(1);
  }
  console.log('ALL CHECKS PASSED!');
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
