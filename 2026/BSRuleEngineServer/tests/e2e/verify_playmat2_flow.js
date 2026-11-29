import { chromium } from 'playwright-core';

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

  const logs = [];
  const errors = [];
  page.on('console', msg => logs.push(`[${msg.type()}] ${msg.text()}`));
  page.on('pageerror', err => errors.push(err.message));

  console.log('=== [1] Playmat2 Page Load & Initial State Check ===');
  await page.goto('http://localhost:8090/playmat2?room=verify_playmat2');
  await page.waitForTimeout(1000);

  const initialCheck = await page.evaluate(() => {
    return {
      title: document.title,
      room: document.getElementById('room-badge')?.innerText,
      turn: document.getElementById('turn-badge')?.innerText,
      phase: document.getElementById('phase-badge')?.innerText,
      p1HandCount: document.querySelectorAll('#p1-hand .mat-card-hand').length,
      p1Life: document.querySelectorAll('#p1-life .life-gem').length,
      p1Reserve: document.getElementById('p1-reserve-count')?.innerText,
      actionListCount: document.querySelectorAll('#action-list .action-item-btn').length
    };
  });
  console.log('Initial state:', JSON.stringify(initialCheck, null, 2));

  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/verify_1_initial.png', fullPage: true });

  // === [2] 手札からのスピリット仮召喚・コスト支払い・維持コア指定 ===
  console.log('=== [2] Spirit Summon & Multi-Core Placement Check ===');
  const summonStart = await page.evaluate(() => {
    const p = current.player;
    // スピリット（例: パッファー または ラスヘッド）
    const card = p.hand.find(c => c.category === "SPIRIT");
    if (!card) return { error: 'No spirit in hand' };
    startPendingSummon(card);
    return {
      name: card.name,
      reqCost: pendingSummon?.requiredPayCost,
      reqPlace: pendingSummon?.requiredPlaceCores,
      step: pendingSummon?.step
    };
  });
  console.log('Summon started:', summonStart);
  await page.waitForTimeout(500);

  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/verify_2_summon_pending.png', fullPage: true });

  // Step 2 へ進む（リザーブコアから支払いが自動充足されている場合）
  await page.evaluate(() => {
    setPendingStep(2);
  });
  await page.waitForTimeout(300);

  // 確定ボタンを押して召喚
  await page.evaluate(() => {
    confirmPendingSummon();
  });
  await page.waitForTimeout(1000);

  const afterSummon = await page.evaluate(() => {
    const p = current.player;
    return {
      fieldCount: p.field.length,
      field: p.field.map(c => ({ name: c.name, seq: c.seq, lv: c.lv, cores: c.cores })),
      handCount: p.hand.length,
      reserve: p.reserve,
      trash: p.trash_cores
    };
  });
  console.log('After summon:', JSON.stringify(afterSummon, null, 2));

  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/verify_3_summoned.png', fullPage: true });

  // === [3] ステップ進行・アタック・フラッシュ効果検証 ===
  console.log('=== [3] Attack & Flash Timing Verification ===');
  // アタックステップへ進める（「メインステップ終了」をクリック）
  const endStepClicked = await page.evaluate(() => {
    const endBtn = Array.from(document.querySelectorAll('#action-list .action-item-btn')).find(b => b.innerText.includes('メインステップ終了'));
    if (endBtn) {
      endBtn.click();
      return true;
    }
    return false;
  });
  console.log('End main step clicked:', endStepClicked);
  await page.waitForTimeout(1000);

  const attackPhase = await page.evaluate(() => {
    return {
      phase: current.phase,
      groups: current.groups.map(g => g.category)
    };
  });
  console.log('In Attack Phase:', JSON.stringify(attackPhase, null, 2));

  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/verify_4_attack_step.png', fullPage: true });

  // アタックを実行してみる
  const attackDeclared = await page.evaluate(() => {
    const attackGroup = current.groups.find(g => g.category.includes('アタック'));
    if (attackGroup && attackGroup.options.length > 0) {
      doAct(attackGroup.options[0].index);
      return true;
    }
    return false;
  });
  console.log('Attack declared:', attackDeclared);
  await page.waitForTimeout(1000);

  // フラッシュタイミングの確認
  const flashTimingCheck = await page.evaluate(() => {
    return {
      phase: current.phase,
      turn: current.turn,
      activePlayer: current.active_player,
      groups: current.groups.map(g => ({
        category: g.category,
        optionsCount: g.options.length
      }))
    };
  });
  console.log('Flash Timing State:', JSON.stringify(flashTimingCheck, null, 2));

  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/verify_5_flash_timing.png', fullPage: true });

  console.log('JS Errors recorded during run:', errors);
  await browser.close();

  return {
    initialCheck,
    afterSummon,
    flashTimingCheck,
    errors
  };
}

main().then(res => {
  console.log('Verification completed successfully!');
}).catch(err => {
  console.error('Verification failed:', err);
  process.exit(1);
});
