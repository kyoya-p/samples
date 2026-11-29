import { chromium } from 'playwright-core';

async function main() {
  const browser = await chromium.launch({
    headless: true,
    executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'
  });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });

  const consoleLogs = [];
  const errors = [];
  page.on('console', msg => {
    if (msg.type() === 'error') errors.push(`[Console Error] ${msg.text()}`);
    else consoleLogs.push(`[Console ${msg.type()}] ${msg.text()}`);
  });
  page.on('pageerror', err => errors.push(`[Page Error] ${err.message}`));

  console.log('Navigating to http://localhost:8090/playmat2 ...');
  await page.goto('http://localhost:8090/playmat2', { waitUntil: 'networkidle' });
  await page.waitForTimeout(1000);

  // Capture full screen
  const screenPath = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/current_screen_inspection.png';
  await page.screenshot({ path: screenPath });
  console.log(`Saved screenshot to ${screenPath}`);

  // Inspect DOM details
  const inspection = await page.evaluate(() => {
    const c = window.current;
    const unwantedBadges = Array.from(document.querySelectorAll('.card-badge-core, .vanish-overlay-badge')).map(el => el.outerHTML);
    const fieldCardsP1 = Array.from(document.querySelectorAll('#p1-field-grid .mat-card')).map(el => ({
      title: el.title,
      lv: el.querySelector('.card-badge-lv')?.textContent,
      bp: el.querySelector('.card-badge-bp')?.textContent,
      gemsNormal: el.querySelectorAll('.core-gem.normal').length,
      gemsSoul: el.querySelectorAll('.core-gem.soul').length,
      classes: el.className
    }));
    const fieldCardsP2 = Array.from(document.querySelectorAll('#p2-field-grid .mat-card')).map(el => ({
      title: el.title,
      lv: el.querySelector('.card-badge-lv')?.textContent,
      bp: el.querySelector('.card-badge-bp')?.textContent,
      gemsNormal: el.querySelectorAll('.core-gem.normal').length,
      gemsSoul: el.querySelectorAll('.core-gem.soul').length,
      classes: el.className
    }));
    const handCards = Array.from(document.querySelectorAll('#p1-hand-row .mat-card-hand')).map(el => ({
      name: el.querySelector('.hand-card-name')?.textContent,
      cost: el.querySelector('.hand-card-cost')?.textContent,
      canAct: el.classList.contains('can-act')
    }));
    const actionItems = Array.from(document.querySelectorAll('.action-item-btn')).map(el => ({
      text: el.innerText.replace(/\s+/g, ' ').trim()
    }));

    return {
      turn: c?.turn,
      phase: c?.phase,
      step: c?.step,
      active_player: c?.active_player,
      choosing_player: c?.choosing_player,
      winner: c?.winner,
      unwantedBadgesCount: unwantedBadges.length,
      fieldCardsP1,
      fieldCardsP2,
      handCount: handCards.length,
      handCards,
      actionCount: actionItems.length,
      sampleActions: actionItems.slice(0, 5),
      winnerBannerVisible: !document.querySelector('#winner-banner')?.classList.contains('hidden')
    };
  });

  console.log('Inspection Result:', JSON.stringify(inspection, null, 2));
  console.log('Errors:', errors);

  await browser.close();
}

main().catch(console.error);
