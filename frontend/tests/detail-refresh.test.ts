import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import Detail from '../src/views/Detail.vue'
import { api } from '../src/lib/api'

vi.mock('../src/lib/api', () => ({ api: vi.fn(), errorText: () => 'error' }))
const cleanup: Array<() => void> = []
let detailReads = 0

const detail = {
  instrument: { ts_code: '510300.SH', name: '沪深300ETF', kind: 'ETF', theme_l1: '宽基', theme_l2: '沪深300' },
  decision: null, snapshot_id: 'snapshot-1', decision_time: '2026-09-23T10:00:00+08:00', read_as_of: '2026-09-23T10:00:01+08:00',
  quote: { price: 4, change_ratio: 0, status: 'recent_observation', source_time: '2026-09-23T10:00:00+08:00', fetched_at: '2026-09-23T10:00:01+08:00', source: 'fixture' },
  availability: {
    instrument: { status: 'active', reason_code: null }, price: { status: 'available', reason_code: null },
    history: { status: 'available', reason_code: null }, price_basis: { status: 'aligned', reason_code: null },
    indicators: { status: 'unavailable', reason_code: 'indicator_values_unavailable' },
    volume: { status: 'unavailable', reason_code: 'volume_missing_or_unverified' },
    forecasts: { status: 'unavailable', reason_code: 'forecast_not_generated' }, decision: { status: 'unavailable', reason_code: 'decision_not_generated' },
  },
  decision_explanation: { conclusion: null, primary_basis: null, comparison: { status: 'unavailable', reason_code: 'decision_not_generated' }, evidence_caveats: ['decision_not_generated', 'forecast_not_generated'], computed_at: null, actionable: false },
  indicator_values: {}, indicator_version: null, indicator_as_of: null, forecasts: {},
  support_resistance: null, holding: null, forecast_scenario: null,
}
const chart = { ts_code: '510300.SH', interval: '1d', available: true, bars: [], reason: 'fixture', adjust: 'none', display_price_basis: 'source_adjustment:none', research_price_basis: 'source_adjustment:none', input_hash: 'input-fixture', series_id: 'series-fixture', indicator_basis: 'fixture-basis', computed_at: '2026-09-23T10:00:02+08:00', source_as_of: '2026-09-23', as_of: '2026-09-23T10:00:01+08:00' }

async function openDetail(pageStateStub = true, path = '/etf/510300.SH') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/etf/:code', component: Detail },
      { path: '/holdings', component: { template: '<div />' } },
    ],
  })
  await router.push(path)
  await router.isReady()
  const stubs = {
    PageState: pageStateStub ? { template: '<div><slot /></div>' } : false,
    Badge: true, FavoriteButton: true,
    EtfChart: { props: ['data', 'tradeStructure', 'tradeScore', 'boardReference'], template: '<div data-testid="chart-as-of" :data-board="boardReference?.grade" :data-structure="tradeStructure?.wyckoff_score ?? \'\'" :data-score="tradeScore?.score ?? \'\'">{{data.as_of}}</div>' },
    HistoryLoader: true, IndicatorReadings: true, OutlookPanel: true, ResearchPanel: true,
  }
  const wrapper = mount(Detail, {
    global: {
      plugins: [router],
      stubs,
    },
  })
  cleanup.push(() => wrapper.unmount())
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.mocked(api).mockClear()
  detailReads = 0
  Object.defineProperty(document, 'hidden', { configurable: true, value: false })
  vi.mocked(api).mockImplementation(async (path: string) => {
    if (path.includes('/chart?')) return { ...chart, as_of: new URL(path, 'http://localhost').searchParams.get('as_of') }
    detailReads += 1
    return { ...detail, read_as_of: `2026-09-23T10:00:${String(detailReads).padStart(2, '0')}+08:00` }
  })
})

