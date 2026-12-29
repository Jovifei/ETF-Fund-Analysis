import { test, expect } from '@playwright/test'

test('mobile shows row freshness before opening indicators in a fresh batch', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const generation = 102
  const generated_at = '2026-10-23T06:50:00+00:00'
  const cases = [
    { name: '同日旧报价', data_status: 'quote_stale_at_snapshot_generation',
      quote: { source_time: '2026-10-23T05:00:00+00:00', status: 'stale' }, label: '报价已过期' },
    { name: '跨日旧报价', data_status: 'quote_stale_at_snapshot_generation',
      quote: { source_time: '2026-10-22T07:00:00+00:00', status: 'stale' }, label: '报价已过期' },
    { name: '仅历史数据', data_status: 'historical_price_only', label: '仅历史价格' },
    { name: '报价源时间未知', data_status: 'quote_source_time_missing', label: '源时间缺失' },
    { name: '缺少指标', data_status: 'indicator_missing', label: '指标未形成' },
    { name: '演示标的', data_status: 'quote_stale_at_snapshot_generation',
      quote: { is_mock: true }, label: '演示数据' },
  ]
  const rows = cases.map(({ name, data_status, quote }, index) => ({
    ts_code: `${510300 + index}.SH`,
    name,
    data_status,
    quote,
    grade: '观望',
    history: [{ date: '2026-10-22', close: 5 }],
  }))
  const meta = { generation, is_stale: false, research_source: 'local_bundle', generated_at, actionable: false }
  await page.route('**/api/workspace/overview?*', route => route.fulfill({ json: { ...meta, total: rows.length } }))
  await page.route('**/api/decision-board?*', route => route.fulfill({ json: {
    ...meta, rows, snapshot_id: 'controlled-102', horizons: [1, 3, 7, 20, 60],
  } }))

  await page.goto('/')
  await page.getByLabel('账户', { exact: true }).fill('browser-admin')
  await page.getByLabel('密码', { exact: true }).fill('test-only-browser-pass')
  await page.getByRole('button', { name: '登录并进入总览' }).click()
  await expect(page.getByTestId('local-bundle-generation')).toHaveText('ETF 研究快照 · 6 只标的')
  for (const { name, label } of cases) {
    const row = page.getByTestId('mobile-decision-row').filter({ hasText: name })
    await row.scrollIntoViewIfNeeded()
    await expect(row.getByText(label, { exact: true })).toBeVisible()
    await expect(row.locator('details[open]')).toHaveCount(0)
    await expect(row.getByText('收盘快照·非实时', { exact: true })).toHaveCount(0)
  }
})

