import { expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { ref } from 'vue'
import DataHealth from '../src/components/DataHealth.vue'

vi.mock('../src/lib/query', () => ({ useQuery: () => ({
  data: ref({ panels: [], instrument_qualification: [{ ts_code: '512480.SH', name: '合成标的',
    sources: ['fixture'], reasons: ['缺失量额'], affected_calculations: ['研究资格'], qualified: false,
  }] }), loading: ref(false), error: ref(''), refresh: vi.fn(), reload: vi.fn(),
}) }))
it('defers a closed health table, exposes its real fields on open and retains state on close', async () => {
  const wrapper = mount(DataHealth, { global: { stubs: { RouterLink: true, TaskProgress: true } } })
  expect(wrapper.find('table').exists()).toBe(false)
  const details = wrapper.get('details')
  ;(details.element as HTMLDetailsElement).open = true
  await details.trigger('toggle')
  expect(wrapper.findAll('table')).toHaveLength(2)
  expect(wrapper.text()).toContain('合成标的')
  expect(wrapper.text()).toContain('缺失量额')
  ;(details.element as HTMLDetailsElement).open = false
  await details.trigger('toggle')
  expect(wrapper.findAll('table')).toHaveLength(2)
  wrapper.unmount()
})
