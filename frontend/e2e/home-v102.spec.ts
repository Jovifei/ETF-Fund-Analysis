import { test, expect } from '@playwright/test'
import { openLegacyDecisionBoard } from './legacy-decision-board'

test('original report lives in home; ETF navigation preserves shell and filter', async ({ page }, info) => {
  const errors: string[] = [], forbidden: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('request', r => { if (r.method() === 'POST') forbidden.push(r.url()) })
  await page.goto('/')
  await expect(page.getByRole('heading', {name:'市场总览',exact:true})).toBeVisible()
  await expect(page.getByRole('heading', {name:'行业与概念板块'})).toBeVisible()
  const report = await openLegacyDecisionBoard(page)
  await expect(report.locator('.decision-data-row').first()).toBeVisible()
  expect(await report.locator('#horizonSelect option').evaluateAll(options =>
    options.map(option => (option as HTMLOptionElement).value),
  )).toEqual(['1', '3', '7', '20', '60'])
  await report.locator('#horizonSelect').selectOption('7')
  await report.locator('#searchInput').fill('512480')
  await expect(report.locator('.decision-data-row')).toHaveCount(1)
  await expect(report.locator('.decision-data-row')).toContainText('512480')
  await page.screenshot({path:info.outputPath('original-template-home.png'),fullPage:true})
  await page.locator('.sidebar').evaluate(el => el.setAttribute('data-preserved-shell','yes'))
  await report.locator('.decision-data-row').click()
  await expect(page).toHaveURL(/\/etf\/512480.SH$/)
  await expect(page.locator('.sidebar')).toHaveAttribute('data-preserved-shell','yes')
  await expect(page.getByTestId('etf-chart')).toBeVisible()
  await page.goBack()
  await expect(page).toHaveURL(/\/$/)
  await openLegacyDecisionBoard(page)
  await expect(report.locator('#searchInput')).toHaveValue('512480')
  await expect(report.locator('#horizonSelect')).toHaveValue('7')
  await expect(report.locator('.decision-data-row')).toHaveCount(1)
  await expect(page.locator('.sidebar')).toHaveAttribute('data-preserved-shell','yes')
  expect(errors).toEqual([])
  expect(forbidden).toEqual([])
})

test('industry and concept remain visible without decision snapshots', async ({page}) => {
  await page.route('**/api/decision-board?*', r => r.fulfill({json:{rows:[],counts:{},horizons:[1,3,7,20,60]}}))
  await page.goto('/')
  await expect(page.getByRole('heading',{name:'行业与概念板块'})).toBeVisible()
  await page.getByRole('button',{name:'概念板块',exact:true}).click()
  await expect(page.locator('#market-boards')).toContainText('个板块')
  await page.goto('/boards')
  await expect(page).toHaveURL(/\/#market-boards$/)
  await expect(page.locator('.sidebar')).toHaveCount(1)
})

test('market context cards expose persisted history and catalog rows open the same detail route', async ({page}) => {
  await page.goto('/')
  const runtime = await (await page.request.get('/api/workspace/status')).json()
  expect(runtime.workspace_version).toBe(runtime.app_version)
  await expect(page.locator('.workspace-footer')).toContainText(runtime.app_version)
  await page.locator('#market-pulse').scrollIntoViewIfNeeded()
  await expect(page.locator('.market-context-card').first()).toBeVisible()
  await page.locator('.market-context-card').first().click()
  await expect(page.locator('.market-context-detail')).toBeVisible()
  await page.getByText('日／周／月预测的计算与边界', { exact: true }).click()
  await expect(page.getByRole('button', { name: '计算日 / 周 / 月研究' })).toBeVisible()

  await page.goto('/analysis?q=512480')
  const row = page.locator('tbody tr').first()
  await expect(row).toBeVisible()
  const detailCode = await row.locator('a').first().getAttribute('href')
  await row.click()
  await expect(page).toHaveURL(new RegExp(`${detailCode?.replace('.', '\\.').replace('/', '\\/')}$`))
})


test('slow embedded scripts cannot lose early search and horizon edits', async ({page}) => {
  let allowScript!: () => void
  const gate = new Promise<void>(resolve => { allowScript = resolve })
  await page.route('**/assets/decision_board_embed.js', async route => {
    await gate
    await route.continue()
  })
  await page.goto('/', {waitUntil:'commit'})
  const frame = await openLegacyDecisionBoard(page)
  try {
    await expect(frame.locator('#searchInput')).toBeDisabled()
    await expect(frame.locator('#horizonSelect')).toBeDisabled()
  } finally {
    allowScript()
  }
  await expect(frame.locator('#searchInput')).toBeEnabled()
  await frame.locator('#horizonSelect').selectOption('20')
  await frame.locator('#searchInput').fill('512480')
  await expect(frame.locator('.decision-data-row')).toHaveCount(1)
  await expect(frame.locator('#searchInput')).toHaveValue('512480')
  await expect(frame.locator('#horizonSelect')).toHaveValue('20')
})
