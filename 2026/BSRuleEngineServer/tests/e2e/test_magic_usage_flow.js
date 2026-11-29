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

  console.log('=== [1] Setup Board with Magic Card in Hand ===');
  // ターン5盤面（手札にボルテクスシェイブ、フィールドに水泡群域・パッファー）
  const board = {
    version: 1,
    session: 'verify_magic_flow',
    deck1: 'deck-kogyo.yaml',
    deck2: 'deck-kogyo.yaml',
    savedAt: '261106-magic',
    state: {
      turn: 5,
      activePlayerId: 1,
      step: 'MAIN_2',
      player1: {
        playerId: 1,
        name: 'Player 1',
        life: 4,
        reserve: { normal: 2, soul: 0 },
        trash: { normal: 1, soul: 0 },
        deckCount: 30,
        hand: [
          {
            cardNo: '26RSD03-010',
            name: 'ボルテクスシェイブ',
            cost: 4,
            colors: ['GREEN'],
            reductionSymbols: ['GREEN', 'GREEN'],
            category: 'MAGIC',
            lvCosts: [],
            symbols: [],
            systems: [],
            effect: '【フラッシュ】相手のスピリット1体を疲労させる。',
            lvBps: []
          },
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
            effect: '',
            lvBps: [5000, 9000]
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
          },
          {
            instanceId: 'fc_26RSD03-002_puffer',
            cardNo: '26RSD03-002',
            name: 'パッファー',
            category: 'SPIRIT',
            colors: ['GREEN'],
            cores: { normal: 1, soul: 1 },
            isExhausted: false,
            lvCosts: [1, 3],
            baseSymbols: ['GREEN'],
            systems: ['甲魚'],
            lvBps: [2000, 3000],
            seq: 2,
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

  await page.goto('http://localhost:8090/playmat2?room=verify_magic_flow');
  await page.waitForTimeout(800);

  await page.evaluate(async (data) => {
    await fetch('/api/load?room=verify_magic_flow', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data)
    });
  }, board);

  await page.goto('http://localhost:8090/playmat2?room=verify_magic_flow');
  await page.waitForTimeout(1200);

  const ss1 = path.join(ARTIFACT_DIR, 'playmat2_magic_1_initial.png');
  await page.screenshot({ path: ss1 });
  console.log('📸 Screenshot 1 saved:', ss1);

  console.log('=== [2] Click Magic Card in Hand ===');
  // 手札の「ボルテクスシェイブ」カードをクリック！
  const magicCardLocator = page.locator('#p1-hand-row .mat-card-hand').first();
  await magicCardLocator.click();
  await page.waitForTimeout(800);

  const hudCheck = await page.evaluate(() => {
    const ps = window.pendingSummon;
    return {
      isPendingMagic: ps?.isMagic,
      cardName: ps?.card?.name,
      requiredPayCost: ps?.requiredPayCost,
      requiredPlaceCores: ps?.requiredPlaceCores,
      allocatedPayCount: ps?.allocatedPayDonors?.length,
      allocatedPlaceCount: ps?.allocatedPlaceDonors?.length,
      isComplete: window.isPendingBothComplete(),
      hudHtml: document.querySelector('#hand-instruction')?.innerHTML?.substring(0, 400)
    };
  });
  console.log('HUD Check after clicking Magic Card:', JSON.stringify(hudCheck, null, 2));

  const ss2 = path.join(ARTIFACT_DIR, 'playmat2_magic_2_cost_hud.png');
  await page.screenshot({ path: ss2 });
  console.log('📸 Screenshot 2 saved:', ss2);

  console.log('=== [3] Verify Cost Allocation and 発揮 Button ===');
  const confirmBtnText = await page.locator('#btn-pending-confirm').innerText();
  console.log('Confirm Button text:', confirmBtnText);

  // 発揮ボタンをクリック！
  console.log('=== [4] Click 発揮 Button ===');
  const confirmBtn = page.locator('#btn-pending-confirm');
  await confirmBtn.click();
  await page.waitForTimeout(1500);

  const ss3 = path.join(ARTIFACT_DIR, 'playmat2_magic_3_executed.png');
  await page.screenshot({ path: ss3 });
  console.log('📸 Screenshot 3 saved:', ss3);

  const afterMagicCheck = await page.evaluate(() => {
    return {
      handCount: window.current?.player?.hand?.length,
      handCards: window.current?.player?.hand?.map(c => c.name),
      trashCount: window.current?.player?.trash_cards?.length,
      recentLogs: Array.from(document.querySelectorAll('#log-console .log-line')).slice(-3).map(l => l.innerText.replace(/\s+/g, ' '))
    };
  });
  console.log('State after magic execution:', JSON.stringify(afterMagicCheck, null, 2));

  console.log('=== [5] JS Error Check ===');
  console.log('Recorded JS Errors count:', jsErrors.length);
  if (jsErrors.length > 0) {
    console.error('JS Errors:', jsErrors);
  } else {
    console.log('✅ ZERO JS errors detected.');
  }

  await browser.close();
  console.log('Magic usage flow verification finished!');
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
