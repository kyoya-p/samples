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

  page.on('console', msg => {
    if (msg.type() === 'error') console.log(`[PAGE ERROR] ${msg.text()}`);
  });
  page.on('pageerror', err => console.log(`[PAGE EXCEPTION] ${err.message}`));

  const roomId = 'test_enclosure_' + Date.now();
  console.log(`Navigating to http://localhost:8090/playmat2?room=${roomId} ...`);
  await page.goto(`http://localhost:8090/playmat2?room=${roomId}`, { waitUntil: 'networkidle' });
  await page.waitForSelector('#main-container', { timeout: 10000 });
  await page.waitForTimeout(1000);

  // Pick an active summon group
  const summonInfo = await page.evaluate(() => {
    const validGroup = window.current.groups.find(g => {
      const isSummonOrDeploy = (g.category || "").includes("召喚") || (g.category || "").includes("配置");
      return isSummonOrDeploy && !g.all_forbidden;
    });
    if (!validGroup) return null;
    const p = (window.current.player.player_id === 1) ? window.current.player : window.current.opponent;
    const card = p.hand.find(c => c.card_no === validGroup.card_no);
    if (!card) return null;
    window.startPendingSummon(card);
    return { name: card.name, cost: card.cost, requiredPayCost: window.pendingSummon?.requiredPayCost };
  });

  console.log('Summon started for:', JSON.stringify(summonInfo));

  await page.waitForTimeout(600);

  // Verify pending summon HUD
  const hud = await page.$('.pending-summon-hud');
  console.log('Pending summon HUD present:', !!hud);

  // Check trash enclosure
  const enclosure = await page.$('.trash-pending-pay-enclosure');
  console.log('trash-pending-pay-enclosure present:', !!enclosure);

  // Take screenshot 1: Reserve cores automatically placed into trash enclosure
  const savePath1 = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/trash_enclosure_auto_reserve.png';
  await page.screenshot({ path: savePath1 });
  console.log(`Saved screenshot 1 to ${savePath1}`);

  if (enclosure) {
    const paidGems = await page.$$('.trash-pending-pay-enclosure .pending-trash-gem');
    const emptySlots = await page.$$('.trash-pending-pay-enclosure .empty-shortage-slot');
    console.log(`Initial Enclosure: ${paidGems.length} paid cores, ${emptySlots.length} empty shortage slots.`);

    // Test: "その中のコアを選択したら元の場所に移動する"
    if (paidGems.length > 0) {
      console.log('Clicking 1st paid core inside the enclosure to return it to Reserve/donor...');
      await paidGems[0].click();
      await page.waitForTimeout(800);

      const paidAfterReturn = await page.$$('.trash-pending-pay-enclosure .pending-trash-gem');
      const emptyAfterReturn = await page.$$('.trash-pending-pay-enclosure .empty-shortage-slot');
      console.log(`After clicking enclosure core: ${paidAfterReturn.length} paid cores, ${emptyAfterReturn.length} empty shortage slots.`);

      // Screenshot 2: Core returned to Reserve, shortage slot created
      const savePath2 = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/trash_enclosure_returned_to_reserve.png';
      await page.screenshot({ path: savePath2 });
      console.log(`Saved screenshot 2 to ${savePath2}`);

      // Test: Clicking Reserve to place it back into Trash enclosure
      console.log('Clicking Reserve tray to re-allocate the core to Trash enclosure...');
      await page.click('#p1-reserve-tray');
      await page.waitForTimeout(800);

      const paidAfterRealloc = await page.$$('.trash-pending-pay-enclosure .pending-trash-gem');
      const emptyAfterRealloc = await page.$$('.trash-pending-pay-enclosure .empty-shortage-slot');
      console.log(`After clicking Reserve tray: ${paidAfterRealloc.length} paid cores, ${emptyAfterRealloc.length} empty shortage slots.`);

      // Screenshot 3: Re-allocated back
      const savePath3 = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/trash_enclosure_reallocated.png';
      await page.screenshot({ path: savePath3 });
      console.log(`Saved screenshot 3 to ${savePath3}`);
    }
  }

  await browser.close();
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
