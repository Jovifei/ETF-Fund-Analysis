import { describe, it, expect, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import App from '../src/App.vue'
import { api } from '../src/lib/api'
vi.mock('../src/lib/api', () => ({ api: vi.fn(async (path: string) => path === '/api/auth/me' ? {authenticated:true,identifier:null,role:null} : {market_provider:'mock'}), abortAllRequests: vi.fn(), errorText: () => 'error' }))
describe('bootstrap branch transition', () => {
  it.each([
    ['unknown', {}, '状态未知'],
    ['missing', { research_source:'local_bundle', total:0, is_stale:true }, '暂无数据'],
    ['stale', { research_source:'local_bundle', generation:12, total:34, is_stale:true }, '仅供回看'],
    ['fresh', { research_source:'local_bundle', generation:12, total:34, is_stale:false, contains_mock:false }, '展示包未过期'],
    ['unknown source', { research_source:'local_bundle', generation:12, total:34, is_stale:false }, '状态未知'],
    ['empty generation', { generation:'', total:34, is_stale:false, contains_mock:false }, '状态未知'],
    ['nonfinite generation', { generation:NaN, total:34, is_stale:false, contains_mock:false }, '状态未知'],
    ['nonfinite total', { generation:12, total:Infinity, is_stale:false, contains_mock:false }, '状态未知'],
    ['mock', { research_source:'local_bundle', generation:12, total:34, contains_mock:true, is_stale:false }, '演示数据'],
    ['error', null, '数据读取失败'],
  ])('shows %s batch status using its own evidence', async (_case, overview, expected) => {
    vi.mocked(api).mockImplementation(async (path: string) => {
      if (path === '/api/auth/me') return { authenticated:true, identifier:null, role:null }
      if (path === '/api/workspace/status') return { market_provider:'composite' }
      if (path === '/api/workspace/overview?limit=1') {
        if (overview === null) throw new Error('fixture failure')
        return overview
      }
      return {}
    })
    const router=createRouter({history:createMemoryHistory(),routes:[{path:'/',component:{template:'<h1>Ready</h1>'}}]})
    await router.push('/'); await router.isReady()
    const wrapper=mount(App,{global:{plugins:[createPinia(),router]}})
    try {
      await flushPromises()
      expect(wrapper.get('.topbar-status .status-capsule').text()).toBe(expected)
    } finally {
      wrapper.unmount()
      vi.mocked(api).mockImplementation(async (path: string) => path === '/api/auth/me' ? {authenticated:true,identifier:null,role:null} : {market_provider:'mock'})
    }
  })
  it('prepares a closed mobile drawer on demand and retains focus and desktop navigation', async () => {
    let resized: ((event:{matches:boolean})=>void) | undefined
    vi.stubGlobal('matchMedia', (query:string)=>({matches:query.includes('max-width'),media:query,
      addEventListener:(_event:string,callback:(event:{matches:boolean})=>void)=>{if(query.includes('max-width'))resized=callback},removeEventListener:vi.fn()}))
    let wrapper: ReturnType<typeof mount> | undefined
    try {
      const router=createRouter({history:createMemoryHistory(),routes:[{path:'/',component:{template:'<h1>Ready</h1>'}}]})
      await router.push('/');await router.isReady()
      wrapper=mount(App,{attachTo:document.body,global:{plugins:[createPinia(),router]}})
      await flushPromises()
      expect(wrapper.find('#primary-navigation').exists()).toBe(true)
      expect(wrapper.find('.sidebar .nav-scroll').exists()).toBe(false)
      const menu=wrapper.get<HTMLButtonElement>('.mobile-menu')
      menu.element.focus();await menu.trigger('click');await flushPromises()
      expect(wrapper.findAll('.sidebar .nav-item')).toHaveLength(10)
      expect(document.activeElement).toBe(wrapper.get('.sidebar a').element)
      await wrapper.get('.mobile-close').trigger('click');await flushPromises()
      expect(wrapper.find('.sidebar .nav-scroll').exists()).toBe(false)
      expect(document.activeElement).toBe(menu.element)
      resized?.({matches:false});await flushPromises()
      expect(wrapper.findAll('.sidebar .nav-item')).toHaveLength(10)
    } finally {wrapper?.unmount();vi.unstubAllGlobals()}
  })
  it('replaces the loading branch without duplicate keyed block identity', async () => {
    const router = createRouter({history:createMemoryHistory(),routes:[{path:'/',component:{template:'<h1>Ready</h1>'}}]})
    await router.push('/'); await router.isReady()
    const wrapper=mount(App,{global:{plugins:[createPinia(),router]}})
    await flushPromises()
    expect(wrapper.find('.workspace').exists()).toBe(true)
    expect(wrapper.find('.boot-state').exists()).toBe(false)
    expect(wrapper.text()).toContain('Ready')
    wrapper.unmount()
  })
})

it('has four primary destinations, one settings link, and a discoverable tools group on deep links', async () => {
  const router = createRouter({ history: createMemoryHistory(), routes: ['/', '/factors'].map(path => ({ path, component: { template: '<div />' } })) })
  await router.push('/')
  await router.isReady()
  const wrapper = mount(App, {attachTo:document.body, global:{plugins:[createPinia(), router]}})
  try {
    await flushPromises()
    const navigation = wrapper.get('.nav-scroll')
    const toggle = navigation.get('button[aria-controls="research-tools"]')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(navigation.findAll('a').filter(a => a.isVisible()).map(a => a.attributes('href')))
      .toEqual(['/', '/analysis', '/watchlist', '/holdings'])
    expect(wrapper.findAll('a[href="/settings"]')).toHaveLength(1)
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(navigation.findAll('#research-tools a').filter(a => a.isVisible())).toHaveLength(6)
    await toggle.trigger('click')
    await router.push('/factors')
    await flushPromises()
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(navigation.get('#research-tools a[aria-current="page"]').attributes('href')).toBe('/factors')
  } finally { wrapper.unmount() }
})
