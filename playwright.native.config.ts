import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  testMatch: 'core-flow.spec.ts',
  timeout: 120_000,
  fullyParallel: false,
  retries: 0,
  reporter: [
    ['list'],
    ['json', { outputFile: 'artifacts/acceptance/B17/native/e2e-results.json' }],
  ],
  use: {
    baseURL: 'https://127.0.0.1:8443',
    channel: 'msedge',
    headless: true,
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1000 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
})
