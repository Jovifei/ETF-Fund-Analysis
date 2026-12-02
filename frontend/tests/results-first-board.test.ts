import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'
import OriginalDecisionBoard from '../src/components/OriginalDecisionBoard.vue'

const navigate = vi.hoisted(() => vi.fn())
const fixture = vi.hoisted(() => ({ rows: [
  { ts_code: '510001.SH', name: '样本一', grade: '可加仓', history: [{ date: '2026-11-30', close: 1.234 }], entry_exit_ref: { support_zone: { low: 1.1, high: 1.2 }, resistance_zone: { low: 1.3, high: 1.4 } } },
  { ts_code: '510002.SH', name: '样本二', grade: '减仓', history: [] },
  { ts_code: '510003.SH', name: '样本三', grade: '观望' },
  { ts_code: '510004.SH', name: '样本四', grade: '可试探' },
  { ts_code: '510005.SH', name: '样本五', grade: '可入场' },
  { ts_code: '510006.SH', name: '样本六', grade: '数据异常' },
] as Array<Record<string, unknown>>, generation: 7, generated_at: '2026-11-30T07:00:00Z', decision_horizon: 1, is_stale: true }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: navigate }) }))
vi.mock('../src/stores/favorites', () => ({ useFavorites: () => ({ entries: {}, busy: {}, ensure: () => Promise.resolve(), toggle: () => Promise.resolve() }) }))
vi.mock('../src/lib/query', () => ({ useQuery: () => ({ data: ref(fixture), error: ref(''), loading: ref(false), reload: vi.fn(), refresh: vi.fn() }) }))

const wrappers: Array<ReturnType<typeof mount>> = []
afterEach(() => { wrappers.splice(0).forEach(wrapper => wrapper.unmount()); navigate.mockClear() })
function board() {
  const wrapper = mount(OriginalDecisionBoard, { props: { generation: 7, ready: true, eager: true }, global: { stubs: { DecisionSummary: true } } })
  wrappers.push(wrapper)
  return wrapper
}

describe('results-first presentation uses the existing captured board', () => {
  it('counts actual add and reduce grades and preserves missing values', () => {
    const wrapper = board()
    const summary = wrapper.get('[data-testid="result-counts"]')
    expect(summary.text()).toContain('可加仓 1')
    expect(summary.text()).toContain('减仓 1')
    expect(summary.text()).toContain('其余 4')
    expect(summary.text()).toContain('仅供回看')
    const cards = wrapper.findAll('[data-testid="result-focus-card"]')
    expect(cards).toHaveLength(2)
    expect(cards[0].text()).toContain('1.234')
    expect(cards[0].text()).toContain('1.100–1.200')
    expect(cards[1].text()).toContain('—')
    expect(cards[0].text()).toContain('1.300–1.400')
  })

  it('opens a focus card in the same generation and filters all observation grades', async () => {
    const wrapper = board()
    await wrapper.findAll('[data-testid="result-focus-link"]')[0].trigger('click')
    expect(navigate).toHaveBeenCalledWith('/etf/510001.SH?generation=7')
    await wrapper.findAll('[aria-label="分级筛选"] button')[2].trigger('click')
    expect(wrapper.findAll('.decision-row')).toHaveLength(2)
    expect(wrapper.text()).toContain('样本三')
    expect(wrapper.text()).toContain('样本四')
  })

  it('does not expose focus cards from a mismatched generation', async () => {
    const wrapper = board()
    await wrapper.setProps({ generation: 8 })
    expect(wrapper.find('[data-testid="result-counts"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="result-focus-card"]').exists()).toBe(false)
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
