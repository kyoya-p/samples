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

  const board = {
    version: 1,
    session: 'test_badges',
    deck1: 'deck-kogyo.yaml',
    deck2: 'deck-kogyo.yaml',
    savedAt: '261106-badges',
    state: {
      turn: 3,
      activePlayerId: 1,
      step: 'MAIN',
      player1: {
        playerId: 1,
        name: 'Player 1',
        life: 5,
        reserve: { normal: 4, soul: 1 },
        trash: { normal: 0, soul: 0 },
        deckCount: 30,
        hand: [],
        deck: [],
        field: [
          {
            instanceId: 'fc_normal',
            cardNo: '26RSD03-002',
            name: 'パッファー',
            category: 'SPIRIT',
            colors: ['GREEN'],
            cores: { normal: 1, soul: 0 },
            isExhausted: false,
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
            instanceId: 'fc_exhausted',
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
          },
          {
            instanceId: 'fc_heavy',
            cardNo: '26RSD03-X01',
            name: '甲手スクィード',
            category: 'SPIRIT',
            colors: ['GREEN'],
            cores: { normal: 3, soul: 0 },
            isExhausted: true,
            isHeavyExhausted: true,
            lvCosts: [1, 3],
            baseSymbols: ['GREEN'],
            systems: ['海緑', '甲魚'],
            lvBps: [5000, 7000],
            seq: 3,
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

  const room = 'test_badges';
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

  // Take screenshot of player 1 field
  const p1Field = page.locator('#p1-field-grid');
  const ssPath = path.join(ARTIFACT_DIR, 'badges_after_fix.png');
  await p1Field.screenshot({ path: ssPath });
  console.log('Saved screenshot after fix:', ssPath);

  await browser.close();
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
