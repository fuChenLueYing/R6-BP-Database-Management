import { chromium } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const evidenceDir = path.join(root, 'artifacts', 'acceptance', 'B17', 'native', 'ui')
await mkdir(evidenceDir, { recursive: true })

const browser = await chromium.launch({ channel: 'msedge', headless: true })
const context = await browser.newContext({
  ignoreHTTPSErrors: true,
  viewport: { width: 1440, height: 1000 },
})
const page = await context.newPage()
const consoleErrors = []
const pageErrors = []
page.on('console', (message) => {
  if (message.type() === 'error') consoleErrors.push(message.text())
})
page.on('pageerror', (error) => pageErrors.push(error.message))

await page.goto('https://127.0.0.1:8443/#/pre-match')
await page.getByRole('button', { name: /API/ }).click()
const dialog = page.getByRole('dialog', { name: '连接真实后端' })
await dialog.getByLabel('账号', { exact: true }).fill('analyst')
await dialog.getByLabel('密码', { exact: true }).fill('Analyst!2026')
await dialog.getByRole('button', { name: '登录并连接', exact: true }).click()
await page.getByRole('button', { name: /API · analyst/ }).waitFor()
await page.screenshot({
  path: path.join(evidenceDir, 'https-authenticated.png'),
  fullPage: false,
})
const title = await page.title()
await writeFile(
  path.join(evidenceDir, 'browser-check.json'),
  JSON.stringify(
    {
      generated_at: new Date().toISOString(),
      url: page.url(),
      title,
      authenticated: true,
      console_errors: consoleErrors,
      page_errors: pageErrors,
    },
    null,
    2,
  ),
  'utf8',
)
await browser.close()
console.log(JSON.stringify({ consoleErrors, pageErrors, title }))
