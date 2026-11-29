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

  const room = 'verify_dantecleo_full';
  console.log(`=== [Step 1] Open Playmat2 for room: ${room} ===`);
  await page.goto(`http://localhost:8090/playmat2?room=${room}`);
  await page.waitForTimeout(1500);

  // 1. 初期ロード状態のスクリーンショット
  const ss1 = path.join(ARTIFACT_DIR, 'playmat2_verify_step1_turn5_initial.png');
  await page.screenshot({ path: ss1 });
  console.log('Saved Screenshot 1:', ss1);

  const initialCheck = await page.evaluate(() => {
    return {
      turn: document.querySelector('#turn-badge')?.innerText,
      phase: document.querySelector('#step-badge')?.innerText || document.querySelector('#phase-badge')?.innerText,
      p1HandCount: document.querySelectorAll('#p1-hand-row .mat-card-hand').length,
      p1FieldCards: Array.from(document.querySelectorAll('#p1-field-grid .mat-card')).map(c => c.innerText.replace(/\s+/g, ' ')),
      actionGroups: Array.from(document.querySelectorAll('#action-list-accordion .accordion-button')).map(b => b.innerText.trim())
    };
  });
  console.log('Initial Check:', JSON.stringify(initialCheck, null, 2));

  // === [Step 2] 深巣ダンテクレオの仮召喚開始 ===
  console.log('=== [Step 2] Start Pending Summon for 深巣ダンテクレオ ===');
  await page.evaluate(() => {
    const dantecleoCard = window.current.player.hand.find(c => c.name.includes('ダンテクレオ'));
    window.startPendingSummon(dantecleoCard);
  });
  await page.waitForTimeout(1000);

  const ss2 = path.join(ARTIFACT_DIR, 'playmat2_verify_step2_summon_hud.png');
  await page.screenshot({ path: ss2 });
  console.log('Saved Screenshot 2:', ss2);

  // === [Step 3] 複数配置コア同期検証 (1個, 2個, 3個) ===
  console.log('=== [Step 3] Verify Multi-Core Placement Sync (3 Cores) ===');
  const syncTest = await page.evaluate(() => {
    const ps = window.pendingSummon;
    if (!ps) return { error: 'pendingSummon not initialized' };

    // 1. コスト支払い: #2 パッファーから2個、#5 パッファーから1個
    ps.allocatedPayDonors = [
      { sourceId: "fc_26RSD03-002_2", sourceSeq: 2, sourceName: "#2 パッファー", coreType: "normal" },
      { sourceId: "fc_26RSD03-002_2", sourceSeq: 2, sourceName: "#2 パッファー", coreType: "normal" },
      { sourceId: "fc_26RSD03-002_5", sourceSeq: 5, sourceName: "#5 パッファー", coreType: "normal" }
    ];

    // 2. 配置コア: 3個指定 (#1 水泡群域から1個[通常], #1 水泡群域から1個[ソウル], #2 パッファーから1個[通常])
    // または #1 水泡群域から1個
    ps.allocatedPlaceDonors = [
      { sourceId: "fc_26RSD03-011_1", sourceSeq: 1, sourceName: "#1 水泡群域", coreType: "normal" }
    ];
    ps.requiredPlaceCores = 1;
    window.syncPendingSummonWithAllocatedPayment();
    const optFor1Core = window.getPendingCurrentOption();

    // 次に 3個配置を指定
    // ここでユーザーの不具合「召喚時配置コアを3個指定しても1個しか乗らない」を検証
    // 水泡群域(1個), パッファー#2(1個), パッファー#5(1個) などフィールドに残るドナーから3個
    // ここでは利用可能なドナーで3コア配置候補を探索
    const threeCoreOpt = ps.parsedOptions.find(o => o.placement && o.placement.total === 3);
    
    // 3個配置時のドナーを割り当て
    if (threeCoreOpt) {
      ps.allocatedPayDonors = threeCoreOpt.payDonors.map(d => ({ ...d }));
      ps.allocatedPlaceDonors = threeCoreOpt.placeDonors.map(d => ({ ...d }));
      ps.requiredPlaceCores = 3;
      window.syncPendingSummonWithAllocatedPayment();
    }
    const optFor3Cores = window.getPendingCurrentOption();

    return {
      optFor1CorePlacement: optFor1Core ? optFor1Core.placement.total : null,
      optFor1CoreIndex: optFor1Core ? optFor1Core.index : null,
      optFor3CoresPlacement: optFor3Cores ? optFor3Cores.placement.total : null,
      optFor3CoresIndex: optFor3Cores ? optFor3Cores.index : null,
      optFor3CoresDetail: optFor3Cores ? optFor3Cores.detail : null,
      matchedSelectedOptionIndex: ps.selectedOptionIndex
    };
  });
  console.log('Sync Test Result:', JSON.stringify(syncTest, null, 2));

  // スクリーンショット3: 3個配置コア割り当て状態
  await page.evaluate(() => {
    if (window.renderPendingSummonHUD) window.renderPendingSummonHUD();
  });
  await page.waitForTimeout(500);
  const ss3 = path.join(ARTIFACT_DIR, 'playmat2_verify_step3_3cores_placement.png');
  await page.screenshot({ path: ss3 });
  console.log('Saved Screenshot 3:', ss3);

  // === [Step 4] 召喚実行 ===
  console.log('=== [Step 4] Confirm Summon ===');
  await page.evaluate(async () => {
    window.confirmPendingSummon();
  });
  await page.waitForTimeout(2000);

  const ss4 = path.join(ARTIFACT_DIR, 'playmat2_verify_step4_summoned.png');
  await page.screenshot({ path: ss4 });
  console.log('Saved Screenshot 4:', ss4);

  const summonedBoard = await page.evaluate(() => {
    return {
      field: Array.from(document.querySelectorAll('#p1-field-grid .mat-card')).map(c => c.innerText.replace(/\s+/g, ' ')),
      actionGroups: Array.from(document.querySelectorAll('#action-list-accordion .accordion-button')).map(b => b.innerText.trim())
    };
  });
  console.log('Summoned Board:', JSON.stringify(summonedBoard, null, 2));

  // === [Step 5] アタックステップ・フラッシュタイミングのダンテクレオ検証 ===
  console.log('=== [Step 5] Verify Dantecleo Flash Timing & Lv2 Shinkai Action ===');
  // APIで直接フラッシュタイミング(相手スピリット疲労、ダンテクレオLv2)のテスト盤面をロードして検証
  // engine/test/CardPluginAndEffectsTest.kt と同等のテスト局面をセットアップ
  const flashTestBoard = {
    version: 1,
    session: 'verify_dantecleo_flash',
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

  // POST /api/load?room=verify_dantecleo_flash
  await page.evaluate(async (boardData) => {
    await fetch('/api/load?room=verify_dantecleo_flash', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(boardData)
    });
  }, flashTestBoard);

  // Playmat2 で verify_dantecleo_flash を開く
  await page.goto('http://localhost:8090/playmat2?room=verify_dantecleo_flash');
  await page.waitForTimeout(1500);

  const ss5 = path.join(ARTIFACT_DIR, 'playmat2_verify_step5_flash_timing.png');
  await page.screenshot({ path: ss5 });
  console.log('Saved Screenshot 5 (Flash Timing):', ss5);

  const flashState = await page.evaluate(() => {
    return {
      phase: document.querySelector('#step-badge')?.innerText || document.querySelector('#phase-badge')?.innerText,
      fieldCards: Array.from(document.querySelectorAll('#p1-field-grid .mat-card')).map(c => ({
        text: c.innerText.replace(/\s+/g, ' '),
        exhausted: c.classList.contains('exhausted')
      })),
      groups: Array.from(document.querySelectorAll('#action-list-accordion .accordion-item')).map(item => ({
        category: item.querySelector('.accordion-button')?.innerText.trim(),
        options: Array.from(item.querySelectorAll('.action-item, button')).map(b => b.innerText.trim())
      }))
    };
  });
  console.log('Flash State:', JSON.stringify(flashState, null, 2));

  // ダンテクレオの真界放フラッシュ効果をクリックして実行！
  console.log('=== [Step 6] Execute Dantecleo Lv2 Shinkai Flash Effect ===');
  const dantecleoFlashGroup = flashState.groups.find(g => g.category && g.category.includes('深巣ダンテクレオ') || g.category.includes('真界放'));
  console.log('Found Dantecleo Flash Group:', dantecleoFlashGroup);

  // フラッシュアクションボタンをクリック
  const flashBtn = await page.locator('#action-list-accordion button:has-text("真界放"), #action-list-accordion button:has-text("深巣ダンテクレオ"), #action-list-accordion .action-btn').first();
  if (await flashBtn.count() > 0) {
    await flashBtn.click();
    await page.waitForTimeout(1500);
  }

  const ss6 = path.join(ARTIFACT_DIR, 'playmat2_verify_step6_after_flash_effect.png');
  await page.screenshot({ path: ss6 });
  console.log('Saved Screenshot 6 (After Flash Effect):', ss6);

  const afterFlashField = await page.evaluate(() => {
    return {
      field: Array.from(document.querySelectorAll('#p1-field-grid .mat-card')).map(c => ({
        text: c.innerText.replace(/\s+/g, ' '),
        exhausted: c.classList.contains('exhausted')
      })),
      logLines: Array.from(document.querySelectorAll('#log-console .log-line, #chat-log .chat-msg')).map(l => l.innerText.trim()).slice(-5)
    };
  });
  console.log('After Flash Field State:', JSON.stringify(afterFlashField, null, 2));

  console.log('=== [Step 7] Error Check ===');
  console.log('Recorded JS Errors:', jsErrors);
  if (jsErrors.length > 0) {
    console.error('❌ JS Errors detected during run!');
  } else {
    console.log('✅ ZERO JS errors detected.');
  }

  await browser.close();
  console.log('Verification completed successfully!');
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