afterEach(() => {
  cleanup.splice(0).forEach(unmount => unmount())
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('detail data refresh lifecycle', () => {
  it('identifies each known evidence gap and keeps an unrecognized cause visible', async () => {
    vi.mocked(api).mockImplementation(async (path: string) => {
      const resource = '/api/workspace/instruments/' + detail.instrument.ts_code
      if (path.startsWith(resource + '/chart?')) return chart
      if (path.split('?')[0] !== resource) throw new Error('Unexpected detail route')
      return { ...detail, decision_explanation: {
        ...detail.decision_explanation,
        evidence_caveats: ['price_basis_mismatch', 'sectors_optional_not_refreshed', 'market_context_optional_not_refreshed', 'new_code'],
      } }
    })
    const wrapper = await openDetail()
    expect(wrapper.get('p.warning-notice[role="status"]').text()).toBe(
      '原始行情与调整研究口径不同，无法映射的叠加线已隐藏。本批次未取得可展示的板块数据。' +
      '本批次未取得可展示的市场背景数据。当前研究受限，具体原因尚未识别。',
    )
  })

  it.each([
    ['完整同批次', {}, '减仓'],
    ['缺少详情批次', { generation: undefined }, null],
    ['评级冲突', { decision: { ts_code: '510300.SH', grade: '减仓', grade_final: '可入场' } }, null],
    ['输入冲突', { indicator_input_hash: 'newer' }, null],
    ['序列冲突', { chart_series_id: 'other' }, null],
    ['盘中预估', { indicator_basis: 'intraday_provisional_research' }, null],
    ['日期冲突', { daily_as_of: '2026-09-22' }, null],
    ['不同标的', { decision: { ts_code: '512480.SH', grade: '减仓' } }, null],
  ] as const)('passes only the aligned board reference to the chart (%s)', async (_, extra, expected) => {
    vi.mocked(api).mockImplementation(async (path: string) => path.includes('/chart?')
      ? { ...chart, generation: 42 }
      : { ...detail, generation: 42, indicator_as_of: '2026-09-23', daily_as_of: '2026-09-23',
          indicator_input_hash: chart.input_hash, chart_series_id: chart.series_id,
          decision: { ts_code: '510300.SH', grade: '减仓' }, ...extra })
    const wrapper = await openDetail()
    expect(wrapper.get('[data-testid="chart-as-of"]').attributes('data-board') ?? null).toBe(expected)
  })

  it.each([
    [{}, true], [{ generation: 43 }, false], [{ series_id: 'other' }, false],
    [{ ts_code: 'different-instrument' }, false], [{ as_of: '2026-09-23T10:01:00+08:00' }, false],
    [{ source_as_of: '2026-09-22' }, false],
  ] as const)('only plots closes from the same detail, read time and series %#', async (changes, shown) => {
    const bars = [{ date: '2026-09-22', close: 1.11 }, { date: '2026-09-23', close: 1.12 }]
    vi.mocked(api).mockImplementation(async (path: string) => path.includes('/chart?')
      ? { ...chart, bars, generation: 42, ...changes }
      : { ...detail, daily_as_of: chart.source_as_of, chart_series_id: chart.series_id, generation: 42 })
    const wrapper = await openDetail()
    expect(wrapper.find('[data-testid="close-history"]').exists()).toBe(shown)
  })

  it.each([
    { status: 'historical_close', price_basis: undefined },
    { status: 'stale', price_basis: 'historical_close' },
    { status: 'observed', price_basis: 'historical_close' },
  ])('does not attach a quote move to a $status close', async fields => {
    vi.mocked(api).mockImplementation(async (path: string) => path.includes('/chart?') ? chart : {
      ...detail, quote: { ...detail.quote, ...fields, price: 3.21, change_ratio: 0.0123, source_time: '2026-09-17' },
    })
    const card = (await openDetail()).get('[data-testid="detail-result-cards"] article')
    expect(card.text()).toContain('历史收盘')
    expect(card.text()).not.toContain('historical_close')
    expect(card.text()).toContain('3.210')
    expect(card.text()).toContain('2026-09-17')
    expect(card.text()).not.toContain('1.23%')
    expect(card.text()).not.toContain('报价涨跌')
  })

  it('presents price and key levels before detailed research explanations', async () => {
    const wrapper = await openDetail()
    const values = wrapper.get('[data-testid="detail-result-cards"]')
    const explanation = wrapper.get('[data-testid="decision-explanation"]')
    expect(values.element.compareDocumentPosition(explanation.element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(values.text()).toContain('最后观测价格')
    expect(values.text()).toContain('报价涨跌')
    expect(values.get('article').text()).toContain('0.00%')
    expect(values.text()).toContain('支撑带')
    expect(values.text()).toContain('压力带')
    expect(values.text()).toContain('我的每份成本')
    const summary = wrapper.get('[data-testid="detail-research-summary"]')
    expect(summary.text()).toContain('指标截至 未知')
    expect(summary.element.compareDocumentPosition(values.element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('passes structure rather than a raw-basis score to the chart', async () => {
    vi.mocked(api).mockImplementation(async (path: string) => path.includes('/chart?')
      ? { ...chart, raw_overlay_allowed: false, bars: [{ date: '2026-09-23', close: 4, indicators: {} }] }
      : { ...detail, decision: { structure_v1: { wyckoff_score: 1, dow_score: 1 } } })
    const wrapper = await openDetail()
    const rendered = wrapper.get('[data-testid="chart-as-of"]')
    expect(rendered.attributes('data-structure')).toBe('1')
    expect(rendered.attributes('data-score')).toBe('')
  })

  it('moves a retired pinned generation to latest only after an explicit click', async () => {
    vi.mocked(api).mockImplementation(async (path: string) => {
      const url = new URL(path, 'http://localhost')
      if (url.searchParams.get('generation') === '7') throw new Error('generation retired')
      return path.includes('/chart?') ? { ...chart, generation: 8 } : { ...detail, generation: 8 }
    })
    const wrapper = await openDetail(false, '/etf/510300.SH?generation=7&tab=chart&mode=1430')
    expect(wrapper.find('[role="alert"]').exists()).toBe(true)
    await vi.advanceTimersByTimeAsync(60_000)
    await flushPromises()
    expect(vi.mocked(api).mock.calls.every(([path]) => new URL(path, 'http://localhost').searchParams.get('generation') === '7')).toBe(true)
    const latest = wrapper.get('[data-testid="read-latest-generation"]')
    const href = new URL(latest.attributes('href')!, 'http://localhost')
    expect(href.searchParams.has('generation')).toBe(false)
    expect(href.searchParams.get('tab')).toBe('chart')
    expect(href.searchParams.get('mode')).toBe('1430')
    await latest.trigger('click')
    await flushPromises()
    const paths = vi.mocked(api).mock.calls.map(([path]) => String(path))
    const chartRequest = paths.find(path => path.includes('/chart?'))!
    expect(new URL(chartRequest, 'http://localhost').searchParams.get('generation')).toBe('8')
    expect(new URL(chartRequest, 'http://localhost').searchParams.get('as_of')).toBe(detail.read_as_of)
    expect(wrapper.find('[data-testid="chart-as-of"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="read-latest-generation"]').exists()).toBe(false)
  })

  it('visibly labels expired local bundles instead of inheriting fresh quote status', async () => {
    vi.mocked(api).mockImplementation(async (path: string) => path.includes('/chart?')
      ? chart : { ...detail, generation: 7, is_stale: true })
    const wrapper = await openDetail()
    expect(wrapper.get('[data-testid="local-bundle-status"]').text()).toContain('当前为历史数据，仅供回看')
  })
  it('pins local chart requests to the returned generation', async () => {
    vi.mocked(api).mockImplementation(async (path: string) => path.includes('/chart?')
      ? { ...chart, generation: 7 }
      : { ...detail, generation: 7 })
    const wrapper = await openDetail()
    const request = vi.mocked(api).mock.calls.map(([path]) => String(path)).find(path => path.includes('/chart?'))!
    expect(new URL(request, 'http://localhost').searchParams.get('generation')).toBe('7')
    expect(wrapper.find('[data-testid="chart-as-of"]').exists()).toBe(true)
  })

  it('rejects another generation even when capture timestamps happen to match', async () => {
    vi.mocked(api).mockImplementation(async (path: string) => path.includes('/chart?')
      ? { ...chart, generation: 8 }
      : { ...detail, generation: 7 })
    const wrapper = await openDetail()
    expect(wrapper.find('[data-testid="chart-as-of"]').exists()).toBe(false)
  })

  it('shows source, fetch, calculation and snapshot times as separate fields', async () => {
    const wrapper = await openDetail()
    const freshness = wrapper.get('[data-testid="detail-freshness"]')
    expect(freshness.text()).toContain('10:00:00')
    expect(freshness.text()).toContain('10:00:01')
    expect(freshness.text()).toContain('10:00:02')
    expect(freshness.text()).toContain('snapshot-1')
    expect(freshness.text()).toContain('fixture-basis')
    expect(freshness.text()).toContain('source_adjustment:none')
  })

  it('pins chart reads to the detail response time', async () => {
    const wrapper = await openDetail()
    const chartRequest = vi.mocked(api).mock.calls.map(([path]) => String(path)).find(path => path.includes('/chart?'))
    expect(chartRequest).toBeTruthy()
    expect(new URL(chartRequest!, 'http://localhost').searchParams.get('as_of')).toBe('2026-09-23T10:00:01+08:00')
    expect(wrapper.get('[data-testid="chart-as-of"]').text()).toBe('2026-09-23T10:00:01+08:00')
  })

  it('explains a missing decision without hiding an available price', async () => {
    const wrapper = await openDetail()
    expect(wrapper.get('.page-heading').text()).toContain('研究决策未生成')
    expect(wrapper.get('[data-testid="decision-explanation"]').text()).toContain('当前没有生成研究决策快照')
    expect(wrapper.text()).toContain('4.000')
    expect(wrapper.text()).toContain('当前没有可用预测')
  })

  it('labels a disabled catalog item while preserving its available quote', async () => {
    const implementation = vi.mocked(api).getMockImplementation()!
    vi.mocked(api).mockImplementation(async path => {
      if (path.includes('/chart?')) return implementation(path)
      const value = await implementation(path) as typeof detail
      return { ...value, instrument: { ...detail.instrument, enabled: false }, availability: {
        ...detail.availability, instrument: { status: 'disabled', reason_code: 'instrument_disabled' },
      } }
    })
    const wrapper = await openDetail()
    expect(wrapper.text()).toContain('该标的未启用研究池')
    expect(wrapper.text()).toContain('4.000')
  })

  it('explains an empty history without replacing price with a fake candle', async () => {
    const implementation = vi.mocked(api).getMockImplementation()!
    vi.mocked(api).mockImplementation(async path => {
      if (path.includes('/chart?')) return { ...chart, available: false, bars: [], reason: 'history_not_prepared', as_of: new URL(path, 'http://localhost').searchParams.get('as_of') }
      const value = await implementation(path) as typeof detail
      return { ...value, availability: { ...detail.availability, history: { status: 'unavailable', reason_code: 'history_not_prepared' } } }
    })
    const wrapper = await openDetail()
    expect(wrapper.text()).toContain('尚未准备历史行情')
    expect(wrapper.text()).toContain('4.000')
    expect(wrapper.text()).not.toContain('0.000')
  })

  it('re-reads quote and chart after one visible refresh interval', async () => {
    const wrapper = await openDetail()
    expect(api).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(60_000)
    await flushPromises()
    expect(api).toHaveBeenCalledTimes(4)
  })

  it('stops while hidden and refreshes immediately when visible again', async () => {
    const wrapper = await openDetail()
    expect(api).toHaveBeenCalledTimes(2)
    Object.defineProperty(document, 'hidden', { configurable: true, value: true })
    document.dispatchEvent(new Event('visibilitychange'))
    await vi.advanceTimersByTimeAsync(120_000)
    expect(api).toHaveBeenCalledTimes(2)
    Object.defineProperty(document, 'hidden', { configurable: true, value: false })
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    expect(api).toHaveBeenCalledTimes(4)
  })

  it('keeps the last detail visible when a background refresh fails', async () => {
    const implementation = vi.mocked(api).getMockImplementation()!
    let failDetail = false
    vi.mocked(api).mockImplementation(async path => {
      if (failDetail && !path.includes('/chart?')) throw new Error('detail unavailable')
      return implementation(path)
    })
    const wrapper = await openDetail(false)
    failDetail = true
    await vi.advanceTimersByTimeAsync(60_000)
    await flushPromises()

    expect(wrapper.get('[role="status"]').text()).toContain('详情刷新失败')
    expect(wrapper.text()).toContain('4.000')
  })

  it('shows chart request errors inside the chart while keeping quote details visible', async () => {
    const implementation = vi.mocked(api).getMockImplementation()!
    vi.mocked(api).mockImplementation(async path => {
      if (path.includes('/chart?')) throw new Error('chart unavailable')
      return implementation(path)
    })
    const wrapper = await openDetail(false)

    expect(wrapper.get('[role="alert"]').text()).toContain('暂时无法载入')
    expect(wrapper.text()).toContain('4.000')
  })

  it('clears the refresh schedule after the detail page unmounts', async () => {
    const wrapper = await openDetail()
    expect(api).toHaveBeenCalledTimes(2)
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(120_000)
    expect(api).toHaveBeenCalledTimes(2)
  })
})


describe('forecast evidence in local display mode', () => {
  it('reads only the selected bundle and distinguishes absent results from an observed zero', async () => {
    vi.mocked(api).mockImplementation(async (path: string) => {
      if (path.includes('/chart?')) return chart
      return {
        ...detail, research_source: 'local_bundle', generation: 8,
        availability: { ...detail.availability, forecasts: { status: 'available', reason_code: null } },
        forecasts: {
          '1': { p_up: 0, expected_return: 0, sample_count: 80, calibration_status: 'not_calibrated' },
          '20': { p_up: null, expected_return: null, unavailable_reason: 'insufficient_independent_windows' },
          '60': { p_up: null, expected_return: null, sample_count: 80,
            effective_non_overlapping_neighbor_count: 7, minimum_effective_windows: 10,
            unavailable_reason: 'insufficient_independent_windows' },
        },
      }
    })
    const wrapper = await openDetail(true, '/etf/510300.SH?tab=forecast&generation=8')
    expect(wrapper.find('outlook-panel-stub').exists()).toBe(false)
    const cards = wrapper.findAll('.forecast-card')
    expect(cards).toHaveLength(5)
    expect(cards[0]!.text()).toContain('历史相似样本上涨频率 0%')
    expect(cards[3]!.text()).toContain('独立区间不足')
    expect(cards[3]!.text()).not.toContain('至少')
    expect(cards[4]!.text()).toContain('3个月')
    expect(cards[4]!.text()).toContain('独立区间 7 个，至少需要 10 个')
    expect(cards[4]!.text()).not.toContain('0%')
    expect(wrapper.text()).not.toContain('上涨概率')
    expect(vi.mocked(api).mock.calls.some(([path]) => path.includes('research-outlook'))).toBe(false)
  })

  it('preserves the database research panel', async () => {
    const wrapper = await openDetail(true, '/etf/510300.SH?tab=forecast')
    expect(wrapper.find('outlook-panel-stub').exists()).toBe(true)
  })
})


it('keeps a local forecast visible when an older record omits other availability modules', async () => {
  vi.mocked(api).mockImplementation(async (path: string) => path.includes('/chart?') ? chart : {
    ...detail, research_source: 'local_bundle', availability: { forecasts: { status: 'available' } },
    forecasts: { '60': { unavailable_reason: 'insufficient_independent_windows', sample_count: 80 } },
  })
  const wrapper = await openDetail(false, '/etf/510300.SH?tab=forecast')
  expect(wrapper.findAll('.forecast-card')).toHaveLength(5)
  expect(wrapper.text()).toContain('独立区间不足')
})

it.each([
  ['available', { p_up: 0, expected_return: 0, sample_count: 80, effective_non_overlapping_neighbor_count: 12 }, '0%', '独立区间 12 个'],
  ['available', { p_up: 0.54, expected_return: 0.01, sample_count: 80, effective_non_overlapping_neighbor_count: 14 }, '54%', '独立区间 14 个'],
  ['unavailable', { p_up: null, unavailable_reason: 'insufficient_independent_windows', minimum_effective_windows: 10,
    effective_non_overlapping_neighbor_count: 7, sample_count: 80 }, '独立区间 7 个', '至少需要 10 个'],
] as const)('shows the captured 60-day evidence on entry, including gaps (%s)', async (status, value, result, why) => {
  vi.mocked(api).mockImplementation(async (path: string) => path.includes('/chart?') ? chart : {
    ...detail, forecasts: { '60': value, '20': {p_up: 0.99, expected_return: 0.1} },
    availability: { ...detail.availability, forecasts: { status: 'available', by_horizon: { '60': {status} } } },
  })
  const wrapper = await openDetail()
  const evidence = wrapper.get('[data-testid="quarter-evidence"]')
  expect(evidence.text()).toContain('60 个交易日')
  expect(evidence.text()).toContain(result)
  expect(evidence.text()).toContain(why)
  expect(evidence.text()).not.toContain('99%')
})

it('does not reuse a numeric estimate when availability prohibits the horizon', async () => {
  vi.mocked(api).mockImplementation(async (path: string) => path.includes('/chart?') ? chart : {
    ...detail, forecasts: { '60': { p_up: 0.93, expected_return: 0.4 } },
    availability: { ...detail.availability, forecasts: { status: 'available', by_horizon: { '60': {status: 'unavailable', reason_code: 'history_too_short'} } } },
  })
  const wrapper = await openDetail()
  const evidence = wrapper.get('[data-testid="quarter-evidence"]')
  expect(evidence.text()).not.toContain('93%')
  expect(evidence.text()).toContain('可用日线历史不足')
})

it.each([
  { generation: 8, instrument: detail.instrument },
  { generation: undefined, instrument: detail.instrument },
  { generation: 7, instrument: { ...detail.instrument, ts_code: 'other' } },
])('does not display prices or sample frequencies for an unrelated pinned response', async (identity) => {
  vi.mocked(api).mockImplementation(async (path: string) => path.includes('/chart?') ? chart : {
    ...detail, ...identity, forecasts: { '60': { p_up: 0.93, expected_return: 0.4 } },
  })
  const wrapper = await openDetail(false, '/etf/' + detail.instrument.ts_code + '?generation=7')
  expect(wrapper.find('[data-testid="detail-result-cards"]').exists()).toBe(false)
  expect(wrapper.find('[data-testid="quarter-evidence"]').exists()).toBe(false)
  expect(wrapper.get('[role="alert"]').text()).toContain('不匹配')
  expect(wrapper.find('[data-testid="read-latest-generation"]').exists()).toBe(true)
  expect(vi.mocked(api).mock.calls.some(([url]) => String(url).includes('/chart?'))).toBe(false)
})
