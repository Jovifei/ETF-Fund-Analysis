import { test, expect, type Page } from '@playwright/test'
import { openLegacyDecisionBoard } from '../e2e/legacy-decision-board'

const screens = [[320, 720], [390, 844], [430, 932], [768, 1024],
  [1024, 768], [1440, 1050], [1920, 1080], [3840, 1920]] as const
const pages = ['/', '/etf/512480.SH', '/holdings', '/settings']
async function noPageOverflow(page: Page) {
  await expect.poll(() => page.evaluate(() => Math.max(document.body.scrollWidth,
    document.documentElement.scrollWidth) - window.innerWidth)).toBeLessThanOrEqual(1)
}
async function aligned(page: Page, selectors: string, axis: 'left'|'top'|'height'|'center', count: number) {
  await page.evaluate(() => document.fonts.ready.then(() => true))
  const group = page.locator(selectors)
  await expect(group).toHaveCount(count)
  await expect.poll(() => group.evaluateAll((nodes, field) => {
    const boxes = nodes.map(node => node.getBoundingClientRect())
    if (!boxes.length || boxes.some(b => !b.width || !b.height)) return Infinity
    const values = boxes.map(b => field === 'center' ? b.left + b.width / 2 : b[field])
    return Math.max(...values) - Math.min(...values)
  }, axis), { message: selectors + ' · ' + axis }).toBeLessThanOrEqual(1)
}

