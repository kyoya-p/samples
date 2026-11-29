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

  console.log('=== [1] Setup Board with Flatty, 1 Reserve Core, Puffer on Field (3 cores) ===');
  // フラッティ (コスト2, 軽減1) ➔ 軽減後支払コスト1
  // リザーブ 1個 ➔ 支払コストは充足 (1/1)
  // 余剰リザーブ 0個 ➔ 維持コア(Lv1: 1個要求) は未充足 (0/1)
  // よって初期ステップは Step 2 (維持コア指定) かつ未充足 (is-unfulfilled is-active) で点滅開始する！
  const board = {
    version: 1,
    session: 'test_place_blink',
    deck1: 'deck-kogyo.yaml',
    deck2: 'deck-kogyo.yaml',
    savedAt: '261106-place-blink',
    state: {
      turn: 3,
      activePlayerId: 1,
      step: 'MAIN',
      player1: {
        playerId: 1,
        name: 'Player 1',
        life: 5,
        reserve: { normal: 1, soul: 0 },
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

  const room = 'test_place_blink';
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

  console.log('=== [2] Trigger startPendingSummon for Flatty ===');
  await page.evaluate(() => {
    const cardEl = document.querySelector('#p1-hand-row .mat-card-hand');
    if (cardEl && cardEl._card) {
      window.startPendingSummon(cardEl._card);
    }
  });
  await page.waitForTimeout(600);

  console.log('=== [3] Check Placement Enclosure in Unfulfilled State ===');
  const unfulfilledStyles = await page.evaluate(() => {
    const el = document.getElementById('card-pending-place-enclosure');
    if (!el) return null;
    const computed = window.getComputedStyle(el);
    const beforeComputed = window.getComputedStyle(el, '::before');
    const pState = window.getPendingSummon ? window.getPendingSummon() : null;
    return {
      step: pState?.step,
      shortagePlace: pState?.requiredPlaceCores - (pState?.allocatedPlaceDonors?.length || 0),
      className: el.className,
      animationName: computed.animationName,
      borderColor: computed.borderColor,
      beforeDisplay: beforeComputed.display,
      beforeContent: beforeComputed.content
    };
  });
  console.log('Unfulfilled Place Enclosure Styles:', JSON.stringify(unfulfilledStyles, null, 2));

  if (!unfulfilledStyles) throw new Error('Expected #card-pending-place-enclosure to exist!');
  if (!unfulfilledStyles.className.includes('is-unfulfilled')) {
    throw new Error('Expected enclosure to have is-unfulfilled class!');
  }
  if (!unfulfilledStyles.animationName.includes('blink-orange-pay-enclosure')) {
    throw new Error(`Expected blink-orange-pay-enclosure animation, got ${unfulfilledStyles.animationName}`);
  }
  if (unfulfilledStyles.beforeDisplay !== 'none' && unfulfilledStyles.beforeContent !== 'none' && unfulfilledStyles.beforeContent !== '""') {
    throw new Error(`Expected ::before label to be hidden/none, got display: ${unfulfilledStyles.beforeDisplay}, content: ${unfulfilledStyles.beforeContent}`);
  }

  // Pending card element screenshot (unfulfilled blinking)
  const pendingCardEl = page.locator('.mat-card.pending-card');
  const ss1Path = path.join(ARTIFACT_DIR, 'place_unfulfilled_blinking.png');
  await pendingCardEl.screenshot({ path: ss1Path });
  console.log('Saved screenshot 1 (Unfulfilled Blinking):', ss1Path);

  console.log('=== [4] Allocate 1 Core to Placement Enclosure from Field Puffer (Fulfill Placement) ===');
  const pufferCard = page.locator('#p1-field-grid .mat-card:not(.pending-card)').first();
  await pufferCard.click();
  await page.waitForTimeout(600);

  // Check Placement Enclosure styles in Fulfilled State
  const fulfilledStyles = await page.evaluate(() => {
    const el = document.getElementById('card-pending-place-enclosure');
    if (!el) return null;
    const computed = window.getComputedStyle(el);
    const beforeComputed = window.getComputedStyle(el, '::before');
    const pState = window.getPendingSummon ? window.getPendingSummon() : null;
    return {
      step: pState?.step,
      shortagePlace: pState?.requiredPlaceCores - (pState?.allocatedPlaceDonors?.length || 0),
      className: el.className,
      animationName: computed.animationName,
      borderColor: computed.borderColor,
      beforeDisplay: beforeComputed.display,
      beforeContent: beforeComputed.content
    };
  });
  console.log('Fulfilled Place Enclosure Styles:', JSON.stringify(fulfilledStyles, null, 2));

  if (fulfilledStyles.className.includes('is-unfulfilled')) {
    throw new Error('Expected is-unfulfilled to be removed when placement is fulfilled!');
  }
  if (!fulfilledStyles.className.includes('is-completed')) {
    throw new Error('Expected is-completed class when placement is fulfilled!');
  }
  if (fulfilledStyles.animationName !== 'none') {
    throw new Error(`Expected animation to be none when fulfilled, got ${fulfilledStyles.animationName}`);
  }
  if (fulfilledStyles.beforeDisplay !== 'none' && fulfilledStyles.beforeContent !== 'none' && fulfilledStyles.beforeContent !== '""') {
    throw new Error(`Expected ::before label to be hidden/none, got display: ${fulfilledStyles.beforeDisplay}, content: ${fulfilledStyles.beforeContent}`);
  }

  // Pending card screenshot (fulfilled completed)
  const ss2Path = path.join(ARTIFACT_DIR, 'place_fulfilled_completed.png');
  await pendingCardEl.screenshot({ path: ss2Path });
  console.log('Saved screenshot 2 (Fulfilled Completed):', ss2Path);

  // Full page screenshot
  const ss3Path = path.join(ARTIFACT_DIR, 'playmat_place_enclosure_context.png');
  await page.screenshot({ path: ss3Path, fullPage: true });
  console.log('Saved screenshot 3 (Full Context):', ss3Path);

  console.log('=== ALL ASSERTIONS PASSED ===');
  await browser.close();
}

main().catch(err => {
  console.error('Fatal Error:', err);
  process.exit(1);
});
