import { expect, test } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'

const backendBase = `http://127.0.0.1:${process.env.MAPBP_E2E_BACKEND_PORT ?? '8012'}`
const artifactDir = path.resolve('artifacts', 'acceptance', 'B18', 'workflow-enhancements')

test('prematch scope, BP rules, team routing, tactic metrics, labels and filters work together', async ({
  page,
  request,
}) => {
  test.setTimeout(120_000)
  const consoleErrors: string[] = []
  const pageErrors: string[] = []
  const failedResponses: Array<{ status: number; url: string }> = []
  mkdirSync(artifactDir, { recursive: true })
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text())
  })
  page.on('pageerror', (error) => pageErrors.push(error.message))
  page.on('response', (response) => {
    if (response.status() >= 400) {
      failedResponses.push({ status: response.status(), url: response.url() })
    }
  })

  const loginResponse = await request.post(`${backendBase}/api/v1/auth/login`, {
    data: { username: 'analyst', password: 'Analyst!2026' },
  })
  expect(loginResponse.ok()).toBeTruthy()
  const token = (await loginResponse.json()).access_token as string
  const headers = { Authorization: `Bearer ${token}` }
  const teamsResponse = await request.get(`${backendBase}/api/v1/teams`, { headers })
  const tacticsResponse = await request.get(`${backendBase}/api/v1/tactics`, { headers })
  expect(teamsResponse.ok()).toBeTruthy()
  expect(tacticsResponse.ok()).toBeTruthy()
  const teams = (await teamsResponse.json()) as Array<{
    id: string
    short_name: string
  }>
  const tactics = (await tacticsResponse.json()) as Array<{
    id: string
    team_id: string
    map_id: string
    ban_context_json: string[] | Record<string, unknown>
  }>
  const tactic = tactics.find((row) => teams.some((team) => team.id === row.team_id))
  expect(tactic).toBeTruthy()
  if (!tactic) throw new Error('No seeded tactic available')
  const team = teams.find((row) => row.id === tactic.team_id)
  expect(team).toBeTruthy()
  if (!team) throw new Error('No seeded team available')

  await page.goto('/#/pre-match')
  await expect(page.getByRole('heading', { name: '赛前工作台' })).toBeVisible({
    timeout: 20_000,
  })
  await expect(page.getByLabel('赛前赛事')).toHaveValue('')
  await expect(page.getByLabel('当前对阵')).toHaveValue('')
  await expect(page.getByLabel('当前对阵')).toBeDisabled()
  await page.getByRole('button', { name: /API/ }).click()
  const loginDialog = page.getByRole('dialog', { name: '连接真实后端' })
  await loginDialog.getByLabel('账号', { exact: true }).fill('analyst')
  await loginDialog.getByLabel('密码', { exact: true }).fill('Analyst!2026')
  await loginDialog.getByRole('button', { name: '登录并连接', exact: true }).click()
  await expect(page.getByRole('button', { name: /API · analyst/ })).toBeVisible()
  const eventSelect = page.getByLabel('赛前赛事')
  await expect
    .poll(async () => eventSelect.locator('option').count())
    .toBeGreaterThan(1)
  await eventSelect.selectOption({ index: 1 })
  const matchupSelect = page.getByLabel('当前对阵')
  await expect
    .poll(async () => matchupSelect.locator('option').count())
    .toBeGreaterThan(1)
  await expect(matchupSelect).toHaveValue('')
  await expect(
    page.getByText(/绑定数据快照|未绑定快照|查看快照/),
  ).toHaveCount(0)
  const eventCandidateCount = (await matchupSelect.locator('option').count()) - 1
  await page.screenshot({
    path: path.join(artifactDir, 'ui-prematch-event-candidates.png'),
    fullPage: false,
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(eventSelect).toBeVisible()
  await expect(matchupSelect).toBeVisible()
  await page.screenshot({
    path: path.join(artifactDir, 'ui-prematch-event-candidates-mobile.png'),
    fullPage: false,
  })
  await page.setViewportSize({ width: 1440, height: 1000 })

  await page.getByRole('button', { name: '赛事队伍库', exact: true }).click()
  await expect(page.getByText('API 实时', { exact: true })).toBeVisible()
  const teamRow = page
    .locator('table.team-table tbody tr')
    .filter({ hasText: team.short_name })
    .first()
  await teamRow.click()
  await page.getByRole('button', { name: '载入赛前工作台' }).click()
  await expect(page.getByRole('heading', { name: '赛前工作台' })).toBeVisible()
  const pairDialog = page.getByRole('dialog', { name: '新建任意两队对比' })
  await expect(pairDialog).toBeVisible()
  await expect(pairDialog.getByLabel('Team A', { exact: true })).toHaveValue(team.id)
  await expect(pairDialog.getByLabel('Team B', { exact: true })).toHaveValue('')
  await pairDialog.getByRole('button', { name: '取消', exact: true }).click()

  await page.getByRole('button', { name: '赛事队伍库', exact: true }).click()
  await page
    .locator('table.team-table tbody tr')
    .filter({ hasText: team.short_name })
    .first()
    .click()
  await page.getByRole('button', { name: '打开独立战术库' }).click()
  await expect(page.getByRole('heading', { name: '战术知识库' })).toBeVisible()
  await expect(page).toHaveURL(/\/tactics\?team=/)
  await expect(page.getByLabel('队伍筛选')).toHaveValue(team.short_name)

  const canonicalMapId =
    tactic.map_id === 'nighthaven_labs'
      ? 'nighthaven'
      : tactic.map_id === 'kafe-dostoyevsky'
        ? 'kafe'
        : tactic.map_id
  await page.getByLabel('地图筛选').selectOption(canonicalMapId)
  const bans = Array.isArray(tactic.ban_context_json)
    ? tactic.ban_context_json.filter(
        (item): item is string => typeof item === 'string',
      )
    : Object.keys(tactic.ban_context_json)
  await page.getByLabel('禁选干员组合').fill(bans.slice(0, 2).join(', '))
  await page.getByLabel('搜索战术').fill(team.short_name)
  const tacticRow = page.locator('.tactic-record').filter({ hasText: tactic.id })
  await expect(tacticRow).toBeVisible()
  await page.screenshot({
    path: path.join(artifactDir, 'ui-tactic-combined-filters.png'),
    fullPage: false,
  })
  await tacticRow.click()
  await page.getByRole('button', { name: '编辑战术与标签' }).click()
  const editDialog = page.getByRole('dialog', { name: '编辑战术记录' })
  await editDialog.getByLabel('样本量').fill('31')
  await editDialog.getByLabel('胜利次数（可选）').fill('19')
  await editDialog.getByLabel('失败次数（可选）').fill('12')
  await expect(editDialog.getByText(/胜率 61\.3%/)).toBeVisible()
  await editDialog.screenshot({
    path: path.join(artifactDir, 'ui-tactic-sample-outcomes.png'),
  })
  await editDialog.getByRole('button', { name: '保存并重置复核' }).click()
  await expect(page.getByText('战术记录已更新，状态重置为待复核')).toBeVisible()

  const updatedTacticResponse = await request.get(
    `${backendBase}/api/v1/tactics/${tactic.id}`,
    { headers },
  )
  expect(updatedTacticResponse.ok()).toBeTruthy()
  const updatedTactic = (await updatedTacticResponse.json()) as {
    record: { sample_count: number; win_count: number; loss_count: number }
  }
  expect(updatedTactic.record.sample_count).toBe(31)
  expect(updatedTactic.record.win_count).toBe(19)
  expect(updatedTactic.record.loss_count).toBe(12)

  await page.getByRole('button', { name: '编辑战术与标签' }).click()
  await page
    .getByRole('button', { name: '新增 / 编辑 / 删除受控主标签' })
    .click()
  const taxonomyDialog = page.getByRole('dialog', { name: '管理战术主标签' })
  await expect(taxonomyDialog).toBeVisible()
  const suffix = Date.now().toString().slice(-6)
  const label = `E2E 标签 ${suffix}`
  await taxonomyDialog.getByLabel('显示名称').fill(label)
  await taxonomyDialog.getByLabel('稳定代码').fill(`E2E_${suffix}`)
  await taxonomyDialog.getByRole('button', { name: '新增主标签' }).click()
  await expect(taxonomyDialog.getByText(label, { exact: true })).toBeVisible()
  await taxonomyDialog
    .getByRole('button', { name: `${label} E2E_${suffix}`, exact: true })
    .click()
  await taxonomyDialog.getByLabel('显示名称').fill(`${label} 更新`)
  await taxonomyDialog.getByRole('button', { name: '保存标签修改' }).click()
  await expect(taxonomyDialog.getByText(`${label} 更新`, { exact: true })).toBeVisible()
  page.once('dialog', (dialog) => dialog.accept())
  await taxonomyDialog
    .getByRole('button', { name: `删除 ${label} 更新`, exact: true })
    .click()
  await expect(taxonomyDialog.getByText(`${label} 更新`, { exact: true })).toHaveCount(0)
  await taxonomyDialog.getByRole('button', { name: '关闭', exact: true }).click()

  await page.getByRole('button', { name: '赛前工作台', exact: true }).click()
  await expect(page.getByLabel('赛前赛事')).toHaveValue('')
  await expect(page.getByLabel('当前对阵')).toHaveValue('')
  await page.getByLabel('赛前赛事').selectOption({ index: 1 })
  await page.getByLabel('当前对阵').selectOption({ index: 1 })
  await page.getByRole('button', { name: '生成真实预测', exact: true }).click()
  await expect(page.getByText('真实 API 预测结果')).toBeVisible()
  await page.getByRole('button', { name: 'BP 决策台 LIVE', exact: true }).click()
  await expect(page.getByRole('group', { name: 'BP 赛制' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'BO1', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'BO3', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'BO5', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'BO1', exact: true }).click()
  const bo1Steps = await page.locator('.sequence-item').count()
  await expect(page.getByText(/BO1-v2\.[12]/).first()).toBeVisible()
  await page.getByRole('button', { name: 'BO3', exact: true }).click()
  const bo3Steps = await page.locator('.sequence-item').count()
  await page.getByRole('button', { name: 'BO5', exact: true }).click()
  const bo5Steps = await page.locator('.sequence-item').count()
  expect(bo3Steps).toBeGreaterThan(bo1Steps)
  expect(bo5Steps).toBeGreaterThan(bo3Steps)
  await expect(page.getByText(/BO5-v2\.[12]/).first()).toBeVisible()
  await page.screenshot({
    path: path.join(artifactDir, 'ui-bp-rules.png'),
    fullPage: false,
  })

  await page.getByRole('button', { name: '赛前工作台', exact: true }).click()
  await page.getByRole('button', { name: '新建任意对阵', exact: true }).click()
  const arbitraryDialog = page.getByRole('dialog', { name: '新建任意两队对比' })
  await expect(arbitraryDialog.getByLabel('Team A', { exact: true })).toHaveValue('')
  await expect(arbitraryDialog.getByLabel('Team B', { exact: true })).toHaveValue('')

  await arbitraryDialog.screenshot({
    path: path.join(artifactDir, 'ui-new-arbitrary-matchup.png'),
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(arbitraryDialog.getByLabel('Team A', { exact: true })).toBeVisible()
  await arbitraryDialog.screenshot({
    path: path.join(artifactDir, 'ui-new-arbitrary-matchup-mobile.png'),
  })
  writeFileSync(
    path.join(artifactDir, 'ui-smoke.json'),
    JSON.stringify(
      {
        prematch_initial_matchup_empty: true,
        event_first_selection_flow: true,
        snapshot_binding_removed_from_prematch: true,
        event_candidate_count: eventCandidateCount,
        mobile_event_candidate_flow_visible: true,
        recorded_event_candidates_available: true,
        team_load_opens_arbitrary_matchup: true,
        team_routes_to_filtered_tactics: true,
        tactic_combined_filters_work: true,
        tactic_sample_and_outcomes_editable: true,
        taxonomy_crud_from_edit_flow: true,
        bp_rules_available: ['BO1', 'BO3', 'BO5'],
        bp_rule_step_counts: {
          BO1: bo1Steps,
          BO3: bo3Steps,
          BO5: bo5Steps,
        },
        new_arbitrary_matchup_starts_empty: true,
        mobile_arbitrary_matchup_visible: true,
        console_errors: consoleErrors,
        page_errors: pageErrors,
        failed_responses: failedResponses,
        generated_at: new Date().toISOString(),
      },
      null,
      2,
    ),
    'utf8',
  )

  expect(failedResponses).toEqual([])
  expect(consoleErrors).toEqual([])
  expect(pageErrors).toEqual([])
})
