<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, watch, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { LayoutDashboard, ChartCandlestick, Star, BriefcaseBusiness, Sparkles, BookOpen, Newspaper, Sigma, Settings, LogOut, PanelLeft, Menu, X, ChevronRight, Layers, ChevronDown, CircleHelp, Clock3, Globe, ShieldCheck } from 'lucide-vue-next'
import GlobalSearch from './components/GlobalSearch.vue'
import Login from './components/Login.vue'
import WorkspaceBoot from './components/WorkspaceBoot.vue'
import { useSession } from './stores/session'
import { api, errorText } from './lib/api'
import type { Status } from './lib/types'
import { moveDrawerFocus } from './lib/navigationFocus'
const session = useSession(), route = useRoute(), router = useRouter(), sidebar = ref('expanded'), mobileOpen = ref(false), status = ref<Status | null>(null), notice = ref(''), reduced = ref(false)
const batch = ref<{ generation?: string | number | null; total?: number; is_stale?: boolean; contains_mock?: boolean } | null>(null)
const batchReadFailed = ref(false)
let statusSequence = 0
const batchStatus = computed(() => {
  if (status.value?.market_provider === 'mock' || batch.value?.contains_mock === true) return '演示数据'
  if (batchReadFailed.value) return '数据读取失败'
  if (batch.value?.total === 0) return '暂无数据'
  const current = batch.value
  if (!current) return '状态未知'
  const generation = current.generation
  const validGeneration = typeof generation === 'number' ? Number.isSafeInteger(generation) && generation > 0
    : typeof generation === 'string' && /^[1-9]\d*$/.test(generation)
  const total = current.total
  if (!validGeneration || typeof total !== 'number' || !Number.isSafeInteger(total) || total < 1) return '状态未知'
  if (current.is_stale === true) return '仅供回看'
  if (current.is_stale === false && current.contains_mock === false) return '展示包未过期'
  return '状态未知'
})
const groups = [
  { title: '日常研究', items: [{ path: '/', label: '市场总览', icon: LayoutDashboard }, { path: '/analysis', label: 'ETF 分析', icon: ChartCandlestick }, { path: '/watchlist', label: '我的自选', icon: Star }, { path: '/holdings', label: '我的持仓', icon: BriefcaseBusiness }] },
  { title: '证据与分析', items: [{ path: '/ai', label: 'AI 研究', icon: Sparkles }, { path: '/research/us-markets', label: '美股研究', icon: Globe }, { path: '/review', label: '每日复盘', icon: BookOpen }, { path: '/research/news', label: '新闻线索', icon: Newspaper }, { path: '/factors', label: '因子研究', icon: Sigma }, { path: '/history', label: '研究档案', icon: Clock3 }] },
]
function selected(path: string) { return path === '/' ? ['/', '/boards', '/decision/1430'].includes(route.path) : path === '/analysis' ? route.path === path || route.path.startsWith('/etf/') : route.path === path }
const toolsOpen = ref(false)
watch(() => route.path, () => {
  if (groups[1].items.some(item => selected(item.path))) toolsOpen.value = true
}, { immediate: true })
function toggleSidebar() { sidebar.value = sidebar.value === 'expanded' ? 'compact' : sidebar.value === 'compact' ? 'hidden' : 'expanded'; try { localStorage.setItem('etf-workspace-sidebar', sidebar.value) } catch {} }
let restoreFocus: HTMLElement | null = null
const narrow=ref(typeof window.matchMedia==='function' && window.matchMedia('(max-width:680px)').matches)
let narrowQuery: MediaQueryList | null = null
function breakpointChanged(event: MediaQueryListEvent | MediaQueryList) {
  narrow.value=event.matches
  if (!event.matches) mobileOpen.value=false
}
watch(mobileOpen, async value => {
  document.body.classList.toggle('mobile-navigation-open', value && narrow.value)
  if (value) { restoreFocus = document.querySelector<HTMLElement>('.mobile-menu') ?? document.activeElement as HTMLElement; await nextTick(); document.querySelector<HTMLElement>('.sidebar a')?.focus() }
  else { await nextTick(); if (restoreFocus?.isConnected) restoreFocus.focus(); restoreFocus = null }
})
async function loadPreferences() {
  try { const value = await api<{sidebar?: string; reduce_motion?: boolean}>('/api/workspace/preferences');
    if (value.sidebar && ['expanded','compact','hidden'].includes(value.sidebar)) sidebar.value = value.sidebar
    reduced.value = value.reduce_motion === true
  } catch { /* Preferences are optional; do not block market reading. */ }
}
async function readStatus() {
  if (!session.authenticated) return
  const sequence = ++statusSequence, generation = session.generation
  const [source, overview] = await Promise.allSettled([
    api<Status>('/api/workspace/status'),
    api<NonNullable<typeof batch.value>>('/api/workspace/overview?limit=1'),
  ])
  if (sequence !== statusSequence || !session.authenticated || generation !== session.generation) return
  status.value = source.status === 'fulfilled' ? source.value : null
  batch.value = overview.status === 'fulfilled' ? overview.value : null
  batchReadFailed.value = overview.status === 'rejected'
}
function clearStatus() { statusSequence++; status.value = null; batch.value = null; batchReadFailed.value = false }
async function logout() { try { await session.logout(); mobileOpen.value = false; clearStatus() } catch (e) { notice.value = errorText(e) } }
function applyPreferences(event: Event) {
  const value = (event as CustomEvent).detail as { sidebar?: string; reduce_motion?: boolean }
  if (value.sidebar && ['expanded', 'compact', 'hidden'].includes(value.sidebar)) sidebar.value = value.sidebar
  reduced.value = value.reduce_motion === true
}
function expire() { session.clear(); clearStatus(); mobileOpen.value = false }
function escape(event: KeyboardEvent) {
  if (event.key === 'Escape') mobileOpen.value = false
  if (event.key !== 'Tab' || !mobileOpen.value) return
  const aside = document.querySelector<HTMLElement>('.sidebar')
  if (aside && moveDrawerFocus(aside, event.shiftKey)) event.preventDefault()
}
watch(() => route.fullPath, () => { mobileOpen.value = false; notice.value = '' })
watch(() => session.authenticated, value => { if (value) { void readStatus(); void loadPreferences() } }, { immediate: true })
watch([() => session.ready, () => session.authenticated, () => route.path], () => {
  if (!session.ready) return
  const isAuth = ['/login','/register'].includes(route.path)
  if (!session.authenticated && !isAuth) void router.replace({path:'/login',query:{next:route.fullPath}})
  else if (session.authenticated && isAuth) {
    const next = String(route.query.next ?? '/')
    void router.replace(next.startsWith('/') && !next.startsWith('//') && !next.includes('\\') && !/^\/(login|register)([/?#]|$)/.test(next) ? next : '/')
  }
}, { immediate:true })
let timer: ReturnType<typeof setInterval> | undefined
onMounted(async () => { if (typeof window.matchMedia==='function') {
  narrowQuery=window.matchMedia('(max-width:680px)');breakpointChanged(narrowQuery)
  narrowQuery.addEventListener('change',breakpointChanged)
} try { const saved = localStorage.getItem('etf-workspace-sidebar'); if (saved && ['expanded', 'compact', 'hidden'].includes(saved)) sidebar.value = saved } catch {} window.addEventListener('workspace-preferences', applyPreferences); window.addEventListener('session-expired', expire); window.addEventListener('keydown', escape); await session.load(); timer = setInterval(() => { if (!document.hidden) void readStatus() }, 60000) })
onBeforeUnmount(() => { narrowQuery?.removeEventListener('change',breakpointChanged);document.body.classList.remove('mobile-navigation-open'); clearInterval(timer); window.removeEventListener('workspace-preferences', applyPreferences); window.removeEventListener('session-expired', expire); window.removeEventListener('keydown', escape) })
</script>
<template>
<WorkspaceBoot v-if="!session.ready"/>
<Login v-else-if="!session.authenticated"/>
<div v-else class="workspace" :class="[`sidebar-${sidebar}`, { 'mobile-open': mobileOpen, 'reduce-motion': reduced }]" :key="`session-${session.generation}`">
  <a class="skip-link" href="#main-content">跳到主要内容</a>
  <button v-if="mobileOpen" class="sidebar-backdrop" aria-label="关闭导航" @click="mobileOpen = false"/>
  <aside id="primary-navigation" class="sidebar" aria-label="主要导航" :inert="narrow ? !mobileOpen : sidebar==='hidden'" :role="narrow && mobileOpen ? 'dialog' : undefined" :aria-modal="narrow && mobileOpen ? true : undefined">
    <template v-if="!narrow || mobileOpen">
    <RouterLink to="/" class="brand"><span class="brand-mark">E</span><span class="brand-name">ETF<span>Research</span><small>基金研究工作台</small></span></RouterLink>
    <button class="icon-button mobile-close" aria-label="关闭导航" @click="mobileOpen = false"><X :size="20"/></button>
    <nav class="nav-scroll" aria-label="工作区">
      <div v-for="(group, index) in groups" :key="group.title" class="nav-group">
        <button v-if="index" type="button" class="tools-trigger" aria-label="研究工具"
          aria-controls="research-tools" :aria-expanded="toolsOpen" title="研究工具" @click="toolsOpen = !toolsOpen">
          <Layers :size="18"/><span>研究工具</span><ChevronDown class="nav-chevron" :size="15"/>
        </button>
        <p v-else class="nav-label">{{ group.title }}</p>
        <div :id="index ? 'research-tools' : undefined" :hidden="index === 1 && !toolsOpen">
          <RouterLink v-for="item in group.items" :key="item.path" :to="item.path"
            class="nav-item" :class="{ active: selected(item.path) }" :title="item.label"
            :aria-label="item.label" :aria-current="selected(item.path) ? 'page' : undefined">
            <component :is="item.icon" :size="19"/><span>{{ item.label }}</span>
            <ChevronRight v-if="selected(item.path)" class="nav-chevron" :size="13"/>
          </RouterLink>
        </div>
      </div>
    </nav>
    <div class="sidebar-bottom"><RouterLink to="/profile" class="account-card" title="个人中心"><div class="avatar">{{ (session.identifier ?? '本').slice(0, 1).toUpperCase() }}</div><div class="account-text"><strong>{{ session.identifier ?? '本地单用户' }}</strong><small>{{ session.role === 'admin' ? '管理员' : session.role ? '个人研究空间' : '无认证演示 / 请勿公网开放' }}</small></div></RouterLink><div class="account-actions"><RouterLink to="/settings" title="设置"><Settings :size="17"/><span>设置</span></RouterLink><button @click="logout" :disabled="!session.identifier" :title="session.identifier ? '退出登录' : '无认证演示模式：关闭页面退出'"><LogOut :size="16"/><span>{{session.identifier ? '退出' : '演示模式'}}</span></button></div></div>
    </template>
  </aside>
  <div class="main-shell" :inert="narrow && mobileOpen"><header class="topbar"><button class="icon-button desktop-menu" aria-label="切换侧栏形态" @click="toggleSidebar"><PanelLeft :size="20"/></button><button class="icon-button mobile-menu" aria-label="打开导航" aria-controls="primary-navigation" :aria-expanded="mobileOpen" @click="mobileOpen = true"><Menu :size="22"/></button><GlobalSearch/><div class="topbar-status"><RouterLink to="/settings#data" class="status-capsule" :class="batchStatus === '展示包未过期' ? 'ok' : 'warn'" title="数据源状态与任务"><span class="signal-dot"/>{{ batchStatus }}</RouterLink></div></header>
  <main id="main-content" class="main-content" tabindex="-1">
    <p class="scope-note">
      <ShieldCheck :size="14" aria-hidden="true"/>
      <span>仅供研究 · 预测未校准</span>
      <span>不连接券商 · 不自动下单</span>
    </p>
    <div v-if="status?.market_provider === 'mock'" class="notice warning-notice"><CircleHelp :size="16"/><span>当前为演示数据，所有页面仅用于功能验收，不可作为真实市场判断。</span></div><div v-if="notice" class="notice" role="alert">{{ notice }}</div><RouterView v-slot="{ Component }"><KeepAlive include="MarketOverview" :max="1"><component :is="Component" :key="route.path"/></KeepAlive></RouterView></main>
  <footer class="workspace-footer"><span>ETF Research · {{ status?.workspace_version ?? 'workspace' }} · not_calibrated · actionable=false</span><span>Asia/Shanghai · 研究非投资指令 · 历史 14:30 回测尚未取得资格</span></footer></div>
</div>
</template>

<style scoped>
.workspace{animation:workspace-reveal .22s ease-out}@keyframes workspace-reveal{from{opacity:.25;transform:translateY(3px)}to{opacity:1;transform:none}}.workspace.reduce-motion{animation:none}@media(prefers-reduced-motion:reduce){.workspace{animation:none}}

.scope-note { display:flex; flex-wrap:wrap; align-items:center; column-gap:10px; row-gap:3px; margin:0 0 15px; color:var(--muted); font-size:12px; line-height:1.5 }
.scope-note svg { color:var(--accent) }
.tools-trigger { width:100%; border:0; background:none; color:var(--muted); display:flex; align-items:center; gap:13px; min-height:44px; padding:0 13px; font-size:13px; border-radius:7px }
.tools-trigger:hover, .tools-trigger[aria-expanded="true"] { color:var(--text); background:var(--raised) }
.tools-trigger[aria-expanded="true"] .nav-chevron { transform:rotate(180deg) }
#research-tools { margin-top:5px }
.sidebar-compact .tools-trigger { justify-content:center; padding:0 }
.sidebar-compact .tools-trigger span { display:none }
@media(min-width:681px) and (max-width:1050px) {
  .tools-trigger { justify-content:center; padding:0 }
  .tools-trigger span { display:none }
}
@media(max-width:680px) {
  .scope-note { font-size:11px; column-gap:7px; margin-bottom:10px }
}
</style>