for (const width of [320, 681, 1440, 1920]) {
  test(`visual alignment across the research workspace at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/')
    await expect(page.getByTestId('result-counts')).toBeVisible()
    await aligned(page, '.topbar > button:visible, .overview-heading h1', 'left', 2)
    await aligned(page, '.topbar > button:visible, .topbar .search-field', 'height', 2)
    const start = await page.getByTestId('fund-moves').count() ? '.move-heading strong' : '.result-totals button:first-child'
    const below = width <= 680 && await page.locator('.result-focus').count() ? '.focus-label' : '#decision-heading'
    await aligned(page, start + ', ' + below, 'left', 2)
    if (width <= 680) {
      const first = page.getByTestId('mobile-decision-row').first()
      await first.scrollIntoViewIfNeeded()
      await expect(first).toHaveAttribute('aria-busy', 'false')
      await aligned(page, '.mobile-decision-controls input, .mobile-decision-controls select', 'height', 2)
      const prices = first.locator('.mobile-price-pair').filter({ hasText: '历史收盘' }).locator('strong')
      await expect(prices).toHaveCount(2)
      const tops = await prices.evaluateAll(nodes => nodes.map(el => el.getBoundingClientRect().top))
      expect(Math.abs(tops[0] - tops[1])).toBeLessThanOrEqual(1)
      await first.locator('.mobile-metrics summary').click()
      const metrics = first.locator('.mobile-metrics .mobile-price-pair > div')
      await expect(metrics).toHaveCount(4)
      const boxes = await metrics.evaluateAll(nodes => nodes.map(el => el.getBoundingClientRect().toJSON()))
      expect(boxes[2].top - boxes[0].bottom).toBeGreaterThan(0)
      await expect(metrics.first()).toBeVisible()
    } else {
      await aligned(page, '.mode-button, .board-search, .board-horizon select, .fav-toggle-btn', 'height', 4)
      await page.getByRole('region', { name: '完整指标表格' }).scrollIntoViewIfNeeded()
      await aligned(page, '.compact .fav-heading, .compact tbody tr:first-child .star-btn', 'center', 2)
    }
    await noPageOverflow(page)
    await page.goto('/analysis')
    await expect(page.locator('tr.catalog-row').first()).toBeVisible()
    await aligned(page, 'form.toolbar :is(input, button, select)', 'height', 4)
    if (width <= 850) await aligned(page, 'form.toolbar input, form.toolbar > select', 'left', 2)
    await noPageOverflow(page)
    if (width === 1440) {
      await page.goto('/holdings')
      await aligned(page, '.cards .stat-card > small', 'top', 4)
      await aligned(page, '.cards .stat-card > p', 'top', 4)
      await aligned(page, '.cards .stat-card:last-child > :is(small, button, p)', 'left', 3)
    }
    await page.goto(pages[1])
    await expect(page.getByTestId('quarter-evidence')).toBeVisible()
    await aligned(page, '.detail-result-cards .stat-card:first-child .label, .quarter-panel h2', 'left', 2)
    if (width === 320) {
      // A second line for a long status must not move the adjacent label's first line.
      const labels = page.locator('.detail-result-cards .stat-card:nth-child(-n+2) .label')
      await expect(labels).toHaveCount(2)
      await labels.first().locator('.badge').evaluate(el => { (el as HTMLElement).style.flexBasis = '100%' })
      const textTops = await labels.evaluateAll(nodes => nodes.map(el => {
        const first = document.createTreeWalker(el, NodeFilter.SHOW_TEXT).nextNode()!
        const line = document.createRange()
        line.setStart(first, 0)
        line.setEnd(first, 1)
        return line.getBoundingClientRect().top
      }))
      expect(Math.abs(textTops[0] - textTops[1])).toBeLessThanOrEqual(1)
    }
    for (const part of ['.value', 'small']) {
      const items = '.detail-result-cards .stat-card'
      await aligned(page, items + ':nth-child(-n+2) > ' + part, 'top', 2)
      await aligned(page, items + ':nth-child(n+3) > ' + part, 'top', 2)
    }
    await noPageOverflow(page)
  })

  test(`personal center follows the settings header and return link alignment at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    // Compare the same shell state on both routes. The mock banner loads asynchronously.
    const openPage = async (path: string) => {
      await page.goto(path)
      await expect(page.locator('main > .warning-notice')).toBeVisible()
      await expect(page.locator('.page-heading .eyebrow')).toHaveCount(0)
      await page.locator('.workspace').evaluate(async shell => {
        await Promise.allSettled(shell.getAnimations()
          .filter(animation => animation.effect?.getComputedTiming().endTime !== Infinity)
          .map(animation => animation.finished))
      })
    }
    await openPage('/settings')
    const settings = page.getByRole('heading', { level: 1, name: '设置与连接' })
    await expect(settings).toBeVisible()
    await page.evaluate(() => document.fonts.ready.then(() => true))
    const reference = await settings.boundingBox()
    if (!reference) throw new Error('settings heading is missing')
    await openPage('/profile')
    const title = page.getByRole('heading', { level: 1, name: '个人中心' })
    await expect(title).toBeVisible()
    await aligned(page, '.topbar > button:visible, .personal-center, #personal-title, .personal-center > :is(.notice, .personal-layout)', 'left', 4)
    const back = page.getByRole('link', { name: '返回市场', exact: true })
    await expect(back).toHaveAttribute('href', '/')
    const heading = await title.boundingBox()
    const action = await back.boundingBox()
    const bounds = await page.locator('.personal-center').boundingBox()
    if (!heading || !action || !bounds) throw new Error('profile header is missing')
    for (const key of ['x', 'y', 'height'] as const) {
      expect(Math.abs(heading[key] - reference[key]), key).toBeLessThanOrEqual(1)
    }
    const wrapped = action.y >= heading.y + heading.height
    const gap = wrapped ? action.x - bounds.x : action.x + action.width - bounds.x - bounds.width
    expect(Math.abs(gap)).toBeLessThanOrEqual(1)
    await noPageOverflow(page)
    await back.focus()
    await page.keyboard.press('Enter')
    await expect(page.getByTestId('result-counts')).toBeVisible()
  })
}


