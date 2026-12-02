import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import ContextReadStatus from '../src/components/ContextReadStatus.vue'

describe('market context historical status', () => {
  it('shows the historical batch warning outside the closed details', () => {
    const wrapper = mount(ContextReadStatus, { props: {
      view: { historical_identity: true, is_expired: false },
      summary: '市场观察', missing: [],
    } })
    expect(wrapper.get('[role="status"]').text()).toBe('市场观察 · 仅供回看')
    expect(wrapper.get('details').attributes('open')).toBeUndefined()
    expect(wrapper.get('details').text()).toContain('历史版本')
    expect(wrapper.get('details').text()).not.toContain('已过期')
  })

  it('leaves current observations unchanged', () => {
    const wrapper = mount(ContextReadStatus, { props: {
      view: { historical_identity: false, is_expired: false },
      summary: '市场观察', missing: [],
    } })
    expect(wrapper.get('[role="status"]').text()).toBe('市场观察')
  })
})