import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import Overview from '../src/views/Overview.vue'
import DeferredContent from '../src/components/DeferredContent.vue'
import { api } from '../src/lib/api'
import { defineComponent, h, KeepAlive, ref } from 'vue'

vi.mock('../src/lib/api', () => ({ api: vi.fn(), errorText: (error: Error) => error.message }))
const cleanup: Array<() => void> = []
const item = { context_id: 'cn-csi300', context_kind: 'index', label: '沪深300', observed_value: 4000,
  source: 'fixture', source_timestamp: '2026-10-09T15:00:00+08:00', freshness: 'historical' }
const local = { read_contract: 'local-display-context-read-v1', research_source: 'local_bundle',
  generation: 7, generated_at: '2026-10-12T06:30:00Z', expires_at: '2026-10-12T08:30:00Z',
  read_at: '2026-10-12T09:00:00Z', source_as_of: '2026-10-09', is_stale: true, is_expired: true,
  index_history_available: false, provider_called: false, actionable: false }

async function openOverview(context: Record<string, unknown>, options: { local?: boolean; missingGeneration?: boolean; ratio?: Record<string, unknown>; keepAlive?: boolean; overview?: Record<string, unknown> } = { local: true }) {
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/', component: Overview }, { path: '/etf/:code', component: { template: '<div />' } },
    { path: '/analysis', component: { template: '<div />' } }, { path: '/settings', component: { template: '<div />' } },
  ] })
  vi.mocked(api).mockImplementation(async (path: string, init?: unknown) => {
    if (path.includes('/overview?')) return options.local ? { generation: options.missingGeneration ? undefined : 7, research_source: 'local_bundle', ...options.overview } : {}
    if (path.includes('/market-context')) return context
    if (path.includes('/hs300-ratio')) return options.ratio ?? (options.local ? { status: 'unavailable', reason: 'research_ratio_not_published', items: [] } : { status: 'available', items: [{ numerator_basis: 'market_value_at_close', ratio: 0.005, trade_date: '2026-10-29', lag_days: 0 }] })
    if (path.includes('/indexes/') && path.includes('/chart?')) return { available: true, bars: [], summary: { price: 4000 } }
    if (path.includes('/indexes?') || path.endsWith('/indexes')) return options.local ? { ...local, items: [] } : { items: [] }
    if (path.includes('/data-jobs') && init) return { job: { job_id: 'fixture-job' } }
    return {}
  })
  await router.push('/')
  await router.isReady()
  const alive = ref(true)
  const root = defineComponent({ setup: () => () => h(KeepAlive, null, { default: () => alive.value ? h(Overview) : null }) })
  const wrapper = mount(options.keepAlive ? root : Overview, { global: { plugins: [createPinia(), router], stubs: {
    OriginalDecisionBoard: { props: ['ready','eager'], template: '<div data-testid="decision-board-stub" :data-ready="ready" :data-eager="eager" />', methods: { reload() {}, refresh() {} } }, DataHealth: true, OutlookPanel: true, TaskProgress: true,
    EtfChart: { template: '<div data-testid="index-chart">fixture chart</div>' },
  } } })
  cleanup.push(() => wrapper.unmount())
  await flushPromises()
  return { wrapper, router, alive }
}

beforeEach(() => {
  vi.mocked(api).mockReset()
  vi.stubGlobal('scrollTo', vi.fn())
  Object.defineProperty(document, 'hidden', { configurable: true, value: false })
})
afterEach(() => { cleanup.splice(0).forEach(unmount => unmount()); vi.unstubAllGlobals() })