test('enlarged holdings file pickers fit their form at the rail transition', async ({ page }) => {
  await page.goto('/holdings')
  const inputs = page.locator('main input.file-input')
  await expect(inputs).toHaveCount(2)
  await inputs.evaluateAll(fields => {
    for (const input of fields) {
      if (!(input instanceof HTMLInputElement)) throw new Error('missing file input')
      input.style.fontSize = parseFloat(getComputedStyle(input).fontSize) * 1.25 + 'px'
    }
  })
  for (const input of await inputs.all()) await expect(input).toBeVisible()
  for (const width of [320, 680, 681, 850, 851, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    await noPageOverflow(page)
    await expect.poll(() => inputs.evaluateAll(fields => {
      const form = fields[0].closest('.form-grid')!
      const grid = form.getBoundingClientRect()
      const note = form.querySelector('.small-note')!.getBoundingClientRect()
      const [left, right] = fields.map(field => field.getBoundingClientRect())
      const errors = fields.flatMap(field => {
        const box = field.getBoundingClientRect()
        const cell = field.closest('label')!.getBoundingClientRect()
        return [Math.abs(box.left - cell.left), Math.abs(box.right - cell.right), box.bottom - note.top]
      })
      return Math.max(...errors, Math.abs(grid.left - note.left), Math.abs(grid.right - note.right),
        Math.abs(left.width - right.width), innerWidth <= 680 ? left.bottom - right.top :
          Math.max(left.right - right.left, Math.abs(left.top - right.top)))
    }), { message: String(width) }).toBeLessThanOrEqual(1)
  }
  await inputs.first().focus()
  await page.keyboard.press('Tab')
  await expect(inputs.last()).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(inputs.first()).toBeFocused()
})

test('watchlist actions, quotes and missing data fit before any horizontal scroll', async ({ page }) => {
  const item = {
    id: 1, ts_code: 'DEMO.A', name: '测试基金', kind: 'ETF', theme: '技术', enabled: true,
    watched: true, held: false, quote: { price: 1.234, change_ratio: -0.012, status: 'stale', source_time: '2026-12-29T05:25:00Z' },
  }
  const other = {
    ...item, id: 2, ts_code: 'DEMO.B', name: '示例长名称制造与半导体产业链指数联接基金（场内）',
    theme: '新能源与新一代信息技术产业', unpriced_reason: 'not_published_in_bundle',
    quote: { price: null, change_ratio: null, status: 'missing' },
  }
  const items = [item, other]
  await page.route('**/api/workspace/watchlist', route => route.fulfill({ json: { items } }))
  let resume!: () => void
  const held = new Promise<void>(resolve => { resume = resolve })
  let attempts = 0
  await page.route('**/api/watchlist/entries/*', async route => {
    attempts++
    expect(route.request().method()).toBe('DELETE')
    expect(new URL(route.request().url()).pathname).toBe('/api/watchlist/entries/' + items[0].id)
    if (items.length === 2) await held
    items.shift()
    return route.fulfill({ json: { ok: true } })
  })
  await page.goto('/watchlist')
  const table = page.getByRole('table')
  const rows = table.locator('tbody tr')
  await expect(rows).toHaveCount(2)
  await expect(rows.first()).toContainText('1.234')
  await expect(rows.first()).toContainText('历史数据')
  await expect(rows.first()).toContainText('13:25')
  await expect(rows.last()).toContainText('本批次未覆盖')
  await expect(rows.last()).not.toContainText('尚无记录')
  await expect(rows.last()).toContainText(other.name)
  await expect(rows.first().getByRole('link', { name: '录入持仓' })).toHaveAttribute('href', '/holdings?code=DEMO.A')
  for (const width of [320, 390, 680, 681, 984, 985, 1050, 1051, 1140, 1141, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    await noPageOverflow(page)
    await expect.poll(() => table.evaluate(el => {
      const parent = el.parentElement!
      const edge = parent.getBoundingClientRect()
      const errors = [parent.scrollLeft, parent.scrollWidth - parent.clientWidth]
      for (const row of el.querySelectorAll('tbody tr')) {
        const [a, b] = Array.from(row.querySelectorAll('.button-row > *'), node => node.getBoundingClientRect())
        errors.push(edge.left - a.left, b.right - edge.right, a.right - b.left,
          Math.abs(a.top - b.top), Math.abs(a.height - b.height), 44 - a.height, 44 - b.height)
      }
      return Math.max(...errors)
    }), { message: String(width) }).toBeLessThanOrEqual(1)
  }
  await expect(table.getByRole('columnheader')).toHaveCount(6)
  await page.setViewportSize({ width: 320, height: 900 })
  const entry = rows.first().getByRole('link', { name: '录入持仓' })
  const cancel = rows.first().getByRole('button', { name: '取消自选' })
  await entry.focus()
  await page.keyboard.press('Tab')
  await expect(cancel).toBeFocused()
  const confirmation = page.waitForEvent('dialog').then(async dialog => {
    const message = dialog.message()
    await dialog.dismiss()
    return message
  })
  await page.keyboard.press('Enter')
  expect(await confirmation).toContain('不会删除持仓')
  await expect(rows).toHaveCount(2)
  expect(attempts).toBe(0)
  await page.keyboard.press('Shift+Tab')
  await expect(entry).toBeFocused()

  // A confirmed removal can dispose both the trigger and the whole table.
  for (const remaining of [1, 0]) {
    await cancel.focus()
    page.once('dialog', dialog => dialog.accept())
    await page.keyboard.press('Enter')
    if (remaining) {
      try {
        await expect.poll(() => attempts).toBe(1)
        await expect(cancel).toBeDisabled()
        await expect(rows.last().getByRole('button', { name: '取消自选' })).toBeDisabled()
        await expect(entry).toBeEnabled()
      } finally {
        resume()
      }
    }
    await expect(rows).toHaveCount(remaining)
    const next = remaining ? page.getByRole('link', { name: other.name }) : page.getByRole('heading', { name: '我的自选', level: 1 })
    await expect(next).toBeFocused()
    expect(attempts).toBe(2 - remaining)
    if (remaining) await expect(cancel).toBeEnabled()
  }
})

test('mobile content uses the full width on the first frame after leaving desktop', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/analysis')
  const shell = page.locator('.main-shell')
  await expect(page.locator('form.toolbar input')).toBeVisible()
  await expect.poll(() => shell.evaluate(el => el.getBoundingClientRect().left)).toBeGreaterThan(0)

  // Measure during the resize. A later poll can miss a frame still reserving space for the sidebar.
  const first = await shell.evaluateHandle(el => ({
    edges: new Promise<number[]>(resolve => window.addEventListener('resize', () => {
      const measure = () => {
        const box = el.getBoundingClientRect()
        return [box.left, document.documentElement.clientWidth - box.right]
      }
      const initial = measure()
      requestAnimationFrame(() => resolve([...initial, ...measure()]))
    }, { once: true }))
  }))
  await page.setViewportSize({ width: 320, height: 900 })
  const edges = await first.evaluate(frame => frame.edges)
  await first.dispose()
  for (const offset of edges) expect(Math.abs(offset)).toBeLessThanOrEqual(1)
  await noPageOverflow(page)
})

test('visual alignment keeps enlarged catalog controls readable at the wrap points', async ({ page }) => {
  await page.goto('/analysis')
  await expect(page.locator('tr.catalog-row').first()).toBeVisible()
  const controls = 'form.toolbar :is(input, button, select)'
  await expect(page.locator(controls)).toHaveCount(4)
  await page.getByLabel('基金排序').selectOption('scale')
  await page.getByLabel('市值筛选').selectOption('10')
  for (const width of [320, 420, 421, 681, 851]) {
    await page.setViewportSize({ width, height: 900 })
    await page.locator('form.toolbar :is(input, button, select, label)').evaluateAll(nodes => {
      const fields = nodes as HTMLElement[]
      fields.forEach(n => n.style.removeProperty('font-size'))
      const sizes = fields.map(el => parseFloat(getComputedStyle(el).fontSize))
      fields.forEach((n, i) => n.style.fontSize = sizes[i] * 1.25 + 'px')
    })
    await aligned(page, controls, 'height', 4)
    const clipped = await page.locator(controls).evaluateAll(nodes => {
      const canvas = document.createElement('canvas').getContext('2d')!
      return nodes.flatMap(node => {
        const style = getComputedStyle(node)
        canvas.font = [style.fontWeight, style.fontSize, style.fontFamily].join(' ')
        const text = node instanceof HTMLSelectElement ? node.selectedOptions[0].text
          : node instanceof HTMLInputElement ? node.placeholder : node.textContent || ''
        const width = node.clientWidth - parseFloat(style.paddingInlineStart) - parseFloat(style.paddingInlineEnd)
        const needed = canvas.measureText(text).width + (node instanceof HTMLSelectElement ? 18 : 0)
        return needed <= width + 1 ? [] : [{ element: node.tagName, width, needed }]
      })
    })
    expect.soft(clipped, 'catalog width ' + width).toEqual([])
    await noPageOverflow(page)
  }
  await page.setViewportSize({ width: 320, height: 900 })
  const submit = page.getByRole('button', { name: '搜索目录', exact: true })
  const input = page.getByLabel('筛选基金目录')
  await expect(submit).toHaveText('搜索')
  await expect(input).toHaveAttribute('placeholder', '代码、名称或行业')
  await aligned(page, 'form.toolbar input, form.toolbar > button', 'top', 2)
  const search = page.waitForResponse(response => {
    const url = new URL(response.url())
    return url.pathname === '/api/search/instruments' && url.searchParams.get('q') === 'ETF'
  })
  await input.fill('ETF')
  await input.press('Enter')
  expect((await search).ok()).toBeTruthy()
})

for (const [width, height] of screens) {
  test(`reflow ${width}x${height}: overview, chart, holdings and settings`, async ({ page }, info) => {
    await page.setViewportSize({ width, height })
    const errors: string[] = [], writes: string[] = []
    page.on('pageerror', e => errors.push(e.message))
    page.on('request', r => { if (r.method() === 'POST' && r.url().includes('/api/')) writes.push(r.url()) })
    for (const route of pages) {
      await page.goto(route)
      await expect(page.locator('#main-content h1')).toBeVisible()
      if (route === '/') {
        if (width <= 680) {
          await expect(page.getByTestId('mobile-decision-board')).toBeVisible()
          await expect(page.getByTestId('mobile-decision-row').first()).toBeVisible()
          await page.getByTestId('mobile-decision-row').first().scrollIntoViewIfNeeded()
          await expect(page.getByTestId('mobile-decision-row').first()).toBeInViewport()
          await expect(page.getByTestId('mobile-decision-row').first()).toHaveAttribute('aria-busy', 'false')
          await expect(page.getByTestId('mobile-decision-row').first()).toContainText('历史收盘')
          await expect(page.getByTestId('mobile-decision-row').first().locator('.mobile-price-pair').first()).toBeVisible()
          await page.getByTestId('mobile-decision-row').first().locator('.mobile-price-pair').first().scrollIntoViewIfNeeded()
          await expect(page.getByTestId('mobile-decision-row').first().locator('.mobile-price-pair').first()).toBeInViewport()
          await page.getByTestId('mobile-decision-row').first().screenshot({path:info.outputPath(`summary-${width}.png`)})
        } else {
          // The results summary can place the lazily rendered table below the viewport.
          await page.getByRole('region', { name: '完整指标表格' }).scrollIntoViewIfNeeded()
          await expect(page.locator('#etf-decisions .decision-row').first()).toBeVisible()
          await noPageOverflow(page)
          const frame = await openLegacyDecisionBoard(page)
          await expect(frame.locator('.decision-data-row').first()).toBeVisible()
          await expect.poll(() => frame.locator('html').evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
        }
        if (width >= 1920) {
          await expect.poll(async () => (await page.locator('.main-content').boundingBox())!.width)
            .toBeGreaterThan(width - 340)
        }
      }
      if (route.startsWith('/etf/')) await expect(page.getByTestId('etf-chart').locator('canvas').first()).toBeVisible()
      await noPageOverflow(page)
      if (route === '/' || route.startsWith('/etf/')) {
        await page.screenshot({ path: info.outputPath(`${route === '/' ? 'overview' : 'chart'}-${width}.png`), fullPage: false })
      }
    }
    expect(writes).toEqual([])
    expect(errors).toEqual([])
  })
}

test('mobile drawer isolates focus and restores it; breakpoint releases scroll lock', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 }); await page.goto('/')
  const open = page.getByRole('button', { name: '打开导航', exact: true })
  await expect(open).toBeVisible()
  await expect(page.locator('.sidebar')).toHaveAttribute('inert', '')
  await open.click()
  await expect(page.locator('.mobile-menu')).toHaveAttribute('aria-expanded', 'true')
  await expect(page.locator('.sidebar')).toHaveAttribute('aria-modal', 'true')
  await expect(page.locator('.main-shell')).toHaveAttribute('inert', '')
  for (const key of ['Tab', 'Shift+Tab']) {
    for (let i = 0; i < 25; i++) {
      await page.keyboard.press(key)
      expect(await page.evaluate(() => document.querySelector('.sidebar')!.contains(document.activeElement)), `${key} step ${i}`).toBe(true)
    }
  }
  await page.keyboard.press('Escape')
  await expect(open).toBeFocused()
  await expect(page.locator('body')).not.toHaveClass(/mobile-navigation-open/)
  await open.click(); await page.setViewportSize({ width: 1440, height: 1050 })
  await expect(page.locator('.workspace')).not.toHaveClass(/mobile-open/)
  await expect(page.locator('.main-shell')).not.toHaveAttribute('inert')
  await expect(page.locator('body')).not.toHaveClass(/mobile-navigation-open/)
})

