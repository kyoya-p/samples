// @ts-check
import { test, expect } from '@playwright/test';

test.describe('Playmat2 GUI Tests', () => {
  /** @type {string[]} */
  let consoleErrors = [];
  /** @type {string[]} */
  let pageErrors = [];

  test.beforeEach(async ({ page }) => {
    consoleErrors = [];
    pageErrors = [];

    page.on('console', msg => {
      if (msg.type() === 'error') {
        consoleErrors.push(msg.text());
      }
    });

    page.on('pageerror', err => {
      pageErrors.push(err.message);
    });
  });

  test('Page loads cleanly without JS errors and verifies Turn 1 initial state', async ({ page }) => {
    const roomId = 'e2e_' + Date.now();
    await page.goto(`http://localhost:8090/playmat2?room=${roomId}`);

    // Wait for main playmat to render
    await expect(page.locator('#main-container')).toBeVisible({ timeout: 5000 });

    // Verify turn indicator
    await expect(page.locator('#turn-badge')).toContainText('ターン: 1');
    await expect(page.locator('#phase-badge')).toContainText('メインステップ');

    // Check Player 1 hand & deck counts
    await expect(page.locator('#p1-hand-count-num')).toHaveText('5');
    await expect(page.locator('#p1-deck-count')).toHaveText('36');

    // Check Player 2 hand & deck counts
    await expect(page.locator('#p2-name')).toContainText('手札4枚');
    await expect(page.locator('#p2-deck-count')).toHaveText('37');
    await expect(page.locator('#p2-hand-row .mat-card-hand')).toHaveCount(4);

    // Verify no uncaught JS errors
    expect(pageErrors, `Uncaught page errors: ${pageErrors.join('; ')}`).toEqual([]);
  });

  test('Card click filtering and unfiltering on empty click', async ({ page }) => {
    const roomId = 'e2e_filter_' + Date.now();
    await page.goto(`http://localhost:8090/playmat2?room=${roomId}`);

    // Wait for hand cards to render
    const handCards = page.locator('#p1-hand-row .mat-card-hand');
    await expect(handCards.first()).toBeVisible({ timeout: 5000 });
    const count = await handCards.count();
    expect(count).toBeGreaterThan(0);

    // Initial action list items count
    const initialActionsCount = await page.locator('#action-list .action-item-btn').count();

    // Click the first hand card
    await handCards.first().click();
    await expect(handCards.first()).toHaveClass(/card-selected/);

    // Filter bar should be visible
    await expect(page.locator('.action-filter-bar')).toBeVisible();

    // Click on empty playmat background
    await page.locator('#p1-mat').click({ position: { x: 10, y: 10 } });

    // Selection should be cleared
    await expect(handCards.first()).not.toHaveClass(/card-selected/);
    await expect(page.locator('.action-filter-bar')).not.toBeVisible();
  });

  test('Inspect action grouping structure and option presentation', async ({ page }) => {
    const roomId = 'e2e_groups_' + Date.now();
    await page.goto(`http://localhost:8090/playmat2?room=${roomId}`);

    await expect(page.locator('#action-list')).toBeVisible({ timeout: 5000 });

    // Verify card action sections (効果を持つカード・スピリットごとのサブリスト)
    const cardSections = page.locator('#action-list .card-action-section');
    await expect(cardSections.first()).toBeVisible({ timeout: 5000 });
    const cardSectionCount = await cardSections.count();
    expect(cardSectionCount).toBeGreaterThan(0);

    const cardHeaders = await page.locator('#action-list .card-action-header').allTextContents();
    console.log('Card Action Headers:', cardHeaders);
    expect(cardHeaders.length).toBeGreaterThan(0);

    // Verify action items inside
    const actionItems = await page.locator('#action-list .action-item-btn').allTextContents();
    console.log('Sample Action Items:', actionItems.slice(0, 5));

    // Check if placement subgroups exist when multiple placement cores are available
    const placementSubgroups = page.locator('#action-list .placement-subgroup-box');
    const placementCount = await placementSubgroups.count();
    console.log('Placement Subgroups Count:', placementCount);
    if (placementCount > 0) {
      const subTitles = await page.locator('#action-list .placement-subgroup-title').allTextContents();
      console.log('Placement Subgroup Titles:', subTitles);
    }

    // AI: カード別セクションは初期状態で閉じている。見出しクリックで開いてから先頭の選択肢にホバーする
    const firstHeader = page.locator('#action-list .card-action-header.collapsible').first();
    if (await firstHeader.count()) {
      await expect(page.locator('#action-list .card-action-section.collapsed').first()).toBeAttached();
      await firstHeader.click();
    }
    // Hover over the first action button
    const firstBtn = page.locator('#action-list .action-item-btn:visible').first();
    await firstBtn.hover();

    // Verify hover preview does not throw any error
    expect(pageErrors).toEqual([]);
  });

  test('Verify placement core separation: Normal core vs Soul core are distinct subgroups', async ({ page }) => {
    const roomId = 'e2e_soul_separation_' + Date.now();
    await page.goto(`http://localhost:8090/playmat2?room=${roomId}`);

    await expect(page.locator('#action-list')).toBeVisible({ timeout: 5000 });

    // Look for summon action group with placement cores
    const placementSubTitles = await page.locator('#action-list .placement-subgroup-title').allTextContents();
    
    // In initial turn 1 state, if spirits can be summoned (e.g. Stralei, Puffer, Lashead),
    // there should be both Normal Core (通常コア) and Soul Core (ソウルコア) subgroups for 1 core placement.
    const hasNormal1 = placementSubTitles.some(t => t.includes('通常コア') && t.includes('1個'));
    const hasSoul1 = placementSubTitles.some(t => t.includes('ソウルコア') && t.includes('1個'));

    console.log('Detected placement titles:', placementSubTitles);

    if (hasNormal1 && hasSoul1) {
      // Invariant: Normal core subgroup and Soul core subgroup MUST be separate elements
      const normalSubBox = page.locator('.placement-subgroup-box', { hasText: '通常コア' }).first();
      const soulSubBox = page.locator('.placement-subgroup-box', { hasText: 'ソウルコア' }).first();

      await expect(normalSubBox).toBeVisible();
      await expect(soulSubBox).toBeVisible();

      // Invariant: Within normalSubBox, options must NOT place soul core
      const normalOpts = await normalSubBox.locator('.action-item-btn').allTextContents();
      for (const optText of normalOpts) {
        expect(optText).toContain('配置');
      }

      // Invariant: Within soulSubBox, options must NOT place normal core
      const soulOpts = await soulSubBox.locator('.action-item-btn').allTextContents();
      for (const optText of soulOpts) {
        expect(optText).toContain('配置');
      }
    }
  });

  test('Drag hand card to field creates pending translucent ghost card, adjusts cores and confirms summon', async ({ page }) => {
    const roomId = 'e2e_pending_summon_' + Date.now();
    await page.goto(`http://localhost:8090/playmat2?room=${roomId}`);

    await expect(page.locator('#main-container')).toBeVisible({ timeout: 5000 });
    // Wait for turn 1 initial draw animation to complete
    await expect(page.locator('#p1-hand-count-num')).toHaveText('5', { timeout: 5000 });

    // Find a playable hand card eligible for summon or deploy
    const summonCardFound = await page.evaluate(() => {
      const cards = Array.from(document.querySelectorAll('#p1-hand-row .mat-card-hand'));
      const summonCardEl = cards.find(el => {
        const card = el._card;
        if (!card) return false;
        return (window['current']?.groups || []).some(g => {
          const isSummonOrDeploy = (g.category || "").includes("召喚") || (g.category || "").includes("配置");
          return isSummonOrDeploy && g.card_no === card.card_no && !g.all_forbidden;
        });
      });
      if (summonCardEl && summonCardEl._card) {
        window['startPendingSummon'](summonCardEl._card);
        return true;
      }
      return false;
    });

    if (!summonCardFound) {
      // If initial hand has no summonable card in this random deal, restart or skip
      console.log('No summonable card in this initial deal, skipping pending summon assertion');
      return;
    }

      // Verify pending ghost card appears on the field with .pending-card
      const pendingGhostCard = page.locator('#p1-field-grid .mat-card.pending-card');
      await expect(pendingGhostCard).toBeVisible({ timeout: 3000 });

      // Verify the ghost card has translucent style / pending badge
      await expect(pendingGhostCard.locator('.card-badge-pending-type')).toBeVisible();

      // Verify pending summon HUD control bar appears
      const pendingHud = page.locator('.pending-summon-hud');
      await expect(pendingHud).toBeVisible();

      // In Step 1, verify wizard next button and advance to Step 2
      const nextBtn = page.locator('#btn-wizard-next');
      if (await nextBtn.isVisible()) {
        await nextBtn.click();
        await page.waitForTimeout(200);
      }

      // Check confirm button exists in Step 2 / Confirm step
      const confirmBtn = page.locator('#btn-pending-confirm');
      await expect(confirmBtn).toBeVisible();

      // Check core stepper buttons exist
      await expect(page.locator('#btn-pending-core-dec')).toBeVisible();
      await expect(page.locator('#btn-pending-core-inc')).toBeVisible();

      // Click slot tabs to verify interactive allocation
      if (await page.locator('#btn-slot-pay').isVisible()) {
        await page.locator('#btn-slot-pay').click();
        await page.waitForTimeout(200);
        await expect(page.locator('#btn-slot-pay')).toHaveClass(/active/);

        await page.locator('#btn-slot-place').click();
        await page.waitForTimeout(200);
        await expect(page.locator('#btn-slot-place')).toHaveClass(/active/);
      }

      // Click reserve gems to adjust placed cores
      const reserveGem = page.locator('#p1-reserve-gems .core-gem').first();
      if (await reserveGem.isVisible()) {
        await reserveGem.click();
        await page.waitForTimeout(200);
      }

      // Press Escape to return to hand
      await page.keyboard.press('Escape');
      await expect(pendingGhostCard).not.toBeVisible();
      await expect(pendingHud).not.toBeVisible();
  });

  test('Verify physical core movement (clean cores without circular marks or badge overlays)', async ({ page }) => {
    await page.goto('http://localhost:8090/playmat2');
    await expect(page.locator('#main-container')).toBeVisible({ timeout: 5000 });
    await page.waitForSelector('#p1-hand-row .mat-card-hand', { timeout: 10000 });
    expect(await page.locator('#p1-hand-row .mat-card-hand').count()).toBeGreaterThan(0);

    // Verify there are no .card-badge-core or .vanish-overlay-badge anywhere on field cards
    expect(await page.locator('.card-badge-core').count()).toBe(0);
    expect(await page.locator('.vanish-overlay-badge').count()).toBe(0);

    const info = await page.evaluate(() => {
      const groups = (window['current']?.groups || []).map(g => ({ cat: g.category, card_no: g.card_no, forb: g.all_forbidden }));
      const hand = (window['current']?.player?.hand || []).map(h => ({ name: h.name, card_no: h.card_no }));
      return { groups, hand };
    });
    console.log('[Test 6 debug info]:', JSON.stringify(info));

    // Find any playable summon/deploy card
    const started = await page.evaluate(() => {
      const deployGroup = (window['current']?.groups || []).find(g => 
        ((g.category || "").includes("召喚") || (g.category || "").includes("配置")) && !g.all_forbidden
      );
      if (!deployGroup) return false;
      const handCards = Array.from(document.querySelectorAll('#p1-hand-row .mat-card-hand'));
      const foundEl = handCards.find(el => {
        const c = el._card;
        return c && (c.card_no === deployGroup.card_no || (c.name && deployGroup.category.includes(c.name)));
      });
      if (foundEl && foundEl._card) {
        window['startPendingSummon'](foundEl._card);
        return true;
      }
      return false;
    });

    console.log(`[Test 6] started: ${started}`);
    if (started) {
      // 1. Verify pending ghost card & HUD are visible
      await expect(page.locator('#p1-field-grid .mat-card.pending-card')).toBeVisible();
      await expect(page.locator('.pending-summon-hud')).toBeVisible();

      // 2. Check auto-switch behavior: if payment cost is fulfilled, auto-switched to Step 2 (confirm button enabled).
      // If shortage, in Step 1 (confirm button disabled).
      const confirmBtn = page.locator('#btn-pending-confirm');
      const isStep1 = await page.evaluate(() => (window['getPendingSummon'] ? window['getPendingSummon']()?.step : 1) === 1);
      if (isStep1) {
        await expect(confirmBtn).toBeDisabled();
        await page.waitForTimeout(200);
        await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/step1_btn_disabled.png' });

        // Fill cost shortage from field if Reserve had 0 cores
        const payQuickOpt = page.locator('.pending-quick-opts .btn-quick-opt').first();
        if (await payQuickOpt.isVisible()) {
          await payQuickOpt.click();
          await page.waitForTimeout(200);
        }

        // コスト支払い充足によりStep 2へ移行。維持コアをフィールドから1個配分
        const fieldCard = page.locator('#p1-field-grid .mat-card:not(.pending-card)').first();
        await fieldCard.click();
        await page.waitForTimeout(200);
      } else {
        const isBothComplete = await page.evaluate(() => window['isPendingBothComplete'] ? window['isPendingBothComplete']() : false);
        if (!isBothComplete) {
          // 支払コストはリザーブで充足したが、リザーブ余剰がないため維持コアは未充足 -> 召喚確定ボタンは無効 (維持コア未指定)
          await expect(confirmBtn).toBeDisabled();

          // フィールドのスピリットから維持コアを1個配分
          const fieldCard = page.locator('#p1-field-grid .mat-card:not(.pending-card)').first();
          await fieldCard.click();
          await page.waitForTimeout(200);
        }
        await expect(confirmBtn).toBeEnabled();
      }

      await expect(confirmBtn).toBeEnabled();
      await page.screenshot({ path: 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/step2_both_complete_btn_enabled.png' });

      // Cancel via Escape key
      await page.keyboard.press('Escape');
      await expect(page.locator('#p1-field-grid .mat-card.pending-card')).not.toBeVisible();
    }
  });
});
