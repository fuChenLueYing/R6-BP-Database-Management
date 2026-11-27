import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { mkdir, writeFile } from 'node:fs/promises'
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

const participants = [
  { username: 'llj', password: 'UatLlj!2026', displayName: 'llj' },
  { username: 'nado', password: 'UatNado!2026', displayName: 'nado' },
] as const

for (const participant of participants) {
  test(`UAT analyst ${participant.displayName} completes a signed BP package`, async ({
    page,
  }) => {
    test.setTimeout(600_000)
    const startedAt = Date.now()
    const consoleErrors: string[] = []
    const pageErrors: string[] = []
    page.on('console', (message) => {
      if (message.type() === 'error') consoleErrors.push(message.text())
    })
    page.on('pageerror', (error) => pageErrors.push(error.message))

    await page.goto('/#/pre-match')
    await page.getByRole('button', { name: /API/ }).click()
    const dialog = page.getByRole('dialog', { name: '连接真实后端' })
    await dialog.getByLabel('账号', { exact: true }).fill(participant.username)
    await dialog.getByLabel('密码', { exact: true }).fill(participant.password)
    await dialog
      .getByRole('button', { name: '登录并连接', exact: true })
      .click()
    await expect(
      page.getByRole('button', { name: /API · analyst/ }),
    ).toBeVisible()
    await expect(
      page.getByRole('heading', { name: '赛前工作台' }),
    ).toBeVisible({ timeout: 20_000 })
    await selectFirstRecordedMatchup(page)
    await page.getByRole('button', { name: '防守', exact: true }).click()
    await page
      .getByRole('button', { name: '生成真实预测', exact: true })
      .click()
    await expect(page.getByText('真实 API 预测结果')).toBeVisible()

    await page.getByRole('button', { name: 'BP 决策台 LIVE', exact: true }).click()
    await completeCurrentBpPlan(page)
    await page
      .getByRole('button', { name: '签署 BP 计划', exact: true })
      .click()
    await page.getByRole('checkbox').check()
    await page
      .getByRole('button', { name: '确认签署', exact: true })
      .click()
    await expect(
      page.getByRole('button', { name: '计划已签署', exact: true }),
    ).toBeDisabled()

    const durationMs = Date.now() - startedAt
    expect(durationMs).toBeLessThan(600_000)
    expect(pageErrors).toEqual([])
    expect(consoleErrors).toEqual([])
    const evidenceDir = path.resolve('artifacts', 'acceptance', 'B15', 'uat')
    await mkdir(evidenceDir, { recursive: true })
    await page.screenshot({
      path: path.join(evidenceDir, `${participant.username}-signed-bp.png`),
      fullPage: false,
    })
    await writeFile(
      path.join(evidenceDir, `${participant.username}-automated-observation.json`),
      JSON.stringify(
        {
          participant: participant.displayName,
          role: 'analyst',
          execution_mode: 'playwright_uat_dry_run',
          human_attested: false,
          completed: true,
          duration_ms: durationMs,
          duration_limit_ms: 600_000,
          steps: [
            'login',
            'select_defense',
            'create_map_prediction',
            'complete_seven_bp_actions',
            'sign_immutable_decision',
          ],
          evidence: {
            signed_button_disabled: true,
            console_errors: consoleErrors,
            page_errors: pageErrors,
          },
          generated_at: new Date().toISOString(),
        },
        null,
        2,
      ),
      'utf8',
    )
  })
}