test('mobile and original table share filters, horizons, actions and safe explanations', async ({ page }) => {
  await page.route('**/api/decision-board?*', async route => {
    const response = await route.fetch(); const data = await response.json()
    data.rows = data.rows.map((r: any) => r.ts_code === '512480.SH' ? { ...r,
      grade: '数据异常', data_status: 'historical_price_only',
      grade_reason: '<img src=x onerror="window.badReason=true">缺量额；仅可查看历史价格' } : r)
    await route.fulfill({ response, json: data })
  })
  await page.setViewportSize({ width: 390, height: 844 }); await page.goto('/')
  const mobile = page.getByTestId('mobile-decision-board')
  await expect(mobile).toBeVisible()
  await mobile.getByLabel('筛选决策标的').fill('512480')
  await expect(page.getByTestId('mobile-decision-row')).toHaveCount(1)
  await page.getByTestId('mobile-decision-row').first().scrollIntoViewIfNeeded()
  await expect(page.getByTestId('mobile-decision-row').first()).toBeInViewport()
  await expect(page.getByTestId('mobile-decision-row').first()).toHaveAttribute('aria-busy', 'false')
  await expect(mobile).toContainText('数据异常')
  await expect(mobile).toContainText('缺量额；仅可查看历史价格')
  await expect(page.getByTestId('mobile-decision-row').first().locator('.mobile-reason')).toBeVisible()
  await page.getByTestId('mobile-decision-row').first().locator('.mobile-reason').scrollIntoViewIfNeeded()
  await expect(page.getByTestId('mobile-decision-row').first().locator('.mobile-reason')).toBeInViewport()
  expect(await page.evaluate(() => (window as any).badReason)).toBeUndefined()
  expect(await mobile.getByLabel('研究期限').locator('option').evaluateAll(options =>
    options.map(option => (option as HTMLOptionElement).value),
  )).toEqual(['1', '3', '7', '20', '60'])
  await mobile.getByLabel('研究期限').selectOption('7')
  await page.setViewportSize({ width: 1440, height: 1050 })
  const native = page.locator('#etf-decisions .board-filter-controls')
  await expect(native).toBeVisible()
  await expect(native.getByLabel('搜索决策标的')).toHaveValue('512480')
  await expect(native.getByLabel('研究期限')).toHaveValue('7')
  const frame = await openLegacyDecisionBoard(page)
  await expect(frame.locator('#searchInput')).toHaveValue('512480')
  await expect(frame.locator('#horizonSelect')).toHaveValue('7')
  await page.setViewportSize({ width: 390, height: 844 })
  await mobile.getByRole('link', { name: /512480.SH/ }).click()
  await expect(page).toHaveURL(/\/etf\/512480.SH$/)
})

