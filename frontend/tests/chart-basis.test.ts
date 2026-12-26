import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import type { ChartBar, ChartData } from '../src/lib/types'

// Exercise the real component projection and adapter; only the canvas library is mocked.
const mocked = vi.hoisted(() => ({ figures: new Map(), chart: {
  setPriceVolumePrecision: vi.fn(), applyNewData: vi.fn(), createIndicator: vi.fn(),
  createOverlay: vi.fn(), subscribeAction: vi.fn(), unsubscribeAction: vi.fn(),
  setBarSpace: vi.fn(), scrollToRealTime: vi.fn(), resize: vi.fn(),
  removeIndicator: vi.fn(), removeOverlay: vi.fn(),
} }))
vi.mock('klinecharts', () => ({
  init: () => mocked.chart, dispose: vi.fn(), registerIndicator: vi.fn(),
  registerOverlay: (overlay: { name: string; createPointFigures: unknown }) => mocked.figures.set(overlay.name, overlay.createPointFigures), ActionType: { OnCrosshairChange: 'crosshair' },
}))
import EtfChart from '../src/components/EtfChart.vue'

const wrappers: ReturnType<typeof mount>[] = []
const bar = (date: string, close: number, volume: number): ChartBar => ({
  date, open: close - 0.1, high: close + 0.2, low: close - 0.2, close,
  volume, amount: volume * close, indicators: { ma5: close },
})
function splitChart(extra: Partial<ChartData> = {}): ChartData {
  return {
    ts_code: '512480.SH', interval: '1d', available: true, adjust: 'none', qualification: 'UNKNOWN',
    bars: [bar('2026-09-01', 10, 100), bar('2026-09-02', 12, 120)],
    research_bars: [bar('2026-09-01', 5, 100), bar('2026-09-02', 6, 120)],
    basis_transition: true, raw_overlay_allowed: false, sr_overlay_allowed: false,
    // Trend geometry does not require horizontal support/resistance levels.
    research_sr_overlay_allowed: false, research_support_resistance: { levels: [] },
    support_resistance: null, cost_overlay_allowed: true, research_cost_overlay_allowed: false,
    studies: { levels: [], trend_lines: [{
      start_date: '2026-09-01', end_date: '2026-09-02', start_price: 5, end_price: 6,
    }] },
    ...extra,
  }
}
async function chart(data = splitChart()) {
  const wrapper = mount(EtfChart, { props: { data, cost: 11 } })
  wrappers.push(wrapper)
  await flushPromises()
  expect(wrapper.text()).not.toContain('图表初始化失败')
  return wrapper
}
function bars(): ChartBar[] { return mocked.chart.applyNewData.mock.calls.at(-1)?.[0] ?? [] }
function overlays() { return mocked.chart.createOverlay.mock.calls.map(call => call[0]) }
function trends() { return overlays().filter(item => item.name === 'segment') }
function expectTrend() {
  expect(trends()).toHaveLength(1)
  expect(trends()[0].points).toEqual([
    { timestamp: Date.parse('2026-09-01T07:00:00Z'), value: 5 },
    { timestamp: Date.parse('2026-09-02T07:00:00Z'), value: 6 },
  ])
  expect(trends()[0].styles.line.style).toBe('dashed')
}
async function basis(wrapper: ReturnType<typeof mount>, target: 'raw' | 'research') {
  mocked.chart.createOverlay.mockClear()
  mocked.chart.createIndicator.mockClear()
  await wrapper.get(`[data-testid="chart-basis-${target}"]`).trigger('click')
  await flushPromises()
}
async function all(wrapper: ReturnType<typeof mount>) {
  const button = wrapper.findAll('button').find(item => item.text() === '打开全部')!
  await button.trigger('click')
  await flushPromises()
}

