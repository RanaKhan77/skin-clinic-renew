import { defineConfig } from '@playwright/test'

// Browser checks at the three widths of TR-FE-07. Needs the API (8030) and the screens (5180)
// running, and a signed-in test account in E2E_LOGIN / E2E_PASSWORD (invented data only).
export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  outputDir: './test-results',
  timeout: 30_000,
  workers: 1, // one shared test account, and a light load on developer machines
  reporter: [['list']],
  use: { baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5180', trace: 'retain-on-failure' },
  projects: [
    { name: 'desktop', use: { browserName: 'chromium', viewport: { width: 1440, height: 900 } } },
    { name: 'tablet', use: { browserName: 'chromium', viewport: { width: 1024, height: 768 }, hasTouch: true } },
    { name: 'mobile', use: { browserName: 'chromium', viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true } },
  ],
})
