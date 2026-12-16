import { defineConfig } from '@playwright/test'

// Browser checks at the widths of TR-FE-07. Needs the API (8030) and the screens (5180)
// running, and a signed-in test account in E2E_LOGIN / E2E_PASSWORD (invented data only).
//
// Product Owner decision (issue #11, 15 Dec 2026): during development only the desktop width
// runs by default; tablet is tested in one later pass and mobile web is paused (a separate
// mobile app is planned). E2E_WIDTHS chooses the widths: "desktop" (default), a comma list
// such as "desktop,tablet", or "all".
const WIDTHS = [
  { name: 'desktop', use: { browserName: 'chromium' as const, viewport: { width: 1440, height: 900 } } },
  { name: 'tablet', use: { browserName: 'chromium' as const, viewport: { width: 1024, height: 768 }, hasTouch: true } },
  { name: 'mobile', use: { browserName: 'chromium' as const, viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true } },
]
const chosen = (process.env.E2E_WIDTHS ?? 'desktop').split(',').map((w) => w.trim().toLowerCase())
const projects = chosen.includes('all') ? WIDTHS : WIDTHS.filter((w) => chosen.includes(w.name))
if (projects.length === 0) throw new Error(`E2E_WIDTHS has no known width: ${process.env.E2E_WIDTHS}`)

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  outputDir: './test-results',
  timeout: 30_000,
  workers: 1, // one shared test account, and a light load on developer machines
  reporter: [['list']],
  use: { baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5180', trace: 'retain-on-failure' },
  projects,
})