describe('published market context on the overview', () => {
  it('shows settled results up front and keeps stale market observations and batch diagnostics in their own section', async () => {
    const { wrapper } = await openOverview({ ...local, availability: 'available', source_as_of: null, refreshed_at: null,
      latest_view: [{ ...item, freshness: 'stale' }, { ...item, context_id: 'missing', label: '上证指数',
        observed_value: null, freshness: 'unavailable', display_time: { status: 'unavailable', note: '供应商暂无收盘数据' } }] }, {
      local: true, overview: { total: 34, is_stale: true,
        input_observation: { type: 'settled_daily_research', source_session: '2026-10-12', is_realtime: false } },
    })
    const summary = wrapper.get('[data-testid="local-bundle-generation"]')
    expect(summary.text()).toBe('2026-10-12 收盘结果 · 34 只标的 · 非实时 · 仅供回看')
    expect(summary.text()).not.toContain('批次 7')
    expect(wrapper.text()).not.toContain('网站只读展示')
    expect(wrapper.text()).not.toContain('采集和计算在本机完成')
    expect(wrapper.text()).not.toContain('所有分析都在同一工作站')
    const context = wrapper.get('#market-pulse [data-testid="market-context-status"]')
    expect(context.text()).toContain('最近可用观察')
    expect(context.text()).not.toContain('已有观察')
    expect(context.get('details').attributes('open')).toBeUndefined()
    expect(context.text()).toContain('来源日期 未知')
    expect(context.text()).toContain('展示包已过期')
    expect(wrapper.get('[data-testid="local-bundle-diagnostics"]').text()).toContain('批次 7')
  })


  it('keeps the last result and folds technical details when the update fails', async () => {
    const { wrapper } = await openOverview({ ...local }, {
      local: true,
      overview: { total: 34, input_observation: { type: 'settled_daily_research', source_session: '2026-10-12', is_realtime: false } },
    })
    const mock = vi.mocked(api)
    const previous = mock.getMockImplementation()!
    mock.mockImplementation((path, init) => path === '/api/workspace/overview?limit=1'
      ? Promise.reject(new Error('fixture technical failure'))
      : previous(path, init))
    await wrapper.findAll('button').find(button => button.text() === '重新读取')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('暂时无法更新，仍显示上一次结果。')
    expect(wrapper.get('[data-testid="local-bundle-generation"]').text()).toContain('2026-10-12 收盘结果 · 34 只标的')
    const diagnostics = wrapper.get('[data-testid="local-bundle-diagnostics"]')
    expect(diagnostics.attributes('open')).toBeUndefined()
    expect(diagnostics.text()).toContain('fixture technical failure')
  })

  it('shows latest usable values and missing coverage together when only historical observations remain', async () => {
    const { wrapper } = await openOverview({ ...local, availability: 'available', latest_view: [
      item, { context_id: 'missing', context_kind: 'index', label: '上证指数', observed_value: null,
        freshness: 'unavailable', display_time: { status: 'unavailable', note: '供应商暂无收盘数据' } },
      { context_id: 'unknown', context_kind: 'index', label: '深证成指', observed_value: null, freshness: 'unavailable' },
    ] })
    const panel = wrapper.get('#market-pulse [data-testid="market-context-status"]')
    expect(panel.get('[role="status"]').text()).toBe('最近可用观察 · 1/3 项可用')
    expect(panel.get('details').attributes('open')).toBeUndefined()
    expect(panel.get('details').text()).toContain('上证指数 · 供应商暂无收盘数据')
    expect(panel.get('details').text()).toContain('深证成指 · 原因未提供')
    expect(wrapper.findAll('.market-context-card')).toHaveLength(1)
  })


  it('shows the generation time as a separate date when the historical batch has no source session', async () => {
    const { wrapper } = await openOverview({}, { local: true, overview: {
      total: 34, is_stale: true, generated_at: '2026-10-12T06:30:00Z',
    } })
    expect(wrapper.get('[data-testid="local-bundle-generation"]').text())
      .toBe('ETF 研究快照 · 34 只标的 · 结果生成 10/12 14:30 · 仅供回看')
  })

  it('shows a settled result inside its display window without the readback label', async () => {
    const { wrapper } = await openOverview({}, { local: true, overview: { total: 34, is_stale: false,
      input_observation: { type: 'settled_daily_research', source_session: '2026-10-12', is_realtime: false } } })
    expect(wrapper.get('[data-testid="local-bundle-generation"]').text()).toBe('2026-10-12 收盘结果 · 34 只标的 · 非实时')
  })

  it('shows no usable context when the bundle only has missing observations', async () => {
    const { wrapper } = await openOverview({ ...local, availability: 'available',
      latest_view: [{ ...item, observed_value: null, freshness: 'unavailable' }] })
    expect(wrapper.get('#market-pulse [data-testid="market-context-status"] [role="status"]').text()).toBe('暂无可用市场数据 · 0/1 项可用')
    expect(wrapper.find('.market-context-card').exists()).toBe(false)
  })

  it('eagerly prepares only content preceding a deep anchor', async () => {
    const { wrapper, router } = await openOverview({ latest_view: [] }, { local: false })
    const board = wrapper.get('[data-testid="decision-board-stub"]')
    const macro = wrapper.getComponent(DeferredContent)
    expect(board.attributes('data-eager')).toBe('false')
    expect(macro.props('eager')).toBe(false)
    await router.push('/#market-pulse'); await flushPromises()
    expect(board.attributes('data-eager')).toBe('true')
    expect(macro.props('eager')).toBe(false)
    await router.push('/#market-boards'); await flushPromises()
    expect(board.attributes('data-eager')).toBe('true')
    expect(macro.props('eager')).toBe(true)
  })
  it('skips redundant first activation scroll but restores a deactivated overview', async () => {
    const scroll = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    const previous = Object.getOwnPropertyDescriptor(window, 'scrollY')!
    Object.defineProperty(window, 'scrollY', { configurable: true, value: 350 })
    cleanup.push(() => { scroll.mockRestore(); Object.defineProperty(window, 'scrollY', previous) })
    const { alive, router } = await openOverview({ latest_view: [] }, { keepAlive: true })
    expect(scroll).not.toHaveBeenCalled()
    alive.value = false; await flushPromises()
    alive.value = true; await flushPromises()
    expect(scroll).toHaveBeenCalledExactlyOnceWith(0, 350)
    scroll.mockClear()
    await router.push('/#market-boards')
    alive.value = false; await flushPromises()
    alive.value = true; await flushPromises()
    expect(scroll).not.toHaveBeenCalled()
  })
  it('distinguishes a historical identity from an expired bundle', async () => {
    const { wrapper } = await openOverview({ ...local, availability: 'available', latest_view: [item],
      historical_identity: true, is_expired: false })
    const status = wrapper.get('[data-testid="market-context-status"]')
    expect(status.text()).toContain('历史版本')
    expect(status.text()).not.toContain('已过期')
  })

  it('does not issue unpinned context reads when a local overview has no generation', async () => {
    const { wrapper } = await openOverview({ ...local, latest_view: [item] }, { local: true, missingGeneration: true })
    expect(wrapper.text()).toContain('暂无 ETF 结果')
    expect(wrapper.get('[data-testid="decision-board-stub"]').attributes('data-ready')).toBe('false')
    expect(vi.mocked(api).mock.calls.some(([path]) => /\/workspace\/(market-context|indexes|sectors)/.test(path))).toBe(false)
  })

  it('shows read failures beside retained context values', async () => {
    const { wrapper } = await openOverview({ ...local, availability: 'carried_forward', latest_view: [item] })
    const implementation = vi.mocked(api).getMockImplementation()!
    vi.mocked(api).mockImplementation(async (path, init) => {
      if (path.includes('/market-context')) throw new Error('fixture read failed')
      return implementation(path, init)
    })
    await wrapper.get('.page-heading button').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="market-context-read-error"]').text()).toContain('fixture read failed')
    expect(wrapper.get('.market-context-card').text()).toContain('4,000.00')
  })

  it.each([
    ['unavailable', 'optional_refresh_failed', '本次更新失败'],
    ['unpublished', 'market_context_not_published', '本批次未发布'],
    ['partial', 'coverage_incomplete', '部分数据'],
    ['carried_forward', 'fast_slot_reuses_same_day_refresh', '沿用既有数据'],
  ])('shows %s separately from bundle expiry and all timestamps', async (availability, reason, label) => {
    const { wrapper } = await openOverview({ ...local, availability, reason, latest_view: [],
      refreshed_at: '2026-10-12T01:30:00Z', refreshed_in_slot: false })
    const status = wrapper.get('[data-testid="market-context-status"]')
    expect(status.text()).toContain(label)
    expect(status.text()).toContain('已过期')
    expect(status.text()).toContain('批次 7')
    expect(status.text()).toContain('来源日期 2026-10-09')
    expect(status.text()).toContain('生成 10/12 14:30')
    expect(status.text()).toContain('上下文更新 10/12 09:30')
    expect(status.text()).toContain('读取 10/12 17:00')
    expect(wrapper.text()).not.toContain('待同步')
  })

  it('keeps source dates and suppresses unsupported history and writer actions in local mode', async () => {
    const { wrapper } = await openOverview({ ...local, availability: 'carried_forward', latest_view: [item] })
    const card = wrapper.get('.market-context-card')
    expect(card.text()).toContain('2026-10-09')
    expect(card.text()).toContain('本地展示包未发布指数历史')
    expect(card.attributes('role')).not.toBe('button')
    await card.trigger('click')
    await card.trigger('keydown.enter')
    const space = new KeyboardEvent('keydown', { key: ' ', bubbles: true, cancelable: true })
    card.element.dispatchEvent(space)
    expect(space.defaultPrevented).toBe(false)
    await flushPromises()
    expect(wrapper.find('.market-context-detail').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('下载指数历史')
    expect(wrapper.text()).not.toContain('同步市场目录与板块')
    expect(wrapper.text()).not.toContain('重算已存历史指标')
    expect(wrapper.text()).not.toContain('预览历史准备清单')
    expect(vi.mocked(api).mock.calls.some(([path]) => path.includes('/indexes/') && path.includes('/chart'))).toBe(false)
    expect(vi.mocked(api).mock.calls.some(([, init]) => (init as { method?: string })?.method === 'POST')).toBe(false)
    const contextRead = vi.mocked(api).mock.calls.find(([path]) => path.includes('/market-context'))![0]
    expect(new URL(contextRead, 'http://localhost').searchParams.get('generation')).toBe('7')
  })

  it.each(['click', 'Enter', ' '])('activates an index card with %s and keeps visible content as its name', async key => {
    const { wrapper } = await openOverview({ latest_view: [item] }, { local: false })
    const card = wrapper.get('.market-context-card')
    expect(card.attributes('aria-label')).toBeUndefined()
    expect(card.text()).toContain('沪深300')
    expect(card.text()).toContain('4,000.00')
    expect(card.text()).toContain('2026-10-09')
    if (key === 'click') await card.trigger('click')
    else {
      const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true })
      card.element.dispatchEvent(event)
      if (key === ' ') expect(event.defaultPrevented).toBe(true)
    }
    await flushPromises()
    expect(wrapper.get('[data-testid="index-chart"]').text()).toContain('fixture chart')
  })

  it('activates a local proxy card with Space', async () => {
    const { wrapper, router } = await openOverview({ ...local, latest_view: [
      { ...item, context_kind: 'tradable_proxy', is_tradable_proxy: true, display_code: '510300.SH' },
    ] })
    const event = new KeyboardEvent('keydown', { key: ' ', bubbles: true, cancelable: true })
    wrapper.get('.market-context-card').element.dispatchEvent(event)
    await flushPromises()
    expect(event.defaultPrevented).toBe(true)
    expect(router.currentRoute.value.fullPath).toBe('/etf/510300.SH?generation=7')
  })

  it('retains proxy ETF navigation with its generation in local mode', async () => {
    const { wrapper, router } = await openOverview({ ...local, latest_view: [
      { ...item, context_kind: 'tradable_proxy', is_tradable_proxy: true, display_code: '510300.SH' },
    ] })
    await wrapper.get('.market-context-card').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/etf/510300.SH?generation=7')
  })

  it('keeps database/mockdemo index history and its download action', async () => {
    const { wrapper } = await openOverview({ latest_view: [item] }, { local: false })
    expect(wrapper.get('.market-context-card').attributes('role')).toBe('button')
    await wrapper.get('.market-context-card').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="index-chart"]').text()).toContain('fixture chart')
    const download = wrapper.findAll('button').find(button => button.text() === '下载指数历史')!
    expect(download.exists()).toBe(true)
    await download.trigger('click')
    await flushPromises()
    expect(vi.mocked(api).mock.calls.some(([path, init]) => path.includes('/data-jobs') &&
      (init as { body?: { task?: string } })?.body?.task === 'index_history')).toBe(true)
  })

  it('renders the research-only HS300 ratio card without affecting decisions', async () => {
    const { wrapper } = await openOverview({ latest_view: [item] }, { local: false })
    const card = wrapper.get('[data-testid="hs300-ratio-card"]')
    expect(card.text()).toContain('沪深300 被动配置比例')
    expect(card.text()).toContain('0.500%')
    expect(card.text()).toContain('收盘口径')
    expect(card.text()).toContain('不进入评分或仓位')
  })

  it('renders unavailable notice when no snapshot is available', async () => {
    const { wrapper } = await openOverview({ latest_view: [item] }, { local: false, ratio: { status: 'unavailable', reason: 'no_snapshot', items: [] } })
    const card = wrapper.get('[data-testid="hs300-ratio-card"]')
    expect(card.text()).toContain('暂无可用比例数据。')
    expect(card.text()).not.toContain('research_only=true')
    expect(card.text()).not.toContain('actionable=false')
  })

  it('renders unavailable notice when local bundle has not published the ratio snapshot', async () => {
    const { wrapper } = await openOverview({ ...local, latest_view: [item] }, { local: true })
    const card = wrapper.get('[data-testid="hs300-ratio-card"]')
    expect(card.text()).toContain('暂无可用比例数据。')
    expect(card.text()).not.toContain('research_only=true')
    expect(card.text()).not.toContain('actionable=false')
  })
})


it('does not offer server computation or an empty server outlook in local display mode', async () => {
  const { wrapper } = await openOverview(local)
  const section = wrapper.findAll('details').find(x => x.text().includes('预测的计算与边界'))
  expect(section).toBeDefined()
  section!.element.open = true
  await section!.trigger('toggle')
  await flushPromises()
  expect(section!.find('outlook-panel-stub').exists()).toBe(false)
  expect(section!.text()).toContain('本地计算')
  expect(section!.text()).toContain('60 个交易日')
})