test('chart canvases follow viewport, sidebar, fullscreen and pointer interactions', async ({ page }, info) => {
  await page.goto('/etf/512480.SH')
  const chart = page.getByTestId('etf-chart')
  await expect(chart.locator('canvas').first()).toBeVisible()
  const before = await chart.boundingBox()
  await page.getByRole('button', { name: '切换侧栏形态' }).click()
  await expect.poll(async () => (await chart.boundingBox())!.width).toBeGreaterThan(before!.width + 100)
  await page.setViewportSize({ width: 430, height: 932 })
  await expect.poll(async () => (await chart.boundingBox())!.width).toBeLessThan(431)
  await chart.hover(); await page.mouse.wheel(0, -200)
  const box = (await chart.boundingBox())!
  await page.mouse.move(box.x + 100, box.y + 80); await page.mouse.down()
  await page.mouse.move(box.x + 160, box.y + 80, { steps: 5 }); await page.mouse.up()
  await expect(page.locator('.expanded-chart')).toHaveCount(0)
  await page.getByTestId('chart-fullscreen').click()
  const dialog=page.locator('.expanded-chart')
  await expect(dialog).toBeVisible()
  await expect(dialog).toHaveAttribute('role','dialog')
  await expect(dialog).toHaveAttribute('aria-modal','true')
  await expect(chart.locator('canvas').first()).toBeVisible()
  expect(await page.evaluate(()=>document.fullscreenElement===null)).toBe(true)
  await expect.poll(async()=>Math.round((await chart.locator('canvas').first().boundingBox())!.height)).toBeGreaterThan(360)
  await page.screenshot({ path: info.outputPath('chart-fullscreen-mobile.png') })
  await page.keyboard.press('Escape')
  await expect(page.locator('.expanded-chart')).toHaveCount(0)
  await page.getByTestId('chart-reset').click()
  await noPageOverflow(page)
})

