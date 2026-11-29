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
  await page.goto('http://localhost:8090/playmat2', { waitUntil: 'networkidle' });
  await page.waitForTimeout(1000);

  const savePath = 'C:/Users/kyoya/.gemini/antigravity-cli/brain/e401e89a-ab5b-4491-9d5b-3c04a08d950e/orca_playmat2_screenshot.png';
  await page.screenshot({ path: savePath });
  console.log(`Saved screenshot to ${savePath}`);

  await browser.close();
}

main().catch(console.error);
