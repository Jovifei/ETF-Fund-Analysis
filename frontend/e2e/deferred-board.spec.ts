import { test, expect } from '@playwright/test'

test('desktop macro bookmark keeps its position after all preceding rows render', async ({ page, request }) => {
  test.setTimeout(90000)
  await page.setViewportSize({ width: 1440, height: 900 })
  const response = await request.get('/api/decision-board?horizon=1&view=matrix')
  expect(response.ok()).toBeTruthy()
  const source = (await response.json()).rows as Array<{ ts_code: string }>
  expect(source).toHaveLength(35)
  await page.goto('/#market-pulse')
  await expect(page.locator('[data-overview-layout]')).toHaveAttribute('data-overview-layout', 'ready')
  await expect(page.locator('.decision-table-wrap')).toHaveAttribute('aria-busy', 'false')
  await expect(page.locator('.decision-row')).toHaveCount(source.length)
  await expect(page.locator('#market-pulse .market-context-card').first()).toBeVisible()
  await expect.poll(async () => Math.round((await page.locator('#market-pulse').boundingBox())!.y)).toBeGreaterThanOrEqual(80)
  await expect.poll(async () => Math.round((await page.locator('#market-pulse').boundingBox())!.y)).toBeLessThanOrEqual(100)
})

test('mobile offscreen rendering retains every published instrument and complete keyboard controls', async ({ page, request }) => {
  test.setTimeout(90000)
  await page.setViewportSize({ width: 390, height: 844 })
  const response = await request.get('/api/decision-board?horizon=1&view=matrix')
  expect(response.ok()).toBeTruthy()
  const source = (await response.json()).rows as Array<{ ts_code: string; name: string }>
  expect(source.length).toBeGreaterThanOrEqual(34)
  await page.goto('/')
  await expect(page.locator('#etf-decisions')).toHaveCount(1)
  const cards = page.getByTestId('mobile-decision-row')
  await expect(cards).toHaveCount(Math.min(6,source.length))
  // Offscreen optimization may never remove keyboard navigation targets.
  await expect(cards.locator('.mobile-instrument')).toHaveCount(Math.min(6,source.length))
  await cards.last().locator('.mobile-instrument').focus()
  await expect(cards.last()).toHaveAttribute('aria-busy', 'false')
  const observed: string[] = []
  for (let index=0;index<Math.ceil(source.length/6);index++) {
    for (const card of await cards.all()) {
      await card.scrollIntoViewIfNeeded()
      await expect(card).toHaveAttribute('aria-busy', 'false')
      const code = await card.locator('.mobile-instrument .mono').textContent()
      observed.push(code!.trim())
      await expect(card.locator('.mobile-instrument strong')).toHaveText(source.find(row => row.ts_code === code!.trim())!.name)
    }
    if(index<Math.ceil(source.length/6)-1) await page.getByRole('button',{name:'下一页决策标的',exact:true}).click()
  }
  expect(observed.sort()).toEqual(source.map(row => row.ts_code).sort())
  const table = page.locator('.decision-table-wrap')
  await table.focus()
  await expect(table).toHaveAttribute('aria-busy', 'false')
  await expect(table.locator('.decision-row')).toHaveCount(source.length)
  for (const name of ['威科夫结构', '道氏趋势', 'ATR 波动']) {
    await expect(table.getByRole('columnheader', { name, exact: true })).toBeAttached()
  }
  const group = page.getByRole('group', { name: '分级筛选' })
  const neutral = group.getByRole('button', { name: /中性观察/ })
  await neutral.focus(); await page.keyboard.press('Space')
  await expect(neutral).toHaveAttribute('aria-pressed', 'true')
  const all = group.getByRole('button', { name: /全部/ })
  await all.focus(); await page.keyboard.press('Enter')
  await expect(all).toHaveAttribute('aria-pressed', 'true')
  await expect(table.locator('.decision-row')).toHaveCount(source.length)
  const url = page.url(), disclosure = table.locator('.reason-detail').first()
  await disclosure.locator('summary').click()
  await expect(disclosure).toHaveAttribute('open', '')
  expect(page.url()).toBe(url)
})

test('fresh macro bookmark waits for layout, and decision failure leaves independent market reads available', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#market-pulse')
  await expect(page.locator('[data-overview-layout]')).toHaveAttribute('data-overview-layout', 'ready')
  await expect.poll(async () => Math.round((await page.locator('#market-pulse').boundingBox())!.y)).toBeGreaterThanOrEqual(80)
  await expect.poll(async () => Math.round((await page.locator('#market-pulse').boundingBox())!.y)).toBeLessThanOrEqual(100)
  await expect(page.locator('#market-pulse .stat-card').first()).toBeVisible()
  await page.route('**/api/decision-board?*', route => route.fulfill({ status: 503, json: { detail: 'fixture_board_unavailable' } }))
  await page.goto('/')
  await expect(page.locator('[data-overview-layout]')).toHaveAttribute('data-overview-layout', 'ready')
  const macro = page.locator('#market-pulse')
  await macro.scrollIntoViewIfNeeded()
  await expect(macro).toHaveAttribute('aria-busy', 'false')
  await expect(macro.locator('.stat-card').first()).toBeVisible()
  await expect(page.locator('.decision-row')).toHaveCount(0)
})

test('keyboard focus reveals the macro region and Enter opens index history', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 500 })
  await page.goto('/')
  await expect(page.locator('[data-overview-layout]')).toHaveAttribute('data-overview-layout', 'ready')
  const macro = page.getByRole('region', { name: '宏观与美股' })
  await expect(macro).toHaveAttribute('aria-busy', 'true')
  const previousFocused = await page.evaluate(() => {
    const region = document.querySelector<HTMLElement>('#market-pulse')!
    const candidates = Array.from(document.querySelectorAll<HTMLElement>('a[href], button, input, select, textarea, summary, [tabindex]'))
      .filter(element => Boolean(region.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_PRECEDING)
        && element.tabIndex >= 0 && !element.matches(':disabled') && !element.closest('[inert]')
        && element.getClientRects().length > 0 && getComputedStyle(element).visibility !== 'hidden')
    const previous = candidates.at(-1)
    previous?.focus({ preventScroll: true })
    return Boolean(previous && document.activeElement === previous)
  })
  expect(previousFocused).toBe(true)
  await page.keyboard.press('Tab')
  await expect(macro).toBeFocused()
  await expect(macro).toHaveAttribute('aria-busy', 'false')
  const index = macro.getByRole('button', { name: /沪深300.*查看指数 K 线/ })
  await index.focus()
  await page.keyboard.press('Enter')
  await expect(page.locator('.market-context-detail [data-testid=etf-chart] canvas').first()).toBeVisible()
})
