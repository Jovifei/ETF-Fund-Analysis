import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'
import DecisionSummary from '../src/components/DecisionSummary.vue'
import OriginalDecisionBoard from '../src/components/OriginalDecisionBoard.vue'

const navigate = vi.hoisted(() => vi.fn())
const fixture = vi.hoisted(() => ({ rows: [
  { ts_code: '510001.SH', name: '样本一', grade: '可加仓', history: [{ date: '2026-11-30', close: 1.234 }], entry_exit_ref: { support_zone: { low: 1.1, high: 1.2 }, resistance_zone: { low: 1.3, high: 1.4 } } },
  { ts_code: '510002.SH', name: '样本二', grade: '减仓', history: [] },
  { ts_code: '510003.SH', name: '样本三', grade: '观望' },
  { ts_code: '510004.SH', name: '样本四', grade: '可试探' },
  { ts_code: '510005.SH', name: '样本五', grade: '可入场' },
  { ts_code: '510006.SH', name: '样本六', grade: '数据异常' },
] as Array<Record<string, unknown>>, generation: 7, generated_at: '2026-11-29T07:00:00Z', target_trade_date: '2026-11-30', decision_horizon: 1, is_stale: true }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: navigate }) }))
vi.mock('../src/stores/favorites', () => ({ useFavorites: () => ({ entries: {}, busy: {}, ensure: () => Promise.resolve(), toggle: () => Promise.resolve() }) }))
vi.mock('../src/lib/query', () => ({ useQuery: () => ({ data: ref(fixture), error: ref(''), loading: ref(false), reload: vi.fn(), refresh: vi.fn() }) }))

const wrappers: Array<ReturnType<typeof mount>> = []
afterEach(() => { wrappers.splice(0).forEach(wrapper => wrapper.unmount()); navigate.mockClear() })
function board(attachTo?: HTMLElement) {
  const wrapper = mount(OriginalDecisionBoard, { attachTo, props: { generation: 7, ready: true, eager: true }, global: { stubs: { DecisionSummary: true } } })
  wrappers.push(wrapper)
  return wrapper
}