describe('historical research markers', () => {
  async function draw(kinds: Array<'buy' | 'sell' | 'atr_warning'>) {
    const data = splitChart({ basis_transition: false, raw_overlay_allowed: true })
    const tradeSignals = kinds.map(kind => ({ date: '2026-09-02', kind, reason: kind + ' evidence' }))
    const wrapper = mount(EtfChart, { props: { data, tradeSignals } })
    wrappers.push(wrapper)
    await flushPromises()
    const points = overlays().filter(o => o.groupId === 'server_trade_signals')
    expect(points).toHaveLength(1)
    const point = points[0]
    const figures = mocked.figures.get('tradeSignalPoint')({
      coordinates: [{ x: 70, y: 80 }], bounding: { width: 200, height: 160 }, overlay: point,
    })
    return { point, figures, wrapper }
  }

  it('places a red buy marker below the low, keeping the same-day volatility alert', async () => {
    const { point, figures, wrapper } = await draw(['atr_warning', 'buy'])
    expect(point.points[0].value).toBeCloseTo(11.8)
    expect(figures[0].attrs.y).toBeGreaterThan(80)
    expect(figures[0].styles.color).toBe('#f3737c')
    expect(figures[1].attrs.text).toContain('买')
    expect(figures[1].attrs.text).toContain('◆')
    expect(wrapper.text()).toContain('五档')
  })

  it('places a green sell marker above the high', async () => {
    const { point, figures } = await draw(['sell'])
    expect(point.points[0].value).toBeCloseTo(12.2)
    expect(figures[0].attrs.y).toBeLessThan(80)
    expect(figures[0].styles.color).toBe('#4dba90')
    expect(figures[1].attrs.text).toContain('卖')
  })

  it('preserves both reasons and shows a single directionless conflict', async () => {
    const { point, figures, wrapper } = await draw(['sell', 'buy'])
    const evidence = wrapper.get('[data-testid="marker-reasons"]').text()
    expect(evidence).toContain('2026-09-02')
    expect(evidence).toContain('buy evidence')
    expect(evidence).toContain('sell evidence')
    expect(point.extendData.kind).toBe('conflict')
    expect(point.extendData.reason).toContain('buy evidence')
    expect(point.extendData.reason).toContain('sell evidence')
    expect(figures[0].attrs.text).not.toMatch(/[▲▼]/)
    expect(figures[1].attrs.text).toContain('分歧')
  })
})

beforeEach(() => {
  vi.clearAllMocks()
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
})
afterEach(() => { wrappers.splice(0).forEach(wrapper => wrapper.unmount()); vi.unstubAllGlobals() })

