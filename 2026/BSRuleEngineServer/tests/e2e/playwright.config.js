// @ts-check
import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './',
  timeout: 15000,
  use: {
    baseURL: 'http://localhost:8090',
    browserName: 'chromium',
    channel: 'chrome',
    headless: true,
  },
});
