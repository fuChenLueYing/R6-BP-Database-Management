import { defineConfig } from '@playwright/test'
import path from 'node:path'

const e2eDatabasePath = path.resolve(
  'backend',
  '.e2e-data',
  'mapbp-e2e.db',
)
const e2eModelsPath = path.resolve('artifacts', 'e2e', 'models')
const backendPort = process.env.MAPBP_E2E_BACKEND_PORT ?? '8012'
const frontendPort = process.env.MAPBP_E2E_FRONTEND_PORT ?? '4181'

export default defineConfig({
  testDir: './e2e',
  testMatch: 'cross-browser.spec.ts',
  timeout: 120_000,
  fullyParallel: false,
  retries: 0,
  reporter: [
    ['list'],
    ['json', { outputFile: 'artifacts/e2e/cross-browser-results.json' }],
  ],
  use: {
    baseURL: `http://127.0.0.1:${frontendPort}`,
    headless: true,
    viewport: { width: 1440, height: 1000 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'edge',
      use: { channel: 'msedge' },
    },
    {
      name: 'chromium',
      use: { browserName: 'chromium' },
    },
    {
      name: 'firefox',
      use: { browserName: 'firefox' },
    },
  ],
  webServer: [
    {
      command: `.\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port ${backendPort}`,
      cwd: './backend',
      url: `http://127.0.0.1:${backendPort}/healthz`,
      env: {
        MAPBP_ENVIRONMENT: 'test',
        MAPBP_DATABASE_URL: `sqlite:///${e2eDatabasePath.replaceAll('\\', '/')}`,
        MAPBP_ARTIFACTS_DIR: e2eModelsPath,
        MAPBP_CORS_ORIGINS: `http://127.0.0.1:${frontendPort}`,
        MAPBP_SEED_DEMO_DATA: 'true',
        MAPBP_AUTO_CREATE_SCHEMA: 'true',
        MAPBP_LIQUIPEDIA_MODE: 'manual_only',
        MAPBP_LIQUIPEDIA_API_URL: '',
        MAPBP_LIQUIPEDIA_API_KEY: '',
      },
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: `node node_modules/vite/bin/vite.js --host 127.0.0.1 --port ${frontendPort}`,
      cwd: '.',
      url: `http://127.0.0.1:${frontendPort}`,
      env: {
        VITE_API_BASE_URL: `http://127.0.0.1:${backendPort}`,
      },
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
})
