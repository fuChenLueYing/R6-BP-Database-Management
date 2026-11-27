import { expect, test } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'

const backendBase = `http://127.0.0.1:${process.env.MAPBP_E2E_BACKEND_PORT ?? '8012'}`
const artifactDir = path.resolve('artifacts', 'acceptance', 'B18', 'team-roster')

test('team roster and staff drive only future tactic player mapping', async ({
  page,
  request,
}) => {
  const consoleErrors: string[] = []
  const pageErrors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text())
  })
  page.on('pageerror', (error) => pageErrors.push(error.message))

  const login = await request.post(`${backendBase}/api/v1/auth/login`, {
    data: { username: 'analyst', password: 'Analyst!2026' },
  })
  expect(login.ok()).toBeTruthy()
  const token = (await login.json()).access_token as string
  const headers = { Authorization: `Bearer ${token}` }

  const teamsResponse = await request.get(`${backendBase}/api/v1/teams`, { headers })
  expect(teamsResponse.ok()).toBeTruthy()
  const teams = (await teamsResponse.json()) as Array<{
    id: string
    name: string
    short_name: string
    default_style_epoch: string
  }>
  const tacticsResponse = await request.get(`${backendBase}/api/v1/tactics`, { headers })
  expect(tacticsResponse.ok()).toBeTruthy()
  const tactics = (await tacticsResponse.json()) as Array<{ team_id: string }>
  const team = teams.find((candidate) =>
    tactics.some((tactic) => tactic.team_id === candidate.id),
  )
  expect(team).toBeTruthy()
  if (!team) throw new Error('No seeded team with an existing tactic')

  const tacticsBefore = tactics.filter((tactic) => tactic.team_id === team.id)
  const players = [
    'SmokeAlpha',
    'SmokeBravo',
    'SmokeCharlie',
    'SmokeDelta',
    'SmokeEcho',
  ]
  const coach = 'Smoke Head Coach'
  const analysts = ['Smoke Analyst A', 'Smoke Analyst B']

  await page.goto('/#/teams')
  await page.getByRole('button', { name: /API/ }).click()
  const loginDialog = page.getByRole('dialog', { name: '连接真实后端' })
  await loginDialog.getByLabel('账号', { exact: true }).fill('analyst')
  await loginDialog.getByLabel('密码', { exact: true }).fill('Analyst!2026')
  await loginDialog.getByRole('button', { name: '登录并连接', exact: true }).click()
  await expect(page.getByRole('button', { name: /API · analyst/ })).toBeVisible()

  const teamRow = page
    .locator('table.team-table tbody tr')
    .filter({ hasText: team.short_name })
    .first()
  await expect(teamRow).toBeVisible()
  await teamRow.click()
  await expect(page.locator('.profile-title h2')).toHaveText(team.name)

  await page.getByRole('button', { name: '维护档案与名单' }).click()
  const rosterDialog = page.getByRole('dialog', { name: '维护队伍档案' })
  const playerInputs = rosterDialog.locator('.current-roster-grid input')
  await expect(playerInputs).toHaveCount(5)
  for (let index = 0; index < players.length; index += 1) {
    await playerInputs.nth(index).fill(players[index])
  }
  await rosterDialog.getByLabel('主教练（可选 1 人）').fill(coach)
  await rosterDialog.getByLabel('分析师（多人逗号分隔）').fill(analysts.join(', '))
  await rosterDialog.getByRole('button', { name: '更新现役名单与赛训组' }).click()
  await expect(
    page.getByRole('status').filter({ hasText: '现役五人名单与赛训组已更新' }),
  ).toBeVisible()

  const profileResponse = await request.get(
    `${backendBase}/api/v1/teams/${team.id}/profile`,
    { headers },
  )
  expect(profileResponse.ok()).toBeTruthy()
  const profile = (await profileResponse.json()) as {
    active_roster: Array<{ player_handle: string; role: string }>
    staff: Array<{ display_name: string; role: 'coach' | 'analyst' }>
  }
  expect(profile.active_roster.map((player) => player.player_handle)).toEqual(players)
  expect(profile.staff).toEqual([
    { display_name: coach, role: 'coach', valid_from: expect.any(String), valid_to: null },
    {
      display_name: analysts[0],
      role: 'analyst',
      valid_from: expect.any(String),
      valid_to: null,
    },
    {
      display_name: analysts[1],
      role: 'analyst',
      valid_from: expect.any(String),
      valid_to: null,
    },
  ])

  await rosterDialog.getByRole('button', { name: '关闭', exact: true }).click()
  const profilePanel = page.locator('aside.team-profile')
  await expect(profilePanel.getByText(players[0], { exact: true })).toBeVisible()
  await expect(profilePanel.getByText(new RegExp(coach))).toBeVisible()
  await expect(profilePanel.getByText(new RegExp(analysts[0]))).toBeVisible()
  await expect(profilePanel.getByText(new RegExp(analysts[1]))).toBeVisible()

  mkdirSync(artifactDir, { recursive: true })
  await page.screenshot({
    path: path.join(artifactDir, 'ui-team-roster.png'),
    fullPage: false,
  })

  const tacticsAfterResponse = await request.get(`${backendBase}/api/v1/tactics`, {
    headers,
  })
  expect(tacticsAfterResponse.ok()).toBeTruthy()
  const tacticsAfter = (await tacticsAfterResponse.json()) as Array<{ team_id: string }>
  expect(tacticsAfter.filter((tactic) => tactic.team_id === team.id)).toEqual(
    tacticsBefore,
  )

  await page.getByRole('button', { name: '战术知识库', exact: true }).click()
  await expect(page.getByRole('heading', { level: 1, name: '战术知识库' })).toBeVisible()
  await expect(page.getByText('FastAPI 数据', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: '新增战术记录' }).click()
  const tacticDialog = page.getByRole('dialog', { name: '新增战术记录' })
  await tacticDialog.getByLabel('行动队伍').selectOption(team.id)
  await expect(tacticDialog.getByLabel(/参赛选手/)).toHaveValue(players.join(', '))
  const operatorLineup = tacticDialog.getByLabel(/五人唯一干员阵容/)
  await expect(operatorLineup).toHaveValue('Lion, Dokkaebi, Sens, Ace, Hibana')

  await tacticDialog.screenshot({
    path: path.join(artifactDir, 'ui-tactic-default-player-lineup.png'),
  })
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(tacticDialog.getByLabel(/参赛选手/)).toBeVisible()
  await tacticDialog.screenshot({
    path: path.join(artifactDir, 'ui-tactic-default-player-lineup-mobile.png'),
  })
  writeFileSync(
    path.join(artifactDir, 'ui-smoke.json'),
    JSON.stringify(
      {
        team_id: team.id,
        team_short_name: team.short_name,
        player_inputs_visible: 5,
        coach_input_visible: true,
        analyst_input_visible: true,
        profile_staff_visible: true,
        current_roster: players,
        staff: [{ display_name: coach, role: 'coach' }].concat(
          analysts.map((display_name) => ({ display_name, role: 'analyst' })),
        ),
        new_tactic_default_player_lineup_matched: true,
        mobile_default_player_lineup_visible: true,
        historical_tactic_unchanged: true,
        operator_lineup_unchanged_by_roster_update: true,
        console_errors: consoleErrors,
        page_errors: pageErrors,
        generated_at: new Date().toISOString(),
      },
      null,
      2,
    ),
    'utf8',
  )

  expect(consoleErrors).toEqual([])
  expect(pageErrors).toEqual([])
})
