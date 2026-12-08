import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import Factors from '../src/views/Factors.vue'

vi.mock('../src/lib/api', () => ({
  api: vi.fn(async (path: string) => {
    if (path === '/api/workspace/factors') return { registry: [], name_count: 0, note: '', report: null }
    if (path === '/api/workspace/factor-diagnostics') return { report: { metrics: [
      { factor: 'first', horizon: 1 }, { factor: 'third', horizon: 3 },
    ] } }
    return { templates: [] }
  }),
  errorText: (error: Error) => error.message,
}))

describe('factor diagnostic horizon', () => {
  it('defaults to a supported horizon and shows a missing selected period honestly', async () => {
    const wrapper = mount(Factors, { global: { plugins: [createPinia()] } })
    try {
      await flushPromises()
      const select = wrapper.get<HTMLSelectElement>('select[aria-label="因子诊断期限"]')
      expect(select.element.value).toBe('1')
      expect(wrapper.text()).toContain('first')
      await select.setValue('3')
      expect(wrapper.text()).toContain('third')
      await select.setValue('7')
      expect(wrapper.text()).toContain('尚无该期限的诊断结果')
    } finally {
      wrapper.unmount()
    }
  })
})
