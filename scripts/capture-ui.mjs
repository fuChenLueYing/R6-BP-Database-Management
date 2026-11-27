import { chromium } from '@playwright/test'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const browser = await chromium.launch({ channel: 'msedge', headless: true })

async function login(page) {
  await page.getByRole('button', { name: /API/ }).click()
  const dialog = page.getByRole('dialog', { name: '连接真实后端' })
  await dialog.getByLabel('账号', { exact: true }).fill('analyst')
  await dialog.getByLabel('密码', { exact: true }).fill('Analyst!2026')
  await dialog.getByRole('button', { name: '登录并连接', exact: true }).click()
  await page.getByRole('button', { name: /API · analyst/ }).waitFor()
}

const desktop = await browser.newContext({
  viewport: { width: 1440, height: 1000 },
  reducedMotion: 'reduce',
})
const desktopPage = await desktop.newPage()
await desktopPage.goto('http://127.0.0.1:4175/#/pre-match')
await login(desktopPage)
await desktopPage.getByRole('button', { name: '生成真实预测', exact: true }).click()
await desktopPage.getByText('真实 API 预测快照').waitFor()
const desktopToastClose = desktopPage.getByRole('button', { name: '关闭提示' })
if (await desktopToastClose.isVisible().catch(() => false)) await desktopToastClose.click()
await desktopPage.screenshot({
  path: path.join(root, 'docs', 'prototype-api-integrated.png'),
  fullPage: false,
})

const mobile = await browser.newContext({
  viewport: { width: 390, height: 844 },
  reducedMotion: 'reduce',
})
const mobilePage = await mobile.newPage()
await mobilePage.goto('http://127.0.0.1:4175/#/pre-match')
await login(mobilePage)
const mobileToastClose = mobilePage.getByRole('button', { name: '关闭提示' })
if (await mobileToastClose.isVisible().catch(() => false)) await mobileToastClose.click()
await mobilePage.screenshot({
  path: path.join(root, 'docs', 'prototype-api-mobile.png'),
  fullPage: false,
})

await browser.close()
console.log('Captured desktop and mobile API-integrated screenshots.')