describe('results-first presentation uses the existing captured board', () => {
  it.each([
    ['confirmed_daily_close', '收盘涨跌'],
    ['dated_quote_observation', '报价涨跌'],
    ['provisional_research_observation', '暂算涨跌'],
    ['unexpected', '口径待核'],
  ])('labels the displayed %s return without changing its sign', (basis, label) => {
    const original = fixture.rows
    try {
      fixture.rows = original.map(row => ({ ...row, returns: { basis, today: -0.011, unit: 'decimal_ratio' } }))
      const table = board().get('table')
      expect(table.get('thead').text()).toContain(label)
      expect(table.get('caption').text()).not.toContain('涨跌幅按已确认的日线')
      expect(table.get('tbody').text()).toContain('-1.10%')
    } finally {
      fixture.rows = original
    }
  })

  it('keeps different return bases attached to individual rows', () => {
    const original = fixture.rows
    try {
      const bases = ['confirmed_daily_close', 'dated_quote_observation', 'provisional_research_observation', null]
      fixture.rows = original.slice(0, 4).map((row, i) => ({
        ...row, returns: { basis: bases[i], today: i ? 0.01 : -0.01, unit: 'decimal_ratio' },
      }))
      const table = board().get('table')
      expect(table.get('thead').text()).toContain('涨跌幅')
      const labels = ['收盘涨跌', '报价涨跌', '暂算涨跌', '口径待核']
      const lines = table.findAll('tbody tr')
      expect(lines).toHaveLength(4)
      labels.forEach((label, i) => {
        const line = lines.find(x => x.text().includes(String(original[i].name)))!
        expect(line.text()).toContain(label)
        expect(line.text()).toContain(i ? '+1.00%' : '-1.00%')
      })
    } finally {
      fixture.rows = original
    }
  })

  it('shows a single dated cross-section, not a synthetic price history', async () => {
    const original = fixture.rows
    const generated = fixture.generated_at
    const change = (today: number | null) => ({
      today, unit: 'decimal_ratio', basis: 'dated_quote_observation',
      as_of_date: '2026-11-30', target_trade_date: '2026-11-30',
    })
    try {
      fixture.generated_at = '2026-11-30T07:00:00Z'
      const changes = [-0.025, 0, 0.01, 0.035, null, null]
      fixture.rows = original.map((row, i) => ({ ...row, returns: change(changes[i]) }))
      const wrapper = board()
      const plot = wrapper.get('[data-testid="fund-moves"]')
      expect(plot.get('[role="img"]').attributes('aria-label')).toContain('上涨 2，平盘 1，下跌 1')
      expect(plot.text()).toContain('缺 2')
      expect(plot.findAll('[data-move]')).toHaveLength(4)
      expect(plot.find('path').exists()).toBe(false)
      await wrapper.setProps({ generation: 8 })
      expect(wrapper.find('[data-testid="fund-moves"]').exists()).toBe(false)
      fixture.rows[0].returns = { ...change(0.1), as_of_date: '2026-11-29', target_trade_date: '2026-11-29' }
      expect(board().find('[data-testid="fund-moves"]').exists()).toBe(false)
    } finally {
      fixture.rows = original
      fixture.generated_at = generated
    }
  })

  it('identifies funds sharing a display name without duplicating the warning', () => {
    const original = fixture.rows
    try {
      const pair = original.slice(0, 2).map((row, i) => ({
        ...row, name: '同名基金', grade: '减仓',
        returns: { today: i ? -0.02 : 0.03, unit: 'decimal_ratio', basis: 'confirmed_daily_close',
          as_of_date: '2026-11-27', target_trade_date: '2026-11-27' },
      }))
      fixture.rows = pair
      const item = board()
      const preview = item.get('.focus-preview').text()
      expect(preview.match(/同名基金/g)).toHaveLength(1)
      expect(preview.match(/减仓/g)).toHaveLength(1)
      const bars = item.findAll('[data-move] title')
      expect(bars).toHaveLength(2)
      for (const [i, bar] of bars.entries()) {
        const code = String(original[i].ts_code)
        expect(preview).toContain(code.split('.')[0])
        expect(bar.text()).toContain(code)
      }
      const stem = String(original[0].ts_code).split('.')[0]
      fixture.rows = pair.map((row, i) => ({ ...row, ts_code: stem + (i ? '.SZ' : '.SH') }))
      const sameDigits = board().get('.focus-preview').text()
      expect(sameDigits).toContain(stem + '.SH / ' + stem + '.SZ')
    } finally {
      fixture.rows = original
    }
  })

  it('prints the common close date and unavailable sector once and restores per-row dates on change', () => {
    const before = fixture.rows
    try {
      fixture.rows = before.slice(0, 2).map(row => ({
        ...row, history: [{ date: '2026-11-30', close: 1.234 }],
        sector: { available: false, reason_code: 'optional_not_refreshed' },
      }))
      const table = board().get('table')
      expect(table.get('thead').text()).toContain('板块未更新')
      expect(table.get('thead').text()).toContain('2026-11-30')
      expect(table.get('tbody').text()).not.toContain('板块未更新')
      expect(table.findAll('td .close-date')).toHaveLength(0)
      fixture.rows = [before[0], before[1]]
      const mixed = board().get('table')
      expect(mixed.get('thead').text()).not.toContain('2026-11-30')
      expect(mixed.get('tbody').text()).toContain('无日期')
    } finally {
      fixture.rows = before
    }
  })

  it('names the unavailable sector without implying the fund itself is unverified', () => {
    const before = fixture.rows
    fixture.rows = [
      { ...before[0], sector: { available: false, label: '未验证 / 不可用', reason_code: 'optional_not_refreshed' } },
      { ...before[1], sector: { available: true, label: '宽基' } },
      { ...before[2], sector: undefined, theme_l1: '主题示例' },
    ]
    try {
      const cells = board().findAll('td.name-cell small')
      expect(cells[0].text()).toBe(before[0].ts_code + ' · 板块未更新')
      expect(cells[1].text()).toBe(before[1].ts_code + ' · 宽基')
      expect(cells[2].text()).toBe(before[2].ts_code + ' · 主题示例')
    } finally {
      fixture.rows = before
    }
  })

  it('counts actual add and reduce grades and preserves missing values', () => {
    const wrapper = board()
    const summary = wrapper.get('[data-testid="result-counts"]')
    expect(summary.text()).toContain('可加仓 1')
    expect(summary.text()).toContain('减仓 1')
    for (const grade of ['可入场', '可试探', '观望', '数据异常']) {
      expect(summary.text()).toContain(grade + ' 1')
    }
    expect(summary.text()).toContain('交易日 2026-11-30')
    expect(summary.text()).not.toContain('2026-11-29')
    expect(summary.text()).toContain('仅供回看')
    const cards = wrapper.findAll('[data-testid="result-focus-card"]')
    expect(cards).toHaveLength(2)
    expect(cards[0].text()).toContain('1.234')
    expect(cards[0].text()).toContain('1.100–1.200')
    expect(cards[1].text()).toContain('—')
    expect(cards[0].text()).toContain('1.300–1.400')
  })

  it('keeps a late stale flag visible until the overview itself warns about that batch', async () => {
    const wrapper = board()
    const counts = wrapper.get('[data-testid="result-counts"]')
    await wrapper.setProps({ batchInHeading: 'shown' })
    expect(counts.get('[role="status"]').text()).toContain('仅供回看')
    expect(counts.text()).not.toContain('交易日')
    await wrapper.setProps({ batchInHeading: 'historical' })
    expect(counts.find('[role="status"]').exists()).toBe(false)
    expect(counts.text()).not.toContain('仅供回看')
    expect(counts.get('[role="group"]').attributes('aria-describedby')).toBe('overview-batch-summary')
  })

  it('opens a focus card in the same generation and filters all observation grades', async () => {
    const wrapper = board()
    await wrapper.findAll('[data-testid="result-focus-link"]')[0].trigger('click')
    expect(navigate).toHaveBeenCalledWith('/etf/510001.SH?generation=7')
    await wrapper.get('[data-testid="indicator-mode"]').trigger('click')
  await wrapper.findAll('[aria-label="分级筛选"] button')[2].trigger('click')
    expect(wrapper.findAll('.decision-row')).toHaveLength(2)
    expect(wrapper.text()).toContain('样本三')
    expect(wrapper.text()).toContain('样本四')
    const trial = wrapper.get('[data-testid="result-counts"]').findAll('button').find(button => button.text() === '可试探 1')!
    await trial.trigger('click')
    expect(trial.attributes('aria-pressed')).toBe('true')
    expect(wrapper.findAll('.decision-row')).toHaveLength(1)
    expect(wrapper.get('.decision-row').text()).toContain('样本四')
    await trial.trigger('click')
    expect(wrapper.findAll('.decision-row')).toHaveLength(6)
    await trial.trigger('click')
    await wrapper.get('select[aria-label="研究期限"]').setValue(3)
    expect(wrapper.find('[data-testid="result-counts"]').exists()).toBe(false)
    expect(wrapper.findAll('.decision-row')).toHaveLength(6)
  })

  it('withholds a mismatched generation from the focus, desktop and mobile views', async () => {
    const wrapper = board()
    expect(wrapper.getComponent(DecisionSummary).props('board')).toMatchObject({ generation: 7 })
    await wrapper.setProps({ generation: 8 })
    expect(wrapper.find('[data-testid="result-counts"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="result-focus-card"]').exists()).toBe(false)
    expect(wrapper.find('.decision-row').exists()).toBe(false)
    expect(wrapper.getComponent(DecisionSummary).props('board')).toBeNull()

    await wrapper.setProps({ generation: '7' })
    expect(wrapper.findAll('.decision-row')).toHaveLength(6)
    expect(wrapper.getComponent(DecisionSummary).props('board')).toMatchObject({ generation: 7 })
  })

  it('removes the embedded board and withholds its navigation on batch changes', async () => {
    const wrapper = board(document.body)
    await wrapper.get('.card-header .text-button').trigger('click')
    const iframe = wrapper.get('iframe')
    const source = (iframe.element as HTMLIFrameElement).contentWindow!
    const postMessage = vi.spyOn(source, 'postMessage')
    await iframe.trigger('load')
    expect(postMessage).toHaveBeenLastCalledWith(expect.objectContaining({ board: expect.objectContaining({ generation: 7 }) }), window.location.origin)

    await wrapper.setProps({ generation: 8 })
    expect(wrapper.find('iframe').exists()).toBe(false)
    window.dispatchEvent(new MessageEvent('message', {
      origin: window.location.origin,
      source,
      data: { type: 'etf-board:navigate', code: '510001.SH' },
    }))
    expect(navigate).not.toHaveBeenCalled()

    await wrapper.setProps({ generation: 7 })
    expect(wrapper.get('iframe').element).not.toBe(iframe.element)
  })

  it('does not count a horizon whose grades are not published in this batch', () => {
    fixture.decision_horizon = 3
    try {
      const wrapper = board()
      expect(wrapper.get('[data-testid="horizon-mismatch-notice"]').text()).toContain('所选期限')
      expect(wrapper.find('[data-testid="result-counts"]').exists()).toBe(false)
      expect(wrapper.find('[data-testid="result-focus-card"]').exists()).toBe(false)
    } finally {
      fixture.decision_horizon = 1
    }
  })
})

