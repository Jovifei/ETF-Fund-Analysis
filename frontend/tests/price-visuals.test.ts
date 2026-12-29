import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import CloseHistory from '../src/components/CloseHistory.vue'
import FundMoves from '../src/components/FundMoves.vue'
import type { ChartData } from '../src/lib/types'

const point = (date: string, close: number) => ({ date, close })
function history(changes: Record<string, unknown> = {}) {
  const chart = {
    interval: '1d', available: true, display_price_basis: 'source_adjustment:none', adjust: 'none',
    bars: [point('2026-12-24', 1.12), point('2026-12-25', 1.1), point('2026-12-28', 1.15)],
    source_as_of: '2026-12-28', as_of: '2026-12-28T15:15:00+08:00', ...changes,
  } as ChartData
  return mount(CloseHistory, { props: { chart } })
}

describe('closing prices stay on their original daily scale', () => {
  it('supports keyboard and pointer selection without using projected prices', async () => {
    const view = history({ research_bars: [point('2026-12-28', 999)] })
    expect(view.find('svg').exists()).toBe(true)
    const control = view.get('input[type="range"]')
    expect(control.attributes('max')).toBe('2')
    expect(control.attributes('aria-valuetext')).toBe('2026-12-28 收盘 1.150')
    await control.setValue('0')
    expect(control.attributes('aria-valuetext')).toBe('2026-12-24 收盘 1.120')
    expect(view.text()).not.toContain('999')
    expect(view.text()).toContain('未复权')
  })

  it('shows only the selected closing series, including split-adjusted observations', async () => {
    const view = history({
      basis_transition: true, research_price_basis: 'official_split_adjusted_price_research_not_total_return',
      research_price_basis_id: 'research', research_bars: [point('2026-12-24', 1.01), point('2026-12-28', 1.09)],
    })
    await view.setProps({ research: true })
    expect(view.text()).toContain('拆分调整')
    expect(view.get('input').attributes('aria-valuetext')).toContain('1.090')
    await view.setProps({ research: false })
    expect(view.get('input').attributes('aria-valuetext')).toContain('1.150')
    const missing = history({ basis_transition: true, research_bars: [] })
    await missing.setProps({ research: true })
    expect(missing.find('svg').exists()).toBe(false)
  })

  it.each([
    { qualification: 'mock' }, { as_of: '2026-12-27T15:59:59Z' }, { as_of: 'not a time' },
    { bars: [{ ...point('2026-12-25', 1.2), high: 1.1, low: 1 }, point('2026-12-28', 1.1)] },
    { interval: '1w' }, { available: false }, { history_issue: 'units' },
    { display_price_basis: 'unknown' }, { adjust: 'qfq' }, { source_as_of: '2026-12-27' },
    { bars: [] }, { bars: [point('2026-12-28', 1)] },
    ...[point('2026-12-28', 1), point('2026-12-29', 1), point('2026-02-30', 1),
      point('2026-12-24', NaN), point('2026-12-24', 0), { ...point('2026-12-24', 1), is_partial: true },
      { ...point('2026-12-24', 1), is_forecast: true },
    ].map(first => ({ bars: [first, point('2026-12-28', 1.1)] })),
  ])('withholds an unsound series %#', override => {
    expect(history(override).find('svg').exists()).toBe(false)
  })

  it('accepts a read time after Shanghai midnight even if UTC is the previous day', () => {
    expect(history({ as_of: '2026-12-27T16:01:00Z' }).find('svg').exists()).toBe(true)
  })

  it('keeps a flat series level and limits the plot to sixty observations', () => {
    const bars = Array.from({ length: 72 }, (_, i) =>
      point(new Date(Date.UTC(2026, 4, i + 1)).toISOString().slice(0, 10), 1.25))
    const view = history({ bars, source_as_of: bars[71].date })
    const line = (view.get('polyline').attributes('points') ?? '').trim().split(' ')
    expect(line).toHaveLength(60)
    expect(new Set(line.map(item => item.split(',')[1])).size).toBe(1)
    expect(view.text()).not.toMatch(/NaN|Infinity/)
  })
})

describe('one observation per ETF, with an explicit date and unit', () => {
  const move = (code: string, change: unknown, extra = {}) => ({
    ts_code: code, returns: {
      today: change, unit: 'decimal_ratio', as_of_date: '2026-12-29',
      target_trade_date: '2026-12-29', basis: 'confirmed_daily_close', ...extra,
    },
  })
  const draw = (rows: Record<string, unknown>[]) => mount(FundMoves, { props: { rows, generatedAt: '2026-12-29T13:01:00+08:00' } })
  it('omits duplicate instruments, ambiguous scales and mixed observations', () => {
    const valid = move('A', 0.02)
    for (const items of [[valid, valid], [move('', 0.01)], [move('  ', 0.01)],
      [move('A', 0.02, { as_of_date: '2026-12-30', target_trade_date: '2026-12-30' })], [move('B', 2, { unit: 'percent' })],
      [valid, move('B', -0.02, { basis: 'dated_quote_observation' })],
      [move('A', 0.02, { as_of_date: '2026-02-30', target_trade_date: '2026-02-30' })],
      [move('A', NaN), move('B', null), move('C', '0.1')]]) {
      expect(draw(items).find('svg').exists()).toBe(false)
    }
  })
  it('names the observation basis and lets keyboards inspect the sorted figures', async () => {
    const view = draw([move('A', -0.02), move('B', 0.01)])
    expect(view.text()).toContain('收盘')
    const control = view.get('input[type="range"]')
    expect(control.attributes('aria-valuetext')).toBe('B +1.00%')
    await control.setValue('1')
    expect(control.attributes('aria-valuetext')).toBe('A -2.00%')
    const observed = { basis: 'dated_quote_observation' }
    await view.setProps({ rows: [move('C', 0.01, observed)] })
    expect(view.text()).toContain('报价')
    expect(view.get('[role=img]').attributes('aria-label')).toContain('C +1.00%')
    expect(view.find('input').exists()).toBe(false)
  })

  it('draws flat observations separately from missing data', () => {
    const view = draw([move('A', 0), move('B', null)])
    expect(view.get('[role=img]').attributes('aria-label')).toContain('上涨 0，平盘 1，下跌 0，缺 1')
    expect(view.findAll('[data-move]')).toHaveLength(1)
    expect(view.html()).not.toMatch(/NaN|Infinity/)
  })
})
