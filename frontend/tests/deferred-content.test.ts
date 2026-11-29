import { afterEach, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import DeferredContent from '../src/components/DeferredContent.vue'

afterEach(() => vi.unstubAllGlobals())
it('keeps offscreen content deferred, then renders current content once and disconnects', async () => {
  let notify: IntersectionObserverCallback
  const disconnect = vi.fn(), observe = vi.fn()
  vi.stubGlobal('IntersectionObserver', class {
    constructor(callback: IntersectionObserverCallback) { notify = callback }
    observe = observe; disconnect = disconnect
  })
  const wrapper = mount(DeferredContent, { props: { as: 'article' }, slots: { default: '<strong>完整字段</strong>' } })
  expect(wrapper.element.tagName).toBe('ARTICLE')
  expect(wrapper.attributes('aria-busy')).toBe('true')
  expect(wrapper.find('strong').exists()).toBe(false)
  expect(observe).toHaveBeenCalledWith(wrapper.element)
  notify!([{ isIntersecting: false }] as IntersectionObserverEntry[], {} as IntersectionObserver)
  await nextTick(); expect(wrapper.find('strong').exists()).toBe(false)
  notify!([{ isIntersecting: true }] as IntersectionObserverEntry[], {} as IntersectionObserver)
  await nextTick()
  expect(wrapper.get('strong').text()).toBe('完整字段')
  expect(wrapper.attributes('aria-busy')).toBe('false')
  expect(wrapper.attributes('style') ?? '').not.toContain('min-block-size')
  expect(disconnect).toHaveBeenCalledOnce()
  wrapper.unmount(); expect(disconnect).toHaveBeenCalledTimes(2)
})

it('renders eager and unsupported-browser content without an observer', () => {
  vi.stubGlobal('IntersectionObserver', undefined)
  const wrapper = mount(DeferredContent, { slots: { default: '完整字段' } })
  expect(wrapper.text()).toBe('完整字段')
  expect(wrapper.attributes('aria-busy')).toBe('false')
  wrapper.unmount()
})

it('keeps keyboard preview reachable and reveals content on focus before intersection', async () => {
  const disconnect = vi.fn()
  vi.stubGlobal('IntersectionObserver', class { observe() {} disconnect = disconnect })
  const wrapper = mount(DeferredContent, { attachTo: document.body,
    slots: { preview: '<a href="#detail">标的入口</a>', default: '<button>完整指标操作</button>' },
  })
  expect(wrapper.get('a').text()).toBe('标的入口')
  expect(wrapper.find('button').exists()).toBe(false)
  await wrapper.get('a').trigger('focusin')
  expect(wrapper.get('button').text()).toBe('完整指标操作')
  expect(wrapper.attributes('aria-busy')).toBe('false')
  expect(disconnect).toHaveBeenCalledOnce()
  wrapper.unmount()
})

it('observes only after the published content is ready, instead of revealing an empty future container', async () => {
  const observe = vi.fn()
  vi.stubGlobal('IntersectionObserver', class { observe = observe; disconnect() {} })
  const wrapper = mount(DeferredContent, { props: { ready: false }, slots: { default: '同批完整内容' } })
  expect(observe).not.toHaveBeenCalled()
  await wrapper.setProps({ ready: true })
  expect(observe).toHaveBeenCalledOnce()
  await wrapper.setProps({ ready: false })
  await wrapper.setProps({ ready: true })
  expect(observe).toHaveBeenCalledTimes(2)
  wrapper.unmount()
})
