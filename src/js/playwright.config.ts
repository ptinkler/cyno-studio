import { defineConfig, devices } from '@playwright/test'
import { urls, WORKERS } from './e2e/ports'

// End-to-end tests: the real app (built frontend + Python API on a fresh data folder) against the mock providers
// (tests/mock_providers), driven in headless Chromium. `npm run e2e` (build first: `npm run build`).

export default defineConfig({
  testDir: 'e2e',
  // The mock providers and the app are started once for the run, and stopped after (see e2e/servers.ts)
  globalSetup: './e2e/servers.ts',
  // Each worker has its own app and mock (e2e/ports.ts); a file's tests run one at a time on them
  workers: WORKERS,
  fullyParallel: false,
  forbidOnly: !!process.env['CI'],
  retries: process.env['CI'] ? 1 : 0,
  snapshotPathTemplate: '{testDir}/visual/__screenshots__/{testFileName}/{arg}{ext}',
  expect: { toHaveScreenshot: { maxDiffPixelRatio: 0.002 } },
  reporter: process.env['CI'] ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: urls.app,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      testIgnore: 'visual/**',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1440, height: 900 },
        // CI uses the Chrome already on its runner, so there is no browser to download or start
        ...(process.env['E2E_BROWSER_CHANNEL'] ? { channel: process.env['E2E_BROWSER_CHANNEL'] } : {}),
      },
    },
    {
      // Screenshot comparisons: the browser comes from Playwright's Docker image so every machine renders alike: the
      // dev container is that image (E2E_LOCAL_BROWSER), CI starts it beside the job (scripts/visual-browser.sh)
      name: 'visual',
      workers: 1, // screenshots are sensitive to a busy machine
      testMatch: 'visual/**/*.spec.ts',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1440, height: 900 },
        ...(process.env['E2E_LOCAL_BROWSER'] ? {} : { connectOptions: { wsEndpoint: 'ws://127.0.0.1:3100/' } }),
      },
    },
  ],
})
