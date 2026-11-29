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

  page.on('console', msg => console.log('PAGE LOG:', msg.text()));
  page.on('pageerror', err => console.log('PAGE ERROR:', err.message));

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
    
    const quickOpts = Array.from(document.querySelectorAll('.btn-quick-opt'));
    const activeOpts = quickOpts.filter(b => b.classList.contains('active'));
    const ps = window.pendingSummon;
    
    // インスペクターの確認
    const inspName = document.querySelector('.inspector-card-name, #inspector .card-name, .inspector-meta h2, #inspector')?.innerText || '';

    return {
      card: dantecleo.name,
      inspectorText: inspName,
      totalQuickBtns: quickOpts.length,
      activeBtnsCount: activeOpts.length,
      activeBtnTexts: activeOpts.map(b => b.innerText.trim()),
      selectedOptionIndex: ps ? ps.selectedOptionIndex : null,
      allocPay: ps?.allocatedPayDonors?.length,
      reqCost: ps?.requiredPayCost,
      allocPlace: ps?.allocatedPlaceDonors?.length,
      reqPlace: ps?.requiredPlaceCores
    };
  });

  console.log('Initial pending summon results:', JSON.stringify(initResult, null, 2));

  // スクリーンショット保存
  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/turn5_why_fix_initial.png', fullPage: true });

  // パッファーのコアをクリックして3個支払いを完了させる
  console.log('Allocating 3 cores from puffer for payment...');
  const afterPayResult = await page.evaluate(() => {
    const p = (window.current.player.player_id === 1) ? window.current.player : window.current.opponent;
    const puffer = p.field.find(c => c.name.includes('パッファー'));
    if (puffer) {
      window.handlePendingSummonCardDonorClick(puffer.id || puffer.card_no, 'normal');
      window.handlePendingSummonCardDonorClick(puffer.id || puffer.card_no, 'normal');
      window.handlePendingSummonCardDonorClick(puffer.id || puffer.card_no, 'normal');
    }

    const quickOpts = Array.from(document.querySelectorAll('.btn-quick-opt'));
    const activeOpts = quickOpts.filter(b => b.classList.contains('active'));
    const ps = window.pendingSummon;

    return {
      activeBtnsCount: activeOpts.length,
      activeBtnTexts: activeOpts.map(b => b.innerText.trim()),
      allocPay: ps?.allocatedPayDonors?.length,
      reqCost: ps?.requiredPayCost,
      selectedOptionIndex: ps?.selectedOptionIndex
    };
  });

  console.log('After pay 3 cores results:', JSON.stringify(afterPayResult, null, 2));

  await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/turn5_why_fix_after_pay.png', fullPage: true });

  await browser.close();
  console.log('Test completed successfully.');
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
