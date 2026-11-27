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

test('analyst can connect, load API data, and create a prediction', async ({ page }) => {
  await page.goto('/#/pre-match')
  await expect(page.getByRole('heading', { name: '赛前工作台' })).toBeVisible({
    timeout: 20_000,
  })
  await page.getByRole('button', { name: /API/ }).click()
  const dialog = page.getByRole('dialog', { name: '连接真实后端' })
  await expect(dialog).toBeVisible()
  await dialog.getByLabel('账号', { exact: true }).fill('analyst')
  await dialog.getByLabel('密码', { exact: true }).fill('Analyst!2026')
  await dialog.getByRole('button', { name: '登录并连接', exact: true }).click()
  await expect(page.getByRole('button', { name: /API · analyst/ })).toBeVisible()
  await selectFirstRecordedMatchup(page)
  await page.getByRole('button', { name: '防守', exact: true }).click()
  await page.getByRole('button', { name: '生成真实预测', exact: true }).click()
  await expect(page.getByText('真实 API 预测结果')).toBeVisible()
  await expect(page.locator('.callout-info').filter({ hasText: '真实 API 预测结果' })).toContainText(
    '条件概率',
  )

  await page.getByRole('button', { name: '赛事队伍库', exact: true }).click()
  await expect(page.getByText('API 实时', { exact: true })).toBeVisible()

  await page.getByRole('button', { name: /审核队列/ }).click()
  await expect(page.getByText(/项待审核.*API/)).toBeVisible()
  await expect(page.getByRole('button', { name: '接受并发布', exact: true })).toBeEnabled()

  await page.getByRole('button', { name: '数据与快照', exact: true }).click()
  await expect(page.getByText('FastAPI 数据', { exact: true })).toBeVisible()
  await expect(
    page.locator('.snapshot-table tbody').getByText('manual-fixture-2026-11-22', { exact: true }),
  ).toBeVisible()

  await page.getByRole('button', { name: '模型治理', exact: true }).click()
  await expect(page.getByText('无正式生产模型', { exact: true })).toBeVisible()
  await expect(page.getByText('候选', { exact: true }).first()).toBeVisible()

  await page.getByRole('button', { name: 'BP 决策台 LIVE', exact: true }).click()
  await completeCurrentBpPlan(page)
  await page.getByRole('button', { name: '签署 BP 计划', exact: true }).click()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: '确认签署', exact: true }).click()
  await expect(page.getByRole('button', { name: '计划已签署', exact: true })).toBeDisabled()
})

test('guest connection remains read-only', async ({ page }) => {
  await page.goto('/#/bp-table')
  await page.getByRole('button', { name: /API/ }).click()
  const dialog = page.getByRole('dialog', { name: '连接真实后端' })
  await dialog.getByLabel('账号', { exact: true }).fill('guest')
  await dialog.getByLabel('密码', { exact: true }).fill('Guest!2026')
  await dialog.getByRole('button', { name: '登录并连接', exact: true }).click()
  await expect(page.getByText('游客只读模式')).toBeVisible()
  await expect(page.getByRole('button', { name: '重置演练', exact: true })).toBeDisabled()
})