// CSS zoom is a separate stress check, not claimed as browser UI Ctrl+/Ctrl-.
for (const zoom of [0.8, 1.25, 2]) {
  test(`CSS zoom stress ${zoom}`, async ({ page }, info) => {
    await page.goto('/etf/512480.SH')
    await expect(page.getByTestId('etf-chart').locator('canvas').first()).toBeVisible()
    await page.evaluate(value => { document.documentElement.style.zoom = String(value) }, zoom)
    // Root CSS zoom changes body coordinate units: at .8 a correctly fitting
    // body can report 1800 CSS px while innerWidth remains 1440. Compare the
    // actual scrolling element's extent and client size in the SAME units.
    // A deliberately overwide element must fail this check at every zoom.
    const extent = () => page.evaluate(() => {
      const root = document.scrollingElement as HTMLElement
      return root.scrollWidth - root.clientWidth
    })
    await page.evaluate(() => { const probe=document.createElement('div');probe.id='overflow-negative-control';probe.style.cssText='width:4000px;height:1px';document.body.append(probe) })
    expect(await extent()).toBeGreaterThan(1)
    await page.evaluate(() => document.getElementById('overflow-negative-control')!.remove())
    await expect.poll(extent).toBeLessThanOrEqual(1)
    const geometry = await page.evaluate(() => ({innerWidth, bodyWidth:document.body.scrollWidth,
      rootWidth:document.documentElement.scrollWidth, rootClient:document.documentElement.clientWidth,
      cards:Array.from(document.querySelectorAll('.stat-card')).map(el=>({width:el.clientWidth,scroll:el.scrollWidth}))}))
    await info.attach(`css-zoom-${zoom}-geometry`, {body:JSON.stringify(geometry),contentType:'application/json'})
    for(const card of geometry.cards) expect(card.scroll-card.width).toBeLessThanOrEqual(1)
    await expect(page.getByTestId('chart-fullscreen')).toBeVisible()
    await page.screenshot({ path: info.outputPath(`css-zoom-${zoom}.png`) })
  })
}

