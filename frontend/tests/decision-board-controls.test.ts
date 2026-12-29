import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'
import OriginalDecisionBoard from '../src/components/OriginalDecisionBoard.vue'
import DecisionSummary from '../src/components/DecisionSummary.vue'

const navigate = vi.hoisted(() => vi.fn())
const queries = vi.hoisted(() => [] as unknown[])
vi.mock('vue-router', () => ({ useRouter: () => ({ push: navigate }) }))
vi.mock('../src/stores/favorites', () => ({ useFavorites: () => ({
  entries: {}, busy: {}, ensure: () => Promise.resolve(), toggle: () => Promise.resolve(),
}) }))
vi.mock('../src/lib/query', () => ({ useQuery: (path: unknown) => { queries.push(path); return {
  data: ref(typeof path === 'string' ? { items: {} } : { rows: [
    { ts_code: '512480.SH', name: '关注样本', grade: '可加仓' },
    { ts_code: '510300.SH', name: '观察样本', grade: '中性观察' },
    { ts_code: '159915.SZ', name: '减仓样本', grade: '减仓' },
    { ts_code: '588000.SH', name: '异常样本', grade: '数据异常' },
  ] }), error: ref(''), loading: ref(false), reload: vi.fn(), refresh: vi.fn(),
} } }))

const cleanup: Array<() => void> = []
afterEach(() => { cleanup.splice(0).forEach(fn => fn()); navigate.mockClear(); queries.length = 0 })
function openBoard() {
  const wrapper = mount(OriginalDecisionBoard, { global: { stubs: { DecisionSummary: true } } })
  cleanup.push(() => wrapper.unmount())
  return wrapper
}

describe('decision board keyboard and grade controls', () => {
  it('passes eager to the mobile summary and the native table only when requested', async () => {
    vi.stubGlobal('IntersectionObserver', class { observe() {} disconnect() {} })
    try {
      const wrapper = openBoard()
      expect(wrapper.getComponent(DecisionSummary).props('eager')).toBe(false)
      expect(wrapper.get('.decision-table-wrap').attributes('aria-busy')).toBe('true')
      await wrapper.setProps({ eager: true })
      expect(wrapper.getComponent(DecisionSummary).props('eager')).toBe(true)
      expect(wrapper.get('.decision-table-wrap').attributes('aria-busy')).toBe('false')
      expect(wrapper.findAll('.decision-row')).toHaveLength(4)
    } finally { vi.unstubAllGlobals() }
  })
  it('keeps missing captured forecasts missing instead of requesting another latest outlook', () => {
    const wrapper = openBoard()
    expect(queries).toHaveLength(1)
    expect(queries.every(path => typeof path === 'function')).toBe(true)
    expect(wrapper.findAll('.decision-row').every(row => row.get('.study-return').text() === '—')).toBe(true)
  })
  it('exposes five native filter buttons with exactly one pressed state and preserves filtering', async () => {
    const wrapper = openBoard()
    await wrapper.get('[data-testid="indicator-mode"]').trigger('click')
    const group = wrapper.get('[role="group"][aria-label="分级筛选"]')
    const buttons = group.findAll('button')
    expect(buttons).toHaveLength(5)
    expect(buttons[0].attributes('aria-pressed')).toBe('true')
    for (let index = 1; index < buttons.length; index++) {
      await buttons[index].trigger('click')
      expect(buttons.map(button => button.attributes('aria-pressed')))
        .toEqual(buttons.map((_, current) => String(current === index)))
      expect(wrapper.findAll('.decision-row')).toHaveLength(1)
    }
    await buttons[0].trigger('click')
    expect(wrapper.findAll('.decision-row')).toHaveLength(4)
    expect(wrapper.findAll('th').map(th => th.text())).toEqual(expect.arrayContaining(['威科夫结构', '道氏趋势', 'ATR 波动']))
  })

  it('lets disclosure and favorite keyboard actions stay in the row without navigating', async () => {
    const wrapper = openBoard()
    await wrapper.get('.reason-detail summary').trigger('click')
    await wrapper.get('.star-btn').trigger('keydown.enter')
    expect(navigate).not.toHaveBeenCalled()
    await wrapper.get('.decision-row').trigger('keydown.enter')
    expect(navigate).toHaveBeenCalledWith('/etf/512480.SH')
  })
})
