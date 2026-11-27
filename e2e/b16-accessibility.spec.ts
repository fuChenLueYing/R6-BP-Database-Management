import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
import path from 'node:path'

const evidenceDir = path.resolve('artifacts', 'acceptance', 'B16', 'a11y')

test('desktop and mobile API surfaces meet automated accessibility checks', async ({ page }) => {
  test.setTimeout(120_000)
  const consoleErrors: string[] = []
  const pageErrors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text())
  })
  page.on('pageerror', (error) => pageErrors.push(error.message))
  await mkdir(evidenceDir, { recursive: true })

  await page.goto('/#/pre-match')
  await expect(page).toHaveTitle(/赛前工作台/)
  await expect(page.getByRole('heading', { name: '赛前工作台' })).toBeVisible({
    timeout: 20_000,
  })
  const desktop = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()

  const trigger = page.getByRole('button', { name: /API/ }).first()
  await trigger.click()
  const dialog = page.getByRole('dialog', { name: '连接真实后端' })
  await expect(dialog).toBeVisible()
  await expect
    .poll(() =>
      page.evaluate(() => {
        const current = document.activeElement
        return current instanceof HTMLElement &&
          Boolean(current.closest('[role="dialog"]'))
      }),
    )
    .toBe(true)
  await page.keyboard.press('Shift+Tab')
  await expect
    .poll(() =>
      page.evaluate(() => {
        const current = document.activeElement
        return current instanceof HTMLElement &&
          Boolean(current.closest('[role="dialog"]'))
      }),
    )
    .toBe(true)
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(trigger).toBeFocused()

  const duplicateIds = await page.evaluate(() => {
    const seen = new Set<string>()
    const duplicates: string[] = []
    for (const node of document.querySelectorAll<HTMLElement>('[id]')) {
      if (seen.has(node.id)) duplicates.push(node.id)
      seen.add(node.id)
    }
    return duplicates
  })
  expect(duplicateIds).toEqual([])

  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: '打开导航' }).click()
  await page.getByRole('button', { name: '战术知识库', exact: true }).click()
  await expect(page).toHaveTitle(/战术知识库/)
  const mobile = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()

  const seriousViolations = [...desktop.violations, ...mobile.violations].filter(
    (violation) => violation.impact === 'serious' || violation.impact === 'critical',
  )
  await writeFile(
    path.join(evidenceDir, 'axe-results.json'),
    JSON.stringify(
      {
        generated_at: new Date().toISOString(),
        browser_not_available_fallback: 'Playwright with axe-core',
        desktop,
        mobile,
        serious_or_critical: seriousViolations,
        console_errors: consoleErrors,
        page_errors: pageErrors,
      },
      null,
      2,
    ),
    'utf8',
  )
  await writeFile(
    path.join(evidenceDir, 'axe-summary.json'),
    JSON.stringify(
      {
        generated_at: new Date().toISOString(),
        desktop_violations: desktop.violations.length,
        mobile_violations: mobile.violations.length,
        serious_or_critical: seriousViolations.length,
        console_errors: consoleErrors.length,
        page_errors: pageErrors.length,
        passed: seriousViolations.length === 0 && consoleErrors.length === 0 && pageErrors.length === 0,
      },
      null,
      2,
    ),
    'utf8',
  )
  await page.screenshot({
    path: path.join(evidenceDir, 'mobile-tactics.png'),
    fullPage: false,
  })
  expect(seriousViolations).toEqual([])
  expect(consoleErrors).toEqual([])
  expect(pageErrors).toEqual([])
})

test('backend outage is injected without blanking the application', async ({ page }) => {
  await page.route('**/healthz', (route) => route.abort('failed'))
  await page.route('**/api/v1/auth/login', (route) => route.abort('failed'))
  await page.goto('/#/pre-match')
  await expect(page.getByRole('heading', { name: '赛前工作台' })).toBeVisible()
  await expect(page.getByText('API 离线', { exact: true }).first()).toBeVisible()
  await page.getByRole('button', { name: /API/ }).first().click()
  const dialog = page.getByRole('dialog', { name: '连接真实后端' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByText('FastAPI 离线', { exact: true })).toBeVisible()
  await dialog.getByLabel('账号', { exact: true }).fill('analyst')
  await dialog.getByLabel('密码', { exact: true }).fill('Analyst!2026')
  await dialog.getByRole('button', { name: '登录并连接', exact: true }).click()
  await expect(dialog.getByText('连接失败', { exact: true })).toBeVisible()
  await expect(page.locator('vite-error-overlay')).toHaveCount(0)
  await mkdir(evidenceDir, { recursive: true })
  await page.screenshot({
    path: path.join(evidenceDir, 'backend-outage.png'),
    fullPage: false,
  })
})
