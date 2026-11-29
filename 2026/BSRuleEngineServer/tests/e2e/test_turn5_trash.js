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

  console.log('Navigating to http://localhost:8090/playmat2 ...');
  await page.goto('http://localhost:8090/playmat2?room=playmat2', { waitUntil: 'networkidle' });
  await page.waitForTimeout(1000);

  // Trigger pending summon for Dantecleo (cost 3)
  const summonResult = await page.evaluate(() => {
    const p = (window.current.player.player_id === 1) ? window.current.player : window.current.opponent;
    const dantecleo = p.hand.find(h => h.name.includes("ダンテクレオ")) || p.hand[0];
    if (!dantecleo) return null;
    window.startPendingSummon(dantecleo);
    return {
      cardName: dantecleo.name,
      reqCost: window.pendingSummon?.requiredPayCost,
      allocatedCount: window.pendingSummon?.allocatedPayDonors?.length
    };
  });
  console.log('Summon result:', summonResult);
  await page.waitForTimeout(600);

  // Take screenshot 1: Initial summon showing enclosure with 3 empty shortage slots (since Reserve is 0)
  const shot1 = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/turn5_trash_enclosure_initial.png';
  await page.screenshot({ path: shot1 });
  console.log(`Saved screenshot 1 to ${shot1}`);

  // Click 1st field card to add core to trash enclosure
  let cards = await page.$$('#p1-field-grid .mat-card:not(.pending-card)');
  if (cards.length > 0) {
    console.log('Clicking 1st field card (水泡群域)...');
    await cards[0].click();
    await page.waitForTimeout(600);

    const paid1 = await page.$$('.trash-pending-pay-enclosure .pending-trash-gem');
    const empty1 = await page.$$('.trash-pending-pay-enclosure .empty-shortage-slot');
    console.log(`After 1st click: ${paid1.length} paid, ${empty1.length} shortage`);
  }

  // Click 2nd field card (パッファー)
  cards = await page.$$('#p1-field-grid .mat-card:not(.pending-card)');
  if (cards.length > 1) {
    console.log('Clicking 2nd field card (パッファー)...');
    await cards[1].click();
    await page.waitForTimeout(600);

    const paid2 = await page.$$('.trash-pending-pay-enclosure .pending-trash-gem');
    const empty2 = await page.$$('.trash-pending-pay-enclosure .empty-shortage-slot');
    console.log(`After 2nd click: ${paid2.length} paid, ${empty2.length} shortage`);
  }

  // Click 2nd field card again to fulfill the 3rd cost
  cards = await page.$$('#p1-field-grid .mat-card:not(.pending-card)');
  if (cards.length > 1) {
    console.log('Clicking 2nd field card (パッファー) again...');
    await cards[1].click();
    await page.waitForTimeout(600);

    const paid3 = await page.$$('.trash-pending-pay-enclosure .pending-trash-gem');
    const empty3 = await page.$$('.trash-pending-pay-enclosure .empty-shortage-slot');
    console.log(`After 3rd click: ${paid3.length} paid, ${empty3.length} shortage`);
  }

  // Take screenshot 2: After picking cores from field into trash enclosure (3 cores inside enclosure)
  const shot2 = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/turn5_trash_enclosure_filled_from_field.png';
  await page.screenshot({ path: shot2 });
  console.log(`Saved screenshot 2 to ${shot2}`);

  // Click a paid core inside enclosure to return it to the field card!
  const paidCores = await page.$$('.trash-pending-pay-enclosure .pending-trash-gem');
  if (paidCores.length > 0) {
    console.log('Clicking paid core inside trash enclosure to return it to the field card...');
    await paidCores[paidCores.length - 1].click();
    await page.waitForTimeout(600);

    const paidAfter = await page.$$('.trash-pending-pay-enclosure .pending-trash-gem');
    const emptyAfter = await page.$$('.trash-pending-pay-enclosure .empty-shortage-slot');
    console.log(`After returning core: ${paidAfter.length} paid, ${emptyAfter.length} shortage`);

    // Take screenshot 3: After returning core to field
    const shot3 = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/turn5_trash_enclosure_returned_to_field.png';
    await page.screenshot({ path: shot3 });
    console.log(`Saved screenshot 3 to ${shot3}`);
  }

  await browser.close();
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
