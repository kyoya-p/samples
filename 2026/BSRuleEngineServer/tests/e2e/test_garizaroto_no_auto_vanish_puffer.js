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

  console.log('=== [1] Setup Board exactly like User Screenshot ===');
  // Reserve: 2 cores
  // Field:
  //   1. パッファー: 1 core (Lv1)
  //   2. ストラレイ: 2 cores (Lv2)
  //   3. 最奥：緑淵深: 0 cores (Lv1)
  //   4. モラモーラ: 3 cores (Lv2)
  // Hand:
  //   ガリザロト (コスト5, 軽減2) ➔ 盤面に緑シンボル4つあるため最大軽減2 ➔ コスト3
  //   ※ リザーブ2個 + フィールド1個で支払うか、あるいはコスト2のパターン
  const board = {
    version: 1,
    session: 'test_garizaroto_vanish',
    deck1: 'deck-kogyo.yaml',
    deck2: 'deck-kogyo.yaml',
    savedAt: '261106-garizaroto',
    state: {
      turn: 7,
      activePlayerId: 1,
      step: 'MAIN',
      player1: {
        playerId: 1,
        name: 'Player 1',
        life: 4,
        reserve: { normal: 2, soul: 0 },
        trash: { normal: 0, soul: 0 },
        deckCount: 33,
        hand: [
          {
            cardNo: '26RSD03-007',
            name: 'ガリザロト',
            cost: 5,
            colors: ['GREEN'],
            reductionSymbols: ['GREEN', 'GREEN'],
            category: 'SPIRIT',
            lvCosts: [1, 2],
            symbols: ['GREEN'],
            systems: ['甲魚'],
            effect: '',
            lvBps: [5000, 6000],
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
            cores: { normal: 1, soul: 0 },
            isExhausted: false,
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
            instanceId: 'fc_p1_stralay',
            cardNo: '26RSD03-004',
            name: 'ストラレイ',
            category: 'SPIRIT',
            colors: ['GREEN'],
            cores: { normal: 2, soul: 0 },
            isExhausted: false,
            lvCosts: [1, 2],
            baseSymbols: ['GREEN'],
            systems: ['甲魚'],
            lvBps: [4000, 7000],
            seq: 2,
            cost: 4,
            shinkai: false,
            bpModifier: 0
          },
          {
            instanceId: 'fc_p1_nexus',
            cardNo: '26RSD03-010',
            name: '最奥：緑淵深',
            category: 'NEXUS',
            colors: ['GREEN'],
            cores: { normal: 0, soul: 0 },
            isExhausted: false,
            lvCosts: [0, 3],
            baseSymbols: ['GREEN'],
            systems: ['甲魚'],
            lvBps: [0, 0],
            seq: 3,
            cost: 3,
            shinkai: false,
            bpModifier: 0
          },
          {
            instanceId: 'fc_p1_moramora',
            cardNo: '26RSD03-005',
            name: 'モラモーラ',
            category: 'SPIRIT',
            colors: ['GREEN'],
            cores: { normal: 3, soul: 0 },
            isExhausted: false,
            lvCosts: [1, 2],
            baseSymbols: ['GREEN'],
            systems: ['甲魚'],
            lvBps: [5000, 8000],
            seq: 4,
            cost: 5,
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
        reserve: { normal: 4, soul: 0 },
        trash: { normal: 0, soul: 0 },
        deckCount: 34,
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

  const room = 'test_garizaroto_vanish';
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

  console.log('=== [2] Start Pending Summon for Garizaroto ===');
  await page.evaluate(() => {
    const cardEl = document.querySelector('#p1-hand-row .mat-card-hand');
    if (cardEl && cardEl._card) {
      window.startPendingSummon(cardEl._card);
    }
  });
  await page.waitForTimeout(600);

  // Check state right after startPendingSummon
  const checkInitial = await page.evaluate(() => {
    const pState = window.getPendingSummon ? window.getPendingSummon() : null;
    const confirmBtn = document.getElementById('btn-pending-confirm');
    const pufferEl = document.querySelector('#p1-field-grid .mat-card[data-id="fc_p1_puffer"]') || 
                     Array.from(document.querySelectorAll('#p1-field-grid .mat-card')).find(el => el.title && el.title.includes('パッファー'));
    const pufferCoresCount = pufferEl ? pufferEl.querySelectorAll('.core-gem').length : -1;
    const isPufferVanishing = pufferEl ? pufferEl.classList.contains('card-preview-vanish') || pufferEl.innerText.includes('消滅') : false;

    const resCountText = document.getElementById('p1-reserve-count')?.textContent?.trim();
    const resGemsCount = document.querySelectorAll('#p1-reserve-gems .core-gem')?.length;
    const trashPaidGemsCount = document.querySelectorAll('.trash-pending-pay-enclosure .core-gem')?.length;

    return {
      step: pState?.step,
      reqCost: pState?.requiredPayCost,
      allocCost: pState?.allocatedPayDonors?.length,
      reqPlace: pState?.requiredPlaceCores,
      allocPlace: pState?.allocatedPlaceDonors?.length,
      isBothComplete: window.isPendingBothComplete ? window.isPendingBothComplete() : false,
      btnDisabled: confirmBtn?.disabled,
      btnText: confirmBtn?.innerText?.trim(),
      pufferCoresCount,
      isPufferVanishing,
      resCountText,
      resGemsCount,
      trashPaidGemsCount
    };
  });
  console.log('Initial Pending State:', JSON.stringify(checkInitial, null, 2));

  // Assertions:
  // 1. 維持コアは充当されていないこと！
  if (checkInitial.allocPlace !== 0) {
    throw new Error(`Expected allocPlace to be 0 (維持コアは充当されないはず), but got ${checkInitial.allocPlace}!`);
  }
  // 2. パッファーのコアが奪われていないこと (1個のまま残っていること)
  if (checkInitial.pufferCoresCount !== 1) {
    throw new Error(`Expected puffer to keep its 1 core, but got ${checkInitial.pufferCoresCount} cores!`);
  }
  // 3. リザーブのコア(2個)が支払いに割り当てられ、リザーブ表示は0個になっていること (おかしい表示にならないこと)
  if (checkInitial.resCountText !== '0' || checkInitial.resGemsCount !== 0) {
    throw new Error(`Expected reserve to show 0 cores during pending summon, but got text=${checkInitial.resCountText}, gems=${checkInitial.resGemsCount}!`);
  }
  // 4. トラッシュの支払枠にリザーブからの2個のコアが入っていること
  if (checkInitial.trashPaidGemsCount !== 2) {
    throw new Error(`Expected 2 paid cores in trash enclosure, but got ${checkInitial.trashPaidGemsCount}!`);
  }
  // 3. パッファーが消滅対象になっていないこと
  if (checkInitial.isPufferVanishing) {
    throw new Error('Puffer should NOT be marked as vanishing!');
  }
  // 4. 維持コア未指定のため召喚確定ボタンは無効化されていること
  if (checkInitial.btnDisabled !== true) {
    throw new Error('Confirm button MUST be disabled when maintenance core is unfulfilled!');
  }

  // Screenshot of pending summon with Puffer intact
  const ss1Path = path.join(ARTIFACT_DIR, 'garizaroto_puffer_intact_unfulfilled.png');
  await page.screenshot({ path: ss1Path, fullPage: true });
  console.log('Saved screenshot 1 (Puffer intact, maintenance core unfulfilled):', ss1Path);

  console.log('=== [3] Allocate 1 maintenance core from Straley (has 2 cores) ===');
  // If pay cost needs more (e.g. Garizaroto cost is 3 and reserve only had 2), pay 1 from Moramora first
  if (checkInitial.allocCost < checkInitial.reqCost) {
    console.log(`Paying remaining cost (${checkInitial.reqCost - checkInitial.allocCost} cores) from Moramora...`);
    const moramoraCard = page.locator('#p1-field-grid .mat-card[data-id="fc_p1_moramora"]');
    await moramoraCard.click();
    await page.waitForTimeout(400);
  }

  // Allocate maintenance core from Straley
  const stralayCard = page.locator('#p1-field-grid .mat-card[data-id="fc_p1_stralay"]');
  await stralayCard.click();
  await page.waitForTimeout(600);

  const checkAfterAllocate = await page.evaluate(() => {
    const pState = window.getPendingSummon ? window.getPendingSummon() : null;
    const confirmBtn = document.getElementById('btn-pending-confirm');
    const pufferEl = document.querySelector('#p1-field-grid .mat-card[data-id="fc_p1_puffer"]') ||
                     Array.from(document.querySelectorAll('#p1-field-grid .mat-card')).find(el => el.title && el.title.includes('パッファー'));
    const pufferCores = pufferEl ? pufferEl.querySelectorAll('.core-gem').length : -1;
    return {
      step: pState?.step,
      allocCost: pState?.allocatedPayDonors?.length,
      allocPlace: pState?.allocatedPlaceDonors?.length,
      isBothComplete: window.isPendingBothComplete ? window.isPendingBothComplete() : false,
      btnDisabled: confirmBtn?.disabled,
      btnText: confirmBtn?.innerText?.trim(),
      pufferCores
    };
  });
  console.log('After Straley Allocation:', JSON.stringify(checkAfterAllocate, null, 2));

  if (!checkAfterAllocate.isBothComplete) {
    throw new Error('Expected isPendingBothComplete to be true after allocating core!');
  }
  if (checkAfterAllocate.btnDisabled !== false) {
    throw new Error('Confirm button should be enabled!');
  }
  if (checkAfterAllocate.pufferCores !== 1) {
    throw new Error(`Puffer must still have 1 core, got ${checkAfterAllocate.pufferCores}`);
  }

  console.log('=== [4] Confirm Summon and Verify Puffer Did NOT Vanish ===');
  const confirmBtn = page.locator('#btn-pending-confirm');
  await confirmBtn.click();
  await page.waitForTimeout(1000);

  const finalCheck = await page.evaluate(() => {
    const fieldCards = Array.from(document.querySelectorAll('#p1-field-grid .mat-card:not(.pending-card)')).map(c => ({
      name: c.title,
      id: c.dataset.instanceId,
      cores: c.querySelectorAll('.core-gem').length
    }));
    return { fieldCards };
  });
  console.log('Final Field Cards:', JSON.stringify(finalCheck, null, 2));

  const hasPuffer = finalCheck.fieldCards.some(c => c.name.includes('パッファー'));
  if (!hasPuffer) {
    throw new Error('FATAL: Puffer vanished! Puffer should NOT have vanished!');
  }
  const hasGarizaroto = finalCheck.fieldCards.some(c => c.name.includes('ガリザロト'));
  if (!hasGarizaroto) {
    throw new Error('Garizaroto was not summoned!');
  }

  const ss2Path = path.join(ARTIFACT_DIR, 'garizaroto_summoned_puffer_alive.png');
  await page.screenshot({ path: ss2Path, fullPage: true });
  console.log('Saved screenshot 2 (Garizaroto summoned, Puffer ALIVE on field):', ss2Path);

  console.log('=== ALL ASSERTIONS PASSED ===');
  await browser.close();
}

main().catch(err => {
  console.error('Fatal Error:', err);
  process.exit(1);
});