test('manual import, dual review, feedback, and model training stay API-backed', async ({
  page,
}) => {
  test.setTimeout(120_000)
  const suffix = Date.now().toString().slice(-7)
  const teamName = `E2E Wolves ${suffix}`
  const tacticName = `E2E Smoke Split ${suffix}`

  await page.goto('/#/teams')
  await page.getByRole('button', { name: /API/ }).click()
  const loginDialog = page.getByRole('dialog', { name: '连接真实后端' })
  await loginDialog.getByLabel('账号', { exact: true }).fill('analyst')
  await loginDialog.getByLabel('密码', { exact: true }).fill('Analyst!2026')
  await loginDialog
    .getByRole('button', { name: '登录并连接', exact: true })
    .click()
  await expect(page.getByRole('button', { name: /API · analyst/ })).toBeVisible()
  await expect(page.getByText('API 实时', { exact: true })).toBeVisible()

  await page.getByRole('tab', { name: '赛事与参赛名单', exact: true }).click()
  await page.getByRole('button', { name: '导入赛事参赛名单', exact: true }).click()
  const importDialog = page.getByRole('dialog', { name: '导入赛事参赛名单' })
  const csv = [
    'team_name,team_short_name,region,aliases,confirmed',
    `${teamName},EW${suffix.slice(-4)},E2E Region,E2E Wolves,true`,
    '',
  ].join('\n')
  await importDialog.locator('input[type="file"]').setInputFiles({
    name: `teams-${suffix}.csv`,
    mimeType: 'text/csv',
    buffer: Buffer.from(csv, 'utf8'),
  })
  await importDialog.getByRole('button', { name: '预检文件', exact: true }).click()
  await expect(importDialog.getByText('预检结果', { exact: true })).toBeVisible()
  await expect(importDialog.getByText(/1 新增/)).toBeVisible()
  await page.getByRole('button', { name: '提交赛事关系', exact: true }).click()
  await expect(importDialog.getByText(/succeeded/)).toBeVisible()
  await page.getByRole('button', { name: '关闭', exact: true }).click()

  await page.getByRole('button', { name: '战术知识库', exact: true }).click()
  await page.getByRole('button', { name: '新增战术记录', exact: true }).click()
  const tacticDialog = page.getByRole('dialog', { name: '新增战术记录' })
  await tacticDialog.getByLabel('战术名称').fill(tacticName)
  await expect(tacticDialog.getByLabel('战术名称')).toHaveValue(tacticName)
  await tacticDialog
    .getByLabel('战术说明')
    .fill('B13–B18 smoke route with auditable VOD evidence.')
  await expect(tacticDialog.getByLabel('战术名称')).toHaveValue(tacticName)
  await tacticDialog.getByRole('button', { name: '保存草稿', exact: true }).click()
  await expect(page.getByText(tacticName, { exact: true }).first()).toBeVisible()
  await page.getByLabel('证据 URI').fill(`fixture://e2e/${suffix}/vod-8324`)
  await page.getByLabel('时间戳（秒）').fill('8324')
  await page
    .getByLabel('转写 / 核验说明')
    .fill('E2E evidence: 2F smoke split observed at the reviewed timestamp.')
  await page
    .getByRole('button', { name: '保存真实证据并重置复核', exact: true })
    .click()
  await expect(page.getByText(/已写入哈希/)).toBeVisible()
  await page.getByRole('button', { name: '第一人通过复核', exact: true }).click()
  await expect(page.getByText('第一人已完成', { exact: true })).toBeVisible()

  await page.getByRole('button', { name: /API · analyst/ }).click()
  const sessionDialog = page.getByRole('dialog', { name: '连接真实后端' })
  await sessionDialog.getByRole('button', { name: '退出会话', exact: true }).click()
  await sessionDialog.getByLabel('账号', { exact: true }).fill('zhouning')
  await sessionDialog.getByLabel('密码', { exact: true }).fill('Analyst2!2026')
  await sessionDialog
    .getByRole('button', { name: '登录并连接', exact: true })
    .click()
  await expect(page.getByRole('button', { name: /API · analyst/ })).toBeVisible()
  await page.getByLabel('搜索战术').fill(tacticName)
  await page.locator('.tactic-record').filter({ hasText: tacticName }).click()
  await expect(page.getByText('第一人已完成', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '第二人通过复核', exact: true }).click()
  await expect(page.getByRole('button', { name: '已完成复核', exact: true })).toBeDisabled()

  await page.getByRole('button', { name: '赛前工作台', exact: true }).click()
  await selectFirstRecordedMatchup(page)
  await page.getByRole('button', { name: '生成真实预测', exact: true }).click()
  await expect(page.getByText('真实 API 预测结果')).toBeVisible()

  await page.getByRole('button', { name: '赛后闭环', exact: true }).click()
  await expect(
    page.getByRole('button', { name: '新增赛后反馈', exact: true }).first(),
  ).toBeEnabled()
  await page.getByRole('button', { name: '新增赛后反馈', exact: true }).first().click()
  const feedbackDialog = page.getByRole('dialog', { name: '录入赛后反馈' })
  await feedbackDialog
    .getByLabel(/实际动作序列/)
    .fill(`{"observed":"${suffix}","map_winner":"team_a"}`)
  await feedbackDialog.getByLabel('原因代码').fill(`E2E-${suffix}`)
  await feedbackDialog
    .getByLabel('原因说明')
    .fill('E2E post-match VOD and round record reviewed.')
  await feedbackDialog
    .getByLabel(/证据 JSON/)
    .fill(`{"vod_timestamp":8324,"e2e":"${suffix}"}`)
  await feedbackDialog
    .getByRole('button', { name: '提交待审核反馈', exact: true })
    .click()
  await expect(page.getByText(/真实赛后反馈已提交/)).toBeVisible()
  await page.getByRole('button', { name: '接受并复核', exact: true }).click()
  await expect(page.getByText(/已写入真实反馈审核/)).toBeVisible()
  const downloadPromise = page.waitForEvent('download')
  await page
    .getByRole('button', { name: '导出候选训练集', exact: true })
    .click()
  const download = await downloadPromise
  expect(download.suggestedFilename()).toMatch(/^feedback-candidates-.*\.json$/)

  await page.getByRole('button', { name: '模型治理', exact: true }).click()
  await expect(page.getByText('无正式生产模型', { exact: true })).toBeVisible()
  await page
    .getByRole('button', { name: '训练候选基线', exact: true })
    .click()
  await expect(page.getByText(/已训练 \d+ 个候选制品/)).toBeVisible()
  const candidate = page.locator('.model-row').first()
  await expect(candidate).toBeVisible()
  await candidate.click()
  await expect(page.getByText('20 / 20', { exact: true })).toHaveCount(0)
  await expect(page.getByText(/0 \/ 20/).first()).toBeVisible()
  const modelCardDownload = page.waitForEvent('download')
  await page.getByRole('button', { name: '导出模型卡', exact: true }).click()
  expect((await modelCardDownload).suggestedFilename()).toMatch(/model-card\.json$/)
  const advanceToEvaluated = page.getByRole('button', {
    name: '推进到 evaluated',
    exact: true,
  })
  if (await advanceToEvaluated.isVisible().catch(() => false)) {
    await advanceToEvaluated.click()
    const releaseDialog = page.getByRole('dialog', { name: '推进模型阶段' })
    await releaseDialog.getByRole('checkbox').check()
    await releaseDialog.getByRole('button', { name: '确认推进', exact: true }).click()
    await expect(page.getByText(/已推进到 evaluated/)).toBeVisible()
  } else {
    await expect(page.getByText('已评估', { exact: true }).first()).toBeVisible()
  }
  await expect(
    page.getByRole('button', { name: '回滚生产', exact: true }),
  ).toBeDisabled()
})

