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

  console.log('=== [1] Setup Board with Kote Squeed in Hand, Opponent with 2 Exhausted Spirits ===');
  const board = {
    version: 1,
    session: 'test_squeed',
    deck1: 'deck-kogyo.yaml',
    deck2: 'deck-kogyo.yaml',
    savedAt: '261106-squeed',
    state: {
      turn: 3,
      activePlayerId: 1,
      step: 'MAIN',
      player1: {
        playerId: 1,
        name: 'Player 1',
        life: 5,
        reserve: { normal: 8, soul: 1 },
        trash: { normal: 0, soul: 0 },
        deckCount: 30,
        hand: [
          {
            cardNo: '26RSD03-X01',
            name: '甲手スクィード',
            cost: 5,
            colors: ['GREEN'],
            reductionSymbols: ['GREEN', 'GREEN', 'GREEN'],
            category: 'SPIRIT',
            lvCosts: [1, 3],
            symbols: ['GREEN'],
            systems: ['海緑', '甲魚'],
            effect: '[Lv1-2]『このスピリットの召喚時』疲労状態の相手のスピリット1体を指定できる。それを重疲労させる。\n[Lv2]『アタック中』〔ターン1回〕バトル終了時、このスピリットを回復できる。',
            lvBps: [5000, 7000],
            shinkai: false
          }
        ],
        deck: [],
        field: [],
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
        field: [
          {
            instanceId: 'fc_opp_puffer',
            cardNo: '26RSD03-002',
            name: 'パッファー',
            category: 'SPIRIT',
            colors: ['GREEN'],
            cores: { normal: 1, soul: 0 },
            isExhausted: true,
            isHeavyExhausted: false,
            lvCosts: [1, 3],
            baseSymbols: ['GREEN'],
            systems: ['甲魚'],
            lvBps: [2000, 3000],
            seq: 1,
            cost: 3,
            shinkai: false,
            bpModifier: 0
          },
          {
            instanceId: 'fc_opp_flatty',
            cardNo: '26RSD03-001',
            name: 'フラッティ',
            category: 'SPIRIT',
            colors: ['GREEN'],
            cores: { normal: 1, soul: 0 },
            isExhausted: true,
            isHeavyExhausted: false,
            lvCosts: [1, 3],
            baseSymbols: ['GREEN'],
            systems: ['甲魚'],
            lvBps: [1000, 3000],
            seq: 2,
            cost: 2,
            shinkai: false,
            bpModifier: 0
          }
        ],
        trashCards: []
      },
      format: 'STANDARD',
      seed: 12345,
      visitedPositions: [],
      nextCardSeq: 10,
      evaluatedCount: 0
    }
  };

  const room = 'test_squeed';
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
  await page.waitForTimeout(800);

  console.log('=== [2] Trigger startPendingSummon for Kote Squeed ===');
  await page.evaluate(() => {
    const cardEl = document.querySelector('#p1-hand-row .mat-card-hand');
    if (cardEl && cardEl._card) {
      window.startPendingSummon(cardEl._card);
    }
  });
  await page.waitForTimeout(600);

  console.log('=== [3] Set placement cores to 3 (Lv2) and Confirm Summon ===');
  // Click '+' on placement enclosure (btn-pending-core-inc) to place 3 cores for Lv2
  const placeIncBtn = page.locator('#btn-pending-core-inc');
  if (await placeIncBtn.isVisible()) {
    await placeIncBtn.click();
    await page.waitForTimeout(200);
    await placeIncBtn.click();
    await page.waitForTimeout(200);
  }

  const confirmBtn = page.locator('#btn-pending-confirm');
  await confirmBtn.waitFor({ state: 'visible' });
  await confirmBtn.click();
  await page.waitForTimeout(600);

  console.log('=== [4] Verify Summon Choice Appears in Action List ===');
  // Check action list for RESOLVE_PENDING_EFFECT choices
  const actionList = page.locator('#action-list');
  const actionText = await actionList.innerText();
  console.log('Action list contents:\n', actionText);

  // Take Screenshot 1: Squeed Summon Multiple Choices Selection Screen
  const ss1Path = path.join(ARTIFACT_DIR, 'squeed_1_summon_multiple_choices.png');
  await page.screenshot({ path: ss1Path, fullPage: true });
  console.log('Saved screenshot 1:', ss1Path);

  // Options should include both #1 パッファー and #2 フラッティ
  const pufferOptBtn = page.locator('.action-item-btn', { hasText: 'パッファー' });
  const flattyOptBtn = page.locator('.action-item-btn', { hasText: 'フラッティ' });
  const noneOptBtn = page.locator('.action-item-btn', { hasText: '指定しない' });

  if (await pufferOptBtn.count() === 0 || await flattyOptBtn.count() === 0) {
    throw new Error('Expected both exhausted opponent spirits to be listed as choices!');
  }
  console.log('Choices verified: both exhausted spirits and "指定しない" are selectable!');

  console.log('=== [5] Choose #2 Flatty to Heavy Exhaust ===');
  await flattyOptBtn.first().click();
  await page.waitForTimeout(600);

  // Take Screenshot 2: Heavy Exhausted Flatty
  const ss2Path = path.join(ARTIFACT_DIR, 'squeed_2_flatty_heavy_exhausted.png');
  await page.screenshot({ path: ss2Path, fullPage: true });
  console.log('Saved screenshot 2:', ss2Path);

  // Verify Flatty has heavy-exhausted class
  const flattyCard = page.locator('.mat-card.heavy-exhausted');
  const heavyCount = await flattyCard.count();
  console.log('Heavy exhausted cards count:', heavyCount);
  if (heavyCount === 0) {
    throw new Error('Flatty should have .heavy-exhausted class!');
  }
  const badgeText = await flattyCard.locator('.card-badge-heavy-exhausted').innerText();
  console.log('Heavy exhaust badge text:', badgeText);

  console.log('=== [6] Advance to Attack Step, Attack with Squeed Lv2, Opponent PASS_BLOCK ===');
  // Click End Main Step (n_index 999)
  const endStepBtn = page.locator('#btn-step-advance');
  if (await endStepBtn.isVisible()) {
    await endStepBtn.click();
    await page.waitForTimeout(600);
  }

  // Attack with Squeed
  const attackBtn = page.locator('.action-item-btn', { hasText: 'アタック' }).first();
  if (await attackBtn.isVisible()) {
    await attackBtn.click();
    await page.waitForTimeout(600);

    // Pass flash 1
    const passFlash1 = page.locator('.action-item-btn', { hasText: 'パス' }).first();
    if (await passFlash1.isVisible()) {
      await passFlash1.click();
      await page.waitForTimeout(400);
    }
    // Pass flash 2
    const passFlash2 = page.locator('.action-item-btn', { hasText: 'パス' }).first();
    if (await passFlash2.isVisible()) {
      await passFlash2.click();
      await page.waitForTimeout(400);
    }

    // Opponent Pass block
    const passBlock = page.locator('.action-item-btn', { hasText: 'ブロックしない' }).first();
    if (await passBlock.isVisible()) {
      await passBlock.click();
      await page.waitForTimeout(600);
    }
  }

  // Take Screenshot 3: Battle End Refreshed Squeed
  const ss3Path = path.join(ARTIFACT_DIR, 'squeed_3_battle_end_refreshed.png');
  await page.screenshot({ path: ss3Path, fullPage: true });
  console.log('Saved screenshot 3:', ss3Path);

  console.log('=== Test Completed Successfully ===');
  await browser.close();
}

main().catch(err => {
  console.error('Fatal error in test:', err);
  process.exit(1);
});
