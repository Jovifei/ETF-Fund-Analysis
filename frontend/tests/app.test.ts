import { describe, it, expect, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import App from '../src/App.vue'
vi.mock('../src/lib/api', () => ({ api: vi.fn(async (path: string) => path === '/api/auth/me' ? {authenticated:true,identifier:null,role:null} : {market_provider:'mock'}), abortAllRequests: vi.fn(), errorText: () => 'error' }))
describe('bootstrap branch transition', () => {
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
