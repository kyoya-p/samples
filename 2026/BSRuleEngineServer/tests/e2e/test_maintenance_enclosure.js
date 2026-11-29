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

  console.log('Navigating to http://localhost:8090/playmat2?room=playmat2 ...');
  await page.goto('http://localhost:8090/playmat2?room=playmat2');
  await page.waitForSelector('#p1-field-grid .mat-card', { timeout: 10000 });
  await page.waitForTimeout(500);

  // Trigger pending summon for Dantecleo (深巣ダンテクレオ)
  console.log('Starting pending summon for 深巣ダンテクレオ...');
  const initResult = await page.evaluate(() => {
    const p = (window.current.player.player_id === 1) ? window.current.player : window.current.opponent;
    const dantecleo = p.hand.find(h => h.name.includes("ダンテクレオ")) || p.hand[0];
    window.startPendingSummon(dantecleo);
    return {
      card: dantecleo.name,
      reqCost: window.pendingSummon?.requiredPayCost,
      reqPlace: window.pendingSummon?.requiredPlaceCores,
      allocPay: window.pendingSummon?.allocatedPayDonors?.length,
      allocPlace: window.pendingSummon?.allocatedPlaceDonors?.length
    };
  });
  console.log('Initial pending summon:', initResult);
  await page.waitForTimeout(600);

  // Step 1 Check:
  // 1. Trash enclosure has 3 empty slots, 0 paid
  const trashPaid = await page.$$('.trash-pending-pay-enclosure .pending-trash-gem');
  const trashEmpty = await page.$$('.trash-pending-pay-enclosure .empty-shortage-slot');
  console.log(`Trash enclosure: ${trashPaid.length} paid, ${trashEmpty.length} shortage slots.`);

  // 2. Pending card on field has orange enclosure with 1 empty slot (維持コア)
  const placeEnclosure = await page.$('.card-pending-place-enclosure');
  console.log('card-pending-place-enclosure present:', !!placeEnclosure);
  const placePaid = await page.$$('.card-pending-place-enclosure .pending-trash-gem');
  const placeEmpty = await page.$$('.card-pending-place-enclosure .empty-shortage-slot');
  console.log(`Place enclosure: ${placePaid.length} placed, ${placeEmpty.length} shortage slots.`);

  // 3. Field cards have all their cores intact!
  const fieldCoresInfo = await page.evaluate(() => {
    return Array.from(document.querySelectorAll('#p1-field-grid .mat-card:not(.pending-card)')).map(card => {
      const name = card.title || card.innerText;
      const gems = card.querySelectorAll('.card-cores-overlay .core-gem');
      const isVanished = card.classList.contains('card-preview-vanish');
      return { name, coreCount: gems.length, isVanished };
    });
  });
  console.log('Field cards initial state:', JSON.stringify(fieldCoresInfo, null, 2));

  // Save screenshot 1: Clean initial state with orange requirements on both trash and spirit
  const shot1 = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/turn5_clean_requirements.png';
  await page.screenshot({ path: shot1 });
  console.log(`Saved screenshot 1 to ${shot1}`);

  // Now, pay cost from #2 パッファー (has 3 cores)
  console.log('Clicking #2 パッファー to pay 3 cores...');
  let puffer = await page.$('#p1-field-grid .mat-card:nth-child(2)');
  await puffer.click();
  await page.waitForTimeout(400);

  puffer = await page.$('#p1-field-grid .mat-card:nth-child(2)');
  await puffer.click();
  await page.waitForTimeout(400);

  puffer = await page.$('#p1-field-grid .mat-card:nth-child(2)');
  await puffer.click();
  await page.waitForTimeout(400);

  const trashPaidAfter = await page.$$('.trash-pending-pay-enclosure .pending-trash-gem');
  console.log(`After paying 3 cores: ${trashPaidAfter.length} in trash enclosure.`);

  // Verify #1 水泡群域 STILL has its cores intact (not touched by maintenance!)
  const suihoGems = await page.evaluate(() => {
    const suiho = document.querySelector('#p1-field-grid .mat-card:nth-child(1)');
    return suiho.querySelectorAll('.card-cores-overlay .core-gem').length;
  });
  console.log(`#1 水泡群域 core count after paying cost: ${suihoGems} (should be 2)`);

  // Save screenshot 2: Cost paid, maintenance still pending as orange requirement
  const shot2 = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/turn5_cost_paid_maintenance_pending.png';
  await page.screenshot({ path: shot2 });
  console.log(`Saved screenshot 2 to ${shot2}`);

  // Advance to Step 2 (配置コア選択)
  console.log('Advancing to Step 2 (配置コア選択)...');
  await page.click('#btn-wizard-next');
  await page.waitForTimeout(400);

  // Click #1 水泡群域 to place 1 core into maintenance enclosure
  console.log('Clicking #1 水泡群域 to place maintenance core...');
  const suihoCard = await page.$('#p1-field-grid .mat-card:nth-child(1)');
  await suihoCard.click();
  await page.waitForTimeout(400);

  const placePaidAfter = await page.$$('.card-pending-place-enclosure .pending-trash-gem');
  const placeEmptyAfter = await page.$$('.card-pending-place-enclosure .empty-shortage-slot');
  console.log(`Maintenance enclosure after click: ${placePaidAfter.length} placed, ${placeEmptyAfter.length} shortage slots.`);

  const confirmBtnEnabled = await page.evaluate(() => {
    const btn = document.getElementById('btn-pending-confirm');
    return !btn.disabled && btn.classList.contains('enabled');
  });
  console.log('Confirm button enabled:', confirmBtnEnabled);

  // Save screenshot 3: Both complete, confirm button enabled
  const shot3 = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/turn5_maintenance_placed.png';
  await page.screenshot({ path: shot3 });
  console.log(`Saved screenshot 3 to ${shot3}`);

  // Return core: Click the core inside the maintenance enclosure!
  console.log('Clicking core inside maintenance enclosure to return it...');
  const placedGem = await page.$('.card-pending-place-enclosure .pending-trash-gem');
  await placedGem.click();
  await page.waitForTimeout(400);

  const placePaidReturned = await page.$$('.card-pending-place-enclosure .pending-trash-gem');
  const placeEmptyReturned = await page.$$('.card-pending-place-enclosure .empty-shortage-slot');
  console.log(`Maintenance enclosure after return: ${placePaidReturned.length} placed, ${placeEmptyReturned.length} shortage slots.`);

  // Save screenshot 4: Maintenance returned
  const shot4 = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/turn5_maintenance_returned.png';
  await page.screenshot({ path: shot4 });
  console.log(`Saved screenshot 4 to ${shot4}`);

  await browser.close();
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