it('keeps the focus strip consistent with text, precise grade and aggregate filters', async () => {
  const wrapper = board()
  const filter = wrapper.get('input[aria-label="搜索决策标的"]')
  await filter.setValue('样本二')
  expect(wrapper.findAll('[data-testid="result-focus-card"]')).toHaveLength(1)
  expect(wrapper.get('[data-testid="result-focus-card"]').text()).toContain('样本二')
  await filter.setValue('')
  await wrapper.get('[aria-label="按研究结论筛选"]').findAll('button').find(b => b.text().startsWith('观望'))!.trigger('click')
  expect(wrapper.find('[data-testid="result-focus-card"]').exists()).toBe(false)
  await wrapper.get('[data-testid="indicator-mode"]').trigger('click')
  await wrapper.get('[aria-label="分级筛选"]').findAll('button')[1].trigger('click')
  expect(wrapper.findAll('[data-testid="result-focus-card"]')).toHaveLength(1)
  expect(wrapper.get('[data-testid="result-focus-card"]').text()).toContain('样本一')
})

it('keeps the default list compact and exposes all technical columns on demand', async () => {
  const wrapper = board()
  const toggle = wrapper.get('button[data-testid="indicator-mode"]')
  expect(toggle.attributes('aria-pressed')).toBe('false')
  expect(wrapper.find('th.technical').exists()).toBe(false)
  expect(wrapper.get('.decision-table').text()).toContain('历史上涨频率')
  await toggle.trigger('click')
  expect(toggle.attributes('aria-pressed')).toBe('true')
  expect(wrapper.findAll('th.technical').map(t => t.text())).toEqual([
    'MACD (DIF/DEA)', 'KDJ-J', 'RSI', '威科夫结构', '道氏趋势', 'ATR 波动',
  ])
  expect(wrapper.findAll('tr.decision-row')).toHaveLength(fixture.rows.length)
  await toggle.trigger('click')
  expect(wrapper.find('th.technical').exists()).toBe(false)
})

it('does not borrow a frequency from another horizon or display a rejected estimate', async () => {
  const value = { sample_count: 80, effective_non_overlapping_neighbor_count: 7,
    minimum_effective_windows: 10, unavailable_reason: 'insufficient_independent_windows', p_up: 0.9, expected_return: 0.05 }
  fixture.rows[0].forecasts = { '1': {p_up: 0.6, expected_return: 0.01}, '60': value }
  try {
    const wrapper = board()
    const cell = () => wrapper.get('.decision-row .study-frequency').text()
    expect(cell()).toContain('60%')
    await wrapper.get('select[aria-label="研究期限"]').setValue(60)
    expect(cell()).not.toMatch(/60%|90%/)
    expect(cell()).toContain('独立区间 7 个')
    expect(cell()).toContain('至少需要 10 个')
    expect(wrapper.get('.decision-row .study-return').text()).toBe('—')
    expect(wrapper.find('[data-testid="result-counts"]').exists()).toBe(false)
  } finally { delete fixture.rows[0].forecasts }
})
