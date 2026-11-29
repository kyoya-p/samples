import { chromium } from 'playwright-core';

async function main() {
  const browser = await chromium.launch({
    headless: true,
    executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'
  });
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  const page = await context.newPage();

  const consoleLogs = [];
  const errors = [];

  page.on('console', msg => {
    const text = msg.text();
    if (msg.type() === 'error') {
      errors.push(`[Console Error] ${text}`);
      console.log(`[PAGE ERROR] ${text}`);
    }
  });

  page.on('pageerror', err => {
    errors.push(`[Page Error] ${err.message}`);
    console.log(`[PAGE EXCEPTION] ${err.message}`);
  });

  const roomId = 'fullgame_' + Date.now();
  console.log(`Starting full test game in room: ${roomId}`);
  await page.goto(`http://localhost:8090/playmat2?room=${roomId}`, { waitUntil: 'networkidle' });

  // Wait for initial render
  await page.waitForSelector('#main-container');

  // Verify initial unwanted badges
  const unwantedInitial = await page.evaluate(() => {
    return document.querySelectorAll('.card-badge-core, .vanish-overlay-badge').length;
  });
  console.log(`Unwanted badges count initially: ${unwantedInitial}`);

  // Enable autoplay for both players
  await page.check('#auto-p1');
  await page.check('#auto-p2');
  console.log('Autoplay enabled for P1 and P2');

  const startTime = Date.now();
  let lastTurn = 0;
  let lastPhase = '';
  let stepCount = 0;
  let isGameOver = false;
  let winner = null;
  let stuckCounter = 0;
  let lastStateSignature = '';
  let maxTurnsObserved = 0;

  // Let game run
  while (Date.now() - startTime < 90000) { // up to 90 seconds
    const gameState = await page.evaluate(() => {
      if (!window.current) return null;
      const c = window.current;
      return {
        turn: c.turn,
        phase: c.phase,
        step: c.step,
        active_player: c.active_player,
        choosing_player: c.choosing_player,
        winner: c.winner,
        p1_life: c.player ? (c.player.player_id === 1 ? c.player.life : c.opponent?.life) : null,
        p2_life: c.player ? (c.player.player_id === 2 ? c.player.life : c.opponent?.life) : null,
        p1_field_count: (c.player?.player_id === 1 ? c.player.field : c.opponent?.field)?.length || 0,
        p2_field_count: (c.player?.player_id === 2 ? c.player.field : c.opponent?.field)?.length || 0,
        groups_count: c.groups ? c.groups.length : 0,
        n_forbidden: c.n_forbidden,
        can_act: c.can_act
      };
    });

    if (gameState) {
      stepCount++;
      maxTurnsObserved = Math.max(maxTurnsObserved, gameState.turn || 0);
      const sig = `${gameState.turn}-${gameState.step}-${gameState.phase}-${gameState.choosing_player}-${gameState.p1_life}-${gameState.p2_life}-${gameState.p1_field_count}-${gameState.p2_field_count}`;
      if (sig === lastStateSignature) {
        stuckCounter++;
      } else {
        stuckCounter = 0;
        lastStateSignature = sig;
      }

      if (gameState.turn !== lastTurn || gameState.phase !== lastPhase) {
        console.log(`[Turn ${gameState.turn}] Phase: ${gameState.phase || 'N/A'}, Step: ${gameState.step || 'N/A'}, P1 Life: ${gameState.p1_life}, P2 Life: ${gameState.p2_life}, P1 Field: ${gameState.p1_field_count}, P2 Field: ${gameState.p2_field_count}`);
        lastTurn = gameState.turn;
        lastPhase = gameState.phase;
      }

      if (gameState.winner != null) {
        isGameOver = true;
        winner = gameState.winner;
        console.log(`\n🎉 GAME OVER! Winner is Player ${winner} at Turn ${gameState.turn}! 🎉`);
        break;
      }

      if (stuckCounter > 25) {
        console.warn(`WARNING: Game appears stuck for 25 checks on state: ${sig}`);
        const currentData = await page.evaluate(() => {
          return {
            choosing: window.current?.choosing_player,
            can_act: window.current?.can_act,
            groups: window.current?.groups?.map(g => ({ cat: g.category, optsCount: g.options?.length })),
            n_eval: window.current?.n_eval,
            n_idx: window.current?.n_index,
            n_desc: window.current?.n_description,
            n_forbidden: window.current?.n_forbidden
          };
        });
        console.log('Stuck diagnostic:', JSON.stringify(currentData, null, 2));
        break;
      }
    }

    await page.waitForTimeout(400);
  }

  // Check victory screen or final screen
  await page.waitForTimeout(1000);
  const bannerVisible = await page.isVisible('#winner-banner').catch(() => false);
  console.log(`Winner banner visible: ${bannerVisible}`);

  // Check if any unwanted badges ever existed on field cards
  const unwantedBadgesEnd = await page.evaluate(() => {
    return document.querySelectorAll('.card-badge-core, .vanish-overlay-badge').length;
  });
  console.log(`Unwanted badges count at end: ${unwantedBadgesEnd}`);

  const screenshotPath = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/full_game_play_result.png';
  await page.screenshot({ path: screenshotPath });
  console.log(`Screenshot saved to ${screenshotPath}`);

  console.log('\n--- Full Game Test Report ---');
  console.log(`Game Finished Normally: ${isGameOver}`);
  console.log(`Turns reached: ${maxTurnsObserved}`);
  console.log(`Winner: ${winner ? `Player ${winner}` : 'None (Incomplete / Stuck)'}`);
  console.log(`Page Errors: ${errors.length}`);
  if (errors.length > 0) {
    console.log('Errors encountered:', errors);
  }

  await browser.close();
}

main().catch(err => {
  console.error('Fatal error running full game test:', err);
  process.exit(1);
});