test('authenticated controlled replay pins one generation and hides cloud collection', async ({ page }, info) => {
  const generation = 101, requested: string[] = [], writes: string[] = [], indexHistory: string[] = [], minuteHistory: string[] = []
  const asOf = '2026-10-23T07:00:00+00:00'
  const meta = { generation, research_source: 'local_bundle', is_stale: true, actionable: false }
  const context = { ...meta, read_contract: 'local-display-context-read-v1',
    generated_at: asOf, expires_at: '2026-10-23T07:05:00+00:00', read_at: '2026-10-23T08:00:00+00:00',
    source_as_of: '2026-10-23', refreshed_at: '2026-10-23T06:30:00+00:00', refreshed_in_slot: false,
    is_expired: true, historical_identity: true, available: true,
    availability: 'carried_forward', reason: 'fast_slot_reuses_same_day_refresh',
    research_only: true, provider_called: false, calibration_status: 'not_calibrated', index_history_available: false }
  const observations = [{ context_id: 'cn-csi300', context_kind: 'index', label: '受控指数观测', observed_value: 100,
    source: 'controlled-replay', source_timestamp: asOf, freshness: 'historical' }]
  page.on('request', request => {
    if (/\/api\/(workspace\/(market-context|sectors|indexes|instruments\/510300\.SH(?:\/chart)?)|decision-board)\?/.test(request.url())) requested.push(request.url())
    if (request.method() === 'POST' && /\/api\/workspace\//.test(request.url())) writes.push(request.url())
    if (request.method() === 'GET' && /\/api\/workspace\/indexes\//.test(request.url())) indexHistory.push(request.url())
    if (request.method() === 'GET' && /\/api\/workspace\/instruments\/510300\.SH\/chart\?/.test(request.url()) &&
      ['30m', '60m'].includes(new URL(request.url()).searchParams.get('interval') ?? '')) minuteHistory.push(request.url())
  })
  await page.route('**/api/workspace/overview?*', route => route.fulfill({ json: { ...meta, rows: [], total: 1,
    input_observation: { type: 'settled_daily_research', source_session: '2026-10-23', is_realtime: false } } }))
  await page.route('**/api/workspace/market-context?*', route => route.fulfill({ json: {
    ...context, latest_view: [...observations, { context_id: 'missing-index', context_kind: 'index',
      label: '缺失指数', observed_value: null, freshness: 'unavailable', display_time: { status: 'unavailable', note: '数据源本次无记录' } }] } }))
  await page.route('**/api/workspace/sectors?*', route => route.fulfill({ json: {
    ...meta, boards: [], availability: 'unavailable', reason: 'optional_refresh_failed' } }))
  await page.route('**/api/workspace/indexes?*', route => route.fulfill({ json: { ...context, items: observations } }))
  await page.route('**/api/decision-board?*', route => route.fulfill({ json: {
    ...meta, rows: [{ ts_code: '510300.SH', name: '受控标的', grade: '可加仓',
      history: [{ date: '2026-10-22', close: 5 }],
      entry_exit_ref: { support_zone: { low: 4.7, high: 4.8 }, resistance_zone: { low: 5.2, high: 5.3 } } }],
    snapshot_id: 'controlled-101', generated_at: asOf, counts: {}, horizons: [1,3,7,20,60] } }))
  await page.goto('/')
  await page.getByLabel('账户', { exact: true }).fill('browser-admin')
  await page.getByLabel('密码', { exact: true }).fill('test-only-browser-pass')
  await page.getByRole('button', { name: '登录并进入总览' }).click()
  await expect(page.getByTestId('local-bundle-generation')).toHaveText('2026-10-23 收盘结果 · 1 只标的 · 非实时 · 仅供回看')
  await expect(page.getByTestId('result-counts')).toContainText('可加仓 1')
  const summary = page.getByTestId('local-bundle-generation')
  await expect(summary).toBeVisible()
  const grades = page.getByRole('group', { name: '按研究结论筛选' })
  await expect(grades).toHaveAccessibleDescription('2026-10-23 收盘结果 · 1 只标的 · 非实时 · 仅供回看')
  const firstCard = page.getByTestId('result-focus-card')
  await expect(firstCard).toBeHidden()
  const focus = page.locator('.result-focus > summary')
  await expect(focus).toContainText('优先关注 1')
  await focus.focus()
  await page.keyboard.press('Enter')
  await expect(firstCard).toBeVisible()
  await expect(firstCard).toContainText('4.700–4.800')
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByTestId('result-focus-card')).toBeVisible()
  // The shell animates its desktop-to-mobile width after a viewport change.
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth), { timeout: 5000 }).toBeLessThanOrEqual(390)
  await page.screenshot({ path: info.outputPath('controlled-results-mobile.png') })
  await page.setViewportSize({ width: 1440, height: 1050 })
  const batchDetails = page.getByTestId('local-bundle-diagnostics')
  await batchDetails.locator('summary').click()
  await expect(batchDetails).toContainText('批次 101')
  await batchDetails.locator('summary').click()
  await page.locator('#market-pulse').focus()
  expect((await page.request.get('/api/auth/me')).ok()).toBeTruthy()
  const contextStatus = page.getByTestId('market-context-status')
  await expect(contextStatus.getByRole('status')).toHaveText('最近可用观察 · 1/2 项可用 · 仅供回看')
  await expect(contextStatus.getByText('缺失指数 · 数据源本次无记录')).toBeHidden()
  await contextStatus.locator('summary').click()
  await expect(contextStatus.getByText('缺失指数 · 数据源本次无记录')).toBeVisible()
  await expect(contextStatus).toContainText('沿用既有数据')
  await expect(contextStatus).toContainText('本时段沿用同日已存观察，未重新采集。')
  await expect(contextStatus).toContainText('展示包已过期')
  await expect(contextStatus).toContainText('历史版本')
  await expect(contextStatus).toContainText('批次 101 · 来源日期 2026-10-23')
  await expect(contextStatus).toContainText('生成 10/23 15:00')
  await expect(contextStatus).toContainText('上下文更新 10/23 14:30')
  await expect(contextStatus).toContainText('读取 10/23 16:00')
  await expect(page.getByTestId('sector-status')).toContainText('采集失败')
  await expect(page.getByRole('button', { name: '同步市场目录与板块' })).toHaveCount(0)
  const contextCard = page.locator('.market-context-card').filter({ hasText: '受控指数观测' })
  await expect(contextCard).toContainText('最近历史收盘 · controlled-replay · 2026-10-23 · 历史日线观察')
  await expect(contextCard).toContainText('本地展示包未发布指数历史')
  await expect(contextCard).not.toHaveAttribute('role', 'button')
  await expect(contextCard).not.toHaveAttribute('tabindex', '0')
  await expect(page.getByRole('button', { name: '查看受控指数观测历史数据' })).toHaveCount(0)
  await contextCard.click()
  await expect(page.getByRole('button', { name: '下载指数历史' })).toHaveCount(0)
  await page.screenshot({ path: info.outputPath('controlled-local-bundle.png') })
  expect(requested.length).toBeGreaterThanOrEqual(4)
  expect(requested.every(url => new URL(url).searchParams.get('generation') === String(generation))).toBe(true)
  expect(indexHistory).toEqual([])
  expect(writes).toEqual([])

  await page.route(/\/api\/workspace\/instruments\/510300\.SH(?:\?.*)?$/, route => route.fulfill({ json: {
    ...meta, instrument: { ts_code: '510300.SH', name: '受控标的', kind: 'ETF', theme_l1: '测试', theme_l2: '' },
    quote: { price: 10, status: 'stale' }, decision: null, snapshot_id: 'controlled-101', decision_time: asOf,
    read_as_of: asOf, indicator_values: {}, indicator_version: null, indicator_as_of: null,
    forecasts: {}, support_resistance: null, holding: null, forecast_scenario: null } }))
  await page.route('**/api/workspace/instruments/510300.SH/chart?*', route => route.fulfill({ json: {
    ...meta, ts_code: '510300.SH', interval: '1d', available: true, as_of: asOf,
    bars: [{ date: '2026-10-22', open: 10, high: 10.4, low: 9.6, close: 10, volume: null, amount: null, indicators: {} }],
    research_bars: [{ date: '2026-10-22', open: 5, high: 5.2, low: 4.8, close: 5, volume: null, amount: null, indicators: {} }],
    basis_transition: true, raw_overlay_allowed: false, sr_overlay_allowed: false,
    research_sr_overlay_allowed: true,
    research_support_resistance: { nearest_support: { price: 4.8, kind: 'support' },
      nearest_resistance: { price: 5.2, kind: 'resistance' }, levels: [] },
  } }))
  await page.getByTestId('result-focus-link').click()
  await expect(page).toHaveURL(/\/etf\/510300\.SH\?generation=101$/)
  await expect(page.getByTestId('local-history-read-only')).toBeVisible()
  await expect(page.getByRole('button', { name: '补齐历史并加入研究池' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '30 分钟', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '小时 K', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '日 K', exact: true })).toBeVisible()
  await expect(page.getByTestId('chart-basis-research')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByTestId('local-history-read-only')).toHaveText(/本机结果只读/)
  await expect(page.getByText('较研究收盘 -4.00%', { exact: false })).toBeVisible()
  await expect(page.getByText('较研究收盘 +4.00%', { exact: false })).toBeVisible()
  const levels = page.getByLabel('当前支撑压力快照价位')
  await expect(levels).toContainText('支撑 4.800')
  await expect(levels).toContainText('压力 5.200')
  await page.getByTestId('chart-basis-raw').click()
  await expect(levels).toHaveCount(0)
  await expect(page.getByText('较研究收盘', { exact: false })).toHaveCount(0)
  expect(requested.some(url => new URL(url).pathname === '/api/workspace/instruments/510300.SH')).toBe(true)
  expect(requested.some(url => new URL(url).pathname === '/api/workspace/instruments/510300.SH/chart')).toBe(true)
  expect(requested.every(url => new URL(url).searchParams.get('generation') === String(generation))).toBe(true)
  expect(indexHistory).toEqual([])
  expect(minuteHistory).toEqual([])
  expect(writes).toEqual([])
})