test('distribution and grades leave the first prices in view', async ({ page }) => {
  const meta = { generation: 3, generated_at: '2026-10-23T15:15:00+08:00', research_source: 'local_bundle',
    is_stale: true, actionable: false, target_trade_date: '2026-10-23' }
  const rows = Array.from({ length: 34 }, (_, i) => ({
    ts_code: String(510000 + i) + '.SH', name: i < 2 ? '模拟ETF' : '模拟基金' + i, grade: i < 2 ? '减仓' : '观望',
    returns: { today: (i - 16) / 1000, unit: 'decimal_ratio', as_of_date: meta.target_trade_date,
      target_trade_date: meta.target_trade_date, basis: 'confirmed_daily_close' },
  }))
  await page.route('**/api/workspace/overview?*', route => route.fulfill({ json: { ...meta, total: rows.length } }))
  await page.route('**/api/decision-board?*', route => route.fulfill({ json: {
    ...meta, rows, snapshot_id: 'sample', horizons: [1, 3, 7, 20, 60],
  } }))
  const distribution = page.getByTestId('fund-moves')
  const grades = page.getByRole('group', { name: '按研究结论筛选' })
  const focus = page.locator('.result-focus > summary')
  const mode = page.getByTestId('indicator-mode')
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/')
  await expect(distribution).toBeVisible()
  await expect(grades.getByRole('button')).toHaveCount(6)
  await expect(distribution.locator('.tally b')).toHaveText(['17', '1', '16'])
  await page.evaluate(() => document.fonts.ready.then(() => true))
  for (const width of [1440, 681, 390, 320]) {
    await page.setViewportSize({ width, height: width < 681 ? 844 : 900 })
    await expect.poll(() => distribution.evaluate(el => {
      const items = el.querySelectorAll('.tally span')
      return [...items].every(x => x.clientWidth + 1 >= x.scrollWidth)
    })).toBeTruthy()
    await expect.poll(() => grades.getByRole('button').evaluateAll(buttons =>
      buttons.every(x => x.getBoundingClientRect().height >= 44 && x.clientWidth + 1 >= x.scrollWidth)
    )).toBeTruthy()
    await aligned(page, '.move-heading strong, .focus-label', 'left', 2)
    const summary = focus.locator('.focus-preview')
    await expect(summary).toContainText('510000 / 510001')
    await expect.poll(() => summary.evaluate(el =>
      el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1
    )).toBeTruthy()
    await expect.poll(async () => (await mode.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44)
    if (width > 680) {
      // The sidebar animates at the breakpoint. Measure both siblings in the same frame.
      const [graph, filters] = await distribution.or(grades).evaluateAll(nodes =>
        nodes.map(node => node.getBoundingClientRect().toJSON())
      )
      if (!graph?.width || !filters?.width) throw new Error('Missing overview geometry')
      expect(graph.x + graph.width).toBeLessThanOrEqual(filters.x + 1)
      expect(Math.abs(graph.y + graph.height / 2 - filters.y - filters.height / 2)).toBeLessThanOrEqual(1)
      if (width === 1440) await expect(page.locator('tr.decision-row').nth(5)).toBeInViewport({ ratio: .99 })
    } else {
      await aligned(page, '.result-focus summary, .mode-button', 'top', 2)
      await aligned(page, '.result-focus summary, .mode-button', 'height', 2)
      await focus.click()
      await expect(page.getByTestId('result-focus-card').first()).toBeVisible()
      await expect(page.getByRole('heading', { name: '基金研判' })).toBeVisible()
      await focus.click()
      await mode.click()
      await expect(mode).toHaveAttribute('aria-pressed', 'true')
      await mode.click()
      await expect(mode).toHaveAttribute('aria-pressed', 'false')
      await page.evaluate(() => scrollTo(0, 0))
    }
    await noPageOverflow(page)
  }
})
