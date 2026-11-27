import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'

async function selectFirstRecordedMatchup(page: Page) {
  const eventSelect = page.getByLabel('赛前赛事')
  await expect
    .poll(async () => eventSelect.locator('option').count())
    .toBeGreaterThan(1)
  await eventSelect.selectOption({ index: 1 })
  const matchup = page.getByLabel('当前对阵')
  await expect
    .poll(async () => matchup.locator('option').count())
    .toBeGreaterThan(1)
  await matchup.selectOption({ index: 1 })
}

async function completeCurrentBpPlan(page: Page) {
  await expect(page.getByRole('heading', { name: 'BP 决策台' })).toBeVisible({
    timeout: 20_000,
  })
  for (let guard = 0; guard < 30; guard += 1) {
    const legalMap = page.locator('.legal-map:not([disabled])').first()
    if (await legalMap.isVisible().catch(() => false)) {
      await legalMap.click()
      continue
    }
    const sideChoice = page.getByRole('button', {
      name: /选择进攻方/,
    })
    if (await sideChoice.isVisible().catch(() => false)) {
      await sideChoice.click()
      continue
    }
    const autoDecider = page.locator('.auto-decider')
    if (await autoDecider.isVisible().catch(() => false)) {
      await autoDecider.click()
      return
    }
  }
  throw new Error('BP sequence did not reach an auto decider')
}

test('analyst prediction and print surfaces remain usable', async ({
  page,
  browserName,
}, testInfo) => {
  test.setTimeout(120_000)
  const consoleErrors: string[] = []
  const pageErrors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text())
  })
  page.on('pageerror', (error) => pageErrors.push(error.message))

  await page.goto('/#/pre-match')
  await expect(page).toHaveTitle(/赛前工作台/)
  await expect(page.getByRole('heading', { name: '赛前工作台' })).toBeVisible({
    timeout: 20_000,
  })
  await page.getByRole('button', { name: /API/ }).click()
  const dialog = page.getByRole('dialog', { name: '连接真实后端' })
  await dialog.getByLabel('账号', { exact: true }).fill('analyst')
  await dialog.getByLabel('密码', { exact: true }).fill('Analyst!2026')
  await dialog
    .getByRole('button', { name: '登录并连接', exact: true })
    .click()
  await selectFirstRecordedMatchup(page)
  await page
    .getByRole('button', { name: '生成真实预测', exact: true })
    .click()
  await expect(page.getByText('真实 API 预测结果')).toBeVisible()

  await page.getByRole('button', { name: 'BP 决策台 LIVE', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'BP 决策台' })).toBeVisible()
  await completeCurrentBpPlan(page)
  await expect(page.getByText('系列赛状态已完结')).toBeVisible()

  await page.emulateMedia({ media: 'print' })
  const evidenceDir = path.resolve('artifacts', 'acceptance', 'B15', 'print')
  await mkdir(evidenceDir, { recursive: true })
  const evidenceName = testInfo.project.name || browserName
  await page.screenshot({
    path: path.join(evidenceDir, `${evidenceName}-print.png`),
    fullPage: true,
  })
  if (testInfo.project.name === 'chromium') {
    await page.pdf({
      path: path.join(evidenceDir, `${evidenceName}-print.pdf`),
      format: 'A4',
      landscape: true,
      printBackground: true,
    })
  }
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  )
  expect(overflow).toBeLessThanOrEqual(1)
  expect(pageErrors).toEqual([])
  expect(consoleErrors).toEqual([])
})