describe('raw and research chart price bases', () => {
  it('requires explicit raw permission during a price-basis transition', async () => {
    const data = splitChart({ raw_overlay_allowed: undefined })
    data.research_bars = data.research_bars!.map(item => ({ ...item, indicators: {
      kdj_j: 15, rsi14: 25, macd_hist: 0, atr_pct: 1,
    } }))
    const wrapper = mount(EtfChart, { props: {
      data,
      tradeSignals: [{ date: '2026-09-02', kind: 'buy' as const, reason: 'foreign-signal' }],
      tradeStructure: { schema_version: 'structure-v1', ts_code: '512480.SH', as_of: '2026-09-02', wyckoff_score: 1, dow_score: 1 },
    }, attrs: { tradeScore: { score: 99, tier: '可加', label: 'foreign-score' } } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(overlays().filter(item => ['server_trade_anchor', 'server_trade_signals'].includes(item.groupId))).toEqual([])
    expect(bars().map(item => item.close)).toEqual([10, 12])
    await basis(wrapper, 'research')
    expect(overlays().some(item => item.groupId === 'server_trade_anchor')).toBe(true)
    expect(overlays().some(item => item.groupId === 'server_trade_signals')).toBe(true)
    expect(JSON.stringify(overlays())).not.toContain('foreign-score')
    expect(JSON.stringify(overlays())).not.toContain('foreign-signal')
  })

  it('keeps same-code same-day scoring when a transition explicitly permits raw overlays', async () => {
    const data = splitChart({ raw_overlay_allowed: true })
    data.bars = data.bars.map(item => ({ ...item, indicators: { kdj_j: 15, rsi14: 25, macd_hist: 0, atr_pct: 1 } }))
    const wrapper = mount(EtfChart, { props: {
      data, tradeStructure: { schema_version: 'structure-v1', ts_code: '512480.SH', as_of: '2026-09-02', wyckoff_score: 1, dow_score: 1 },
    } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(overlays().some(item => item.groupId === 'server_trade_anchor' && item.extendData?.label === 'trade_score 54 · 观望 · 研究参考')).toBe(true)
  })

  it('does not accept an unbound external score without structure identity', async () => {
    const data = splitChart({ raw_overlay_allowed: true, basis_transition: false })
    const wrapper = mount(EtfChart, { props: { data }, attrs: { tradeScore: { score: 99, tier: '可加', label: 'unbound-score' } } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(overlays().filter(item => item.groupId === 'server_trade_anchor')).toEqual([])
    expect(bars()).toHaveLength(2)
  })

  it.each([
    ['wrong code', '159999.SZ', '2026-09-02', '512480.SH', '1d', '2026-09-02'],
    ['unknown code', '', '2026-09-02', '', '1d', '2026-09-02'],
    ['unknown date', '512480.SH', '', '512480.SH', '1d', '2026-09-02'],
    ['stale date', '512480.SH', '2026-09-01', '512480.SH', '1d', '2026-09-02'],
    ['future structure', '512480.SH', '2026-09-03', '512480.SH', '1d', '2026-09-02'],
    ['future candle', '512480.SH', '2999-01-01', '512480.SH', '1d', '2999-01-01'],
    ['invalid date', '512480.SH', '2026-02-30', '512480.SH', '1d', '2026-02-30'],
    ['minute candle', '512480.SH', '2026-09-02', '512480.SH', '30m', '2026-09-02T10:00:00+08:00'],
    ['weekly candle', '512480.SH', '2026-09-02', '512480.SH', '1w', '2026-09-02'],
  ])('does not score %s while keeping the candle', async (_case, structureCode, asOf, chartCode, interval, candleDate) => {
    const candle = { ...bar(candleDate, 6, 100), indicators: { kdj_j: 15, rsi14: 25, macd_hist: 0, atr_pct: 1 } }
    const data = splitChart({ ts_code: chartCode, interval, bars: [candle], raw_overlay_allowed: true, basis_transition: false })
    const wrapper = mount(EtfChart, { props: {
      data,
      tradeStructure: { schema_version: 'structure-v1', ts_code: structureCode, as_of: asOf, wyckoff_score: 1, dow_score: 1 },
    }, attrs: { tradeScore: { score: 99, tier: '可加', label: 'unbound-score' } } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(bars()).toHaveLength(1)
    expect(overlays().filter(item => item.groupId === 'server_trade_anchor')).toEqual([])
  })

  it('rejects supplied score and signal on mismatched raw candles and recomputes only from research candles', async () => {
    const data = splitChart()
    data.research_bars = data.research_bars!.map(item => ({ ...item, indicators: {
      kdj_j: 15, rsi14: 25, macd_hist: 0, atr_pct: 1,
    } }))
    const wrapper = mount(EtfChart, { props: {
      data,
      tradeSignals: [{ date: '2026-09-02', kind: 'buy' as const, reason: 'foreign-signal' }],
      tradeStructure: { schema_version: 'structure-v1', ts_code: '512480.SH', as_of: '2026-09-02', wyckoff_score: 1, dow_score: 1 },
    }, attrs: { tradeScore: { score: 99, tier: '可加', label: 'foreign-score' } } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(overlays().filter(item => ['server_trade_anchor', 'server_trade_signals'].includes(item.groupId))).toEqual([])
    await basis(wrapper, 'research')
    expect(overlays().some(item => item.groupId === 'server_trade_anchor' && item.name === 'tradeAnchorText')).toBe(true)
    expect(overlays().some(item => item.groupId === 'server_trade_signals' && item.extendData?.kind === 'buy')).toBe(true)
    expect(JSON.stringify(overlays())).not.toContain('foreign-score')
    expect(JSON.stringify(overlays())).not.toContain('foreign-signal')
    await basis(wrapper, 'raw')
    expect(overlays().filter(item => ['server_trade_anchor', 'server_trade_signals'].includes(item.groupId))).toEqual([])
  })

  it('keeps matching score and supplied signal on aligned raw candles', async () => {
    const data = splitChart({ raw_overlay_allowed: true, basis_transition: false })
    data.bars = data.bars.map(item => ({ ...item, indicators: { kdj_j: 15, rsi14: 25, macd_hist: 0, atr_pct: 1 } }))
    const wrapper = mount(EtfChart, { props: {
      data, tradeStructure: { schema_version: 'structure-v1', ts_code: '512480.SH', as_of: '2026-09-02', wyckoff_score: 1, dow_score: 1 },
      tradeSignals: [{ date: '2026-09-02', kind: 'buy' as const, reason: 'aligned-signal' }],
    } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(JSON.stringify(overlays())).toContain('trade_score 54 · 观望 · 研究参考')
    expect(JSON.stringify(overlays())).toContain('aligned-signal')
  })

  it('starts on raw candles and switches to the matching research-price series', async () => {
    const wrapper = await chart(splitChart({
      research_sr_overlay_allowed: true, research_support_resistance: { levels: [{ price: 5 }] },
    }))
    expect(bars().map(item => item.close)).toEqual([10, 12])
    expect(wrapper.get('[data-testid="chart-basis-raw"]').attributes('aria-pressed')).toBe('true')
    expect(wrapper.text()).toContain('原始行情按来源数值显示')
    expect(wrapper.find('[data-testid="chart-cost-label"]').exists()).toBe(true)
    await basis(wrapper, 'research')
    expect(bars().map(item => item.close)).toEqual([5, 6])
    expect(wrapper.get('[data-testid="chart-sr-toggle"]').attributes('disabled')).toBeUndefined()
    expect(wrapper.find('[data-testid="chart-cost-label"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('拆分调整研究价格')
  })


  it('returns to the available raw candles and label when a refresh loses research bars', async () => {
    const initial = splitChart()
    const wrapper = await chart(initial)
    await basis(wrapper, 'research')
    expect(bars().map(item => item.close)).toEqual([5, 6])

    await wrapper.setProps({ data: splitChart({ research_bars: [] }) })
    await flushPromises()
    expect(bars().map(item => item.close)).toEqual([10, 12])
    expect(wrapper.emitted('basis')?.at(-1)).toEqual(['raw'])
    expect(wrapper.text()).not.toContain('当前显示拆分调整研究价格')
    expect(wrapper.find('[data-testid="chart-cost-label"]').exists()).toBe(true)
  })

  it.each(['DERIVED', 'all'])('does not draw research-price trends on mismatched raw candles via %s', async selection => {
    const data = splitChart(), original = JSON.stringify(data)
    const wrapper = await chart(data)
    if (selection === 'all') await all(wrapper)
    else await wrapper.get('input[value="DERIVED"]').setValue(true)
    await flushPromises()
    expect(bars().map(({ open, high, low, close }) => ({ open, high, low, close })))
      .toEqual(data.bars.map(({ open, high, low, close }) => ({ open, high, low, close })))
    expect(bars().map(item => item.indicators)).toEqual([{}, {}])
    expect(bars().map(item => item.volume)).toEqual([100, 120])
    expect(overlays().filter(item => item.name === 'priceLine').map(item => item.points[0].value)).toEqual([11])
    const volume = wrapper.findAll('button').find(item => item.text() === '成交量')!
    await volume.trigger('click')
    expect(mocked.chart.createIndicator.mock.calls.some(call => call[0]?.name === 'VOL')).toBe(true)
    expect(trends()).toEqual([])
    expect(JSON.stringify(data)).toBe(original)
  })

  it('restores exact research trends and indicators, then hides them on every return to raw', async () => {
    const data = splitChart(), original = JSON.stringify(data)
    const wrapper = await chart(data)
    await wrapper.get('input[value="DERIVED"]').setValue(true)
    for (let round = 0; round < 2; round++) {
      await basis(wrapper, 'research')
      expect(bars().map(item => item.close)).toEqual([5, 6])
      expect(bars().map(item => item.indicators)).toEqual([{ ma5: 5 }, { ma5: 6 }])
      expect(mocked.chart.createIndicator.mock.calls.some(call => call[0] === 'SERVER_MA')).toBe(true)
      expect(wrapper.get('[data-testid="chart-sr-toggle"]').attributes('disabled')).toBeDefined()
      expectTrend()
      expect(overlays().some(item => item.name === 'priceLine')).toBe(false)
      await basis(wrapper, 'raw')
      expect(bars().map(item => item.close)).toEqual([10, 12])
      expect(bars().map(item => item.indicators)).toEqual([{}, {}])
      expect(mocked.chart.createIndicator.mock.calls.some(call => call[0] === 'SERVER_MA')).toBe(false)
      expect(trends()).toEqual([])
      expect(overlays().filter(item => item.name === 'priceLine').map(item => item.points[0].value)).toEqual([11])
      expect(JSON.stringify(data)).toBe(original)
      expect(data.qualification).toBe('UNKNOWN')
    }
  })

  it('preserves research trends when opening all, hiding all, and opening all again', async () => {
    const wrapper = await chart()
    await basis(wrapper, 'research')
    await all(wrapper)
    expectTrend()
    mocked.chart.createOverlay.mockClear()
    const hide = wrapper.findAll('button').find(item => item.text() === '隐藏全部')!
    await hide.trigger('click')
    expect(mocked.chart.removeOverlay).toHaveBeenLastCalledWith({ groupId: 'server_research_studies' })
    expect(trends()).toEqual([])
    await all(wrapper)
    expectTrend()
  })

  it.each([true, undefined])('keeps valid same-basis raw trends when raw_overlay_allowed is %s', async allowed => {
    const data = splitChart({
      bars: [bar('2026-09-01', 5, 100), bar('2026-09-02', 6, 120)],
      basis_transition: false, raw_overlay_allowed: allowed, cost_overlay_allowed: false,
    })
    const original = JSON.stringify(data)
    const wrapper = await chart(data)
    expect(wrapper.find('[data-testid="chart-basis-research"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="chart-sr-toggle"]').attributes('disabled')).toBeDefined()
    await wrapper.get('input[value="DERIVED"]').setValue(true)
    expect(bars().map(item => item.close)).toEqual([5, 6])
    expectTrend()
    expect(JSON.stringify(data)).toBe(original)
  })
})

describe('same-session decision comparison', () => {
  const structure = { schema_version: 'structure_v1', ts_code: '512480.SH', as_of: '2026-09-02', wyckoff_score: 1, dow_score: 1 }
  const decision = { ts_code: structure.ts_code, as_of: structure.as_of, grade: '减仓' }
  function daily(allowed = true) {
    const data = splitChart({ raw_overlay_allowed: allowed })
    data.bars = data.bars.map(item => ({ ...item, indicators: { kdj_j: 15, rsi14: 65, macd_hist: 0, atr_pct: 1 } }))
    return data
  }
  it('explains opposite directions without altering the score or inventing a trade', async () => {
    const wrapper = mount(EtfChart, { props: { data: daily(), tradeStructure: structure, boardReference: decision } })
    wrappers.push(wrapper)
    await flushPromises()
    const text = wrapper.get('[data-testid="score-disagreement"]').text()
    expect(text).toContain('2026-09-02')
    expect(text).toContain('减仓')
    expect(text).toContain('62')
    expect(text).toContain('可试')
    expect(overlays().some(item => item.extendData?.label === '研究强度 62 · 方向分歧')).toBe(true)
    expect(overlays().filter(item => item.groupId === 'server_trade_signals').map(item => item.extendData.kind))
      .toEqual(['atr_warning', 'atr_warning'])
    await wrapper.setProps({ boardReference: { ...decision, grade: '可入场' } })
    await flushPromises()
    expect(wrapper.find('[data-testid="score-disagreement"]').exists()).toBe(false)
    expect(overlays().some(item => item.extendData?.label === 'trade_score 62 · 可试 · 研究参考')).toBe(true)
  })

  it.each([
    { ...decision, as_of: '2026-09-01' }, { ...decision, ts_code: '510300.SH' },
    { ...decision, grade: '数据异常' }, { ...decision, grade: '观望' },
  ])('does not compare a different day, code or non-directional grade %o', async boardReference => {
    const wrapper = mount(EtfChart, { props: { data: daily(), tradeStructure: structure, boardReference } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(wrapper.find('[data-testid="score-disagreement"]').exists()).toBe(false)
  })

  it('drops the comparison on incomplete candles and out-of-date structure, then recomputes on refresh', async () => {
    const data = daily()
    data.bars.at(-1)!.is_partial = true
    const wrapper = mount(EtfChart, { props: { data, tradeStructure: structure, boardReference: decision } })
    wrappers.push(wrapper)
    await flushPromises()
    const warning = () => wrapper.find('[data-testid="score-disagreement"]').exists()
    expect(warning()).toBe(false)
    await wrapper.setProps({ data: daily(), tradeStructure: { ...structure, as_of: '2026-09-01' } })
    await flushPromises()
    expect(warning()).toBe(false)
    await wrapper.setProps({ tradeStructure: structure })
    await flushPromises()
    expect(warning()).toBe(true)
    await wrapper.setProps({ data: daily(false) })
    await flushPromises()
    expect(warning()).toBe(false)
    await wrapper.get('[data-testid="chart-basis-research"]').trigger('click')
    await flushPromises()
    expect(warning()).toBe(false) // No research indicators in this fixture.
  })

  it('hides both comparison and strength on a blocked raw basis', async () => {
    const wrapper = mount(EtfChart, { props: { data: daily(false), tradeStructure: structure, boardReference: decision } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(wrapper.find('[data-testid="score-disagreement"]').exists()).toBe(false)
    expect(overlays().some(item => item.groupId === 'server_trade_anchor')).toBe(false)
  })

  it('keeps the original negative tier when the board leans positive', async () => {
    const data = daily()
    data.bars = data.bars.map(item => ({ ...item, indicators: { kdj_j: 98, rsi14: 20, macd_hist: -1, atr_pct: 2 } }))
    const wrapper = mount(EtfChart, { props: { data, tradeStructure: structure, boardReference: { ...decision, grade: '可试探' } } })
    wrappers.push(wrapper)
    await flushPromises()
    expect(wrapper.get('[data-testid="score-disagreement"]').text()).toContain('可减')
  })
})