test('desktop and mobile API surfaces render without framework or overflow errors', async ({
  page,
}) => {
  test.setTimeout(60_000)
  const pageErrors: string[] = []
  const consoleErrors: string[] = []
  page.on('pageerror', (error) => pageErrors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text())
  })
  const evidenceDir = path.resolve('artifacts', 'acceptance', 'B15')
  await mkdir(evidenceDir, { recursive: true })

  await page.goto('/#/snapshots')
  await page.getByRole('button', { name: /API/ }).click()
  const dialog = page.getByRole('dialog', { name: '连接真实后端' })
  await dialog.getByLabel('账号', { exact: true }).fill('analyst')
  await dialog.getByLabel('密码', { exact: true }).fill('Analyst!2026')
  await dialog
    .getByRole('button', { name: '登录并连接', exact: true })
    .click()
  await expect(page.getByText('FastAPI 数据', { exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: '数据与快照' })).toBeVisible()
  await expect(page.locator('vite-error-overlay')).toHaveCount(0)
  const desktopToastClose = page.getByRole('button', { name: '关闭提示' })
  if (await desktopToastClose.isVisible().catch(() => false)) {
    await desktopToastClose.click()
  }
  await page.screenshot({
    path: path.join(evidenceDir, 'prototype-api-integrated-final.png'),
    fullPage: false,
  })
  const desktopOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  )
  expect(desktopOverflow).toBeLessThanOrEqual(1)

  await page.getByRole('button', { name: '模型治理', exact: true }).click()
  await expect(page.getByText('无正式生产模型', { exact: true })).toBeVisible()
  await expect(page.getByText('20 / 20', { exact: true })).toHaveCount(0)
  await expect(page.getByText(/0 \/ 20/).first()).toBeVisible()
  await page.screenshot({
    path: path.join(evidenceDir, 'model-governance-audit-fixed.png'),
    fullPage: false,
  })

  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: '打开导航', exact: true }).click()
  await page.getByRole('button', { name: '战术知识库', exact: true }).click()
  await expect(page.getByRole('heading', { name: '战术知识库' })).toBeVisible()
  const mobileToastClose = page.getByRole('button', { name: '关闭提示' })
  if (await mobileToastClose.isVisible().catch(() => false)) {
    await mobileToastClose.click()
  }
  const mobileOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  )
  expect(mobileOverflow).toBeLessThanOrEqual(1)
  await page.screenshot({
    path: path.join(evidenceDir, 'prototype-api-mobile-final.png'),
    fullPage: false,
  })
  await expect(page).toHaveTitle(/战术知识库/)
  await expect(page.locator('vite-error-overlay')).toHaveCount(0)
  expect(pageErrors).toEqual([])
  expect(consoleErrors).toEqual([])
})
