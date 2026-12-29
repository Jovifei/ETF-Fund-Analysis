<script setup lang="ts">
import { computed, defineAsyncComponent, onActivated, onDeactivated, ref, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { RefreshCw } from 'lucide-vue-next'
import { useQuery } from '../lib/query'
import {withGeneration} from '../lib/generation'
import { useVisibleRefresh } from '../lib/useVisibleRefresh'
import { api, errorText } from '../lib/api'
import { num, pct, direction, stamp, record, numeric } from '../lib/format'
import { useSession } from '../stores/session'
import OriginalDecisionBoard from '../components/OriginalDecisionBoard.vue'
import DeferredContent from '../components/DeferredContent.vue'
import Badge from '../components/Badge.vue'
import TaskProgress from '../components/TaskProgress.vue'
import PageState from '../components/PageState.vue'
import DataHealth from '../components/DataHealth.vue'
import ContextReadStatus from '../components/ContextReadStatus.vue'
import type { SectorItem } from '../components/SectorDrawer.vue'
import UsMarketsResearchCard, { type UsMarketsReadView } from '../components/UsMarketsResearchCard.vue'
import type { ChartData, ContextReadView, DataJob } from '../lib/types'
defineOptions({ name: 'MarketOverview' })
const EtfChart = defineAsyncComponent(() => import('../components/EtfChart.vue'))
const OutlookPanel = defineAsyncComponent(() => import('../components/OutlookPanel.vue'))
const SectorDrawer = defineAsyncComponent(() => import('../components/SectorDrawer.vue'))
const outlookOpened = ref(false)
function openOutlook(event: Event) {
  if ((event.currentTarget as HTMLDetailsElement).open) outlookOpened.value = true
}
type IndexChart = ChartData & {summary?:{price:number|null;change_ratio:number|null;source_time:string|null}}
// Keep this list aligned with the bounded index-history provider contract.
const INDEX_HISTORY_CONTEXTS = new Set(['cn-shanghai-composite', 'cn-csi300', 'cn-csi-all'])
const route = useRoute(), router = useRouter(), session = useSession(), board = ref<InstanceType<typeof OriginalDecisionBoard> | null>(null)
const snapshot=useQuery<{generation?:string|number;research_source?:string;read_model_version?:string;is_stale?:boolean;total?:number;generated_at?:string;contains_mock?:boolean;input_observation?:{type?:string;source_session?:string;is_realtime?:boolean}}>('/api/workspace/overview?limit=1')
const generation=computed(()=>snapshot.data.value?.generation)
const localMode = computed(() => snapshot.data.value?.research_source === 'local_bundle' ||
  snapshot.data.value?.read_model_version === 'local-display-v2')
const resultSummary = computed(() => {
  const data = snapshot.data.value
  if (!data || data.total === 0) return '暂无 ETF 结果'
  const input = data.input_observation
  const session = input?.source_session
  const date = session && /^\d{4}-\d{2}-\d{2}$/.test(session) ? session : undefined
  const settled = input?.type === 'settled_daily_research' && input.is_realtime === false && !data.contains_mock
  return [date, settled ? '收盘结果' : '研究快照'].filter(Boolean).join(' ') +
    (typeof data.total === 'number' && data.total > 0 ? ' · ' + data.total + ' 只' : '') +
    (data.contains_mock ? ' · 演示数据' : input?.is_realtime === false ? ' · 非实时' : '') +
    (!date && data.is_stale && data.generated_at ? ' · 生成 ' + stamp(data.generated_at) : '') +
    (data.is_stale ? ' · 仅供回看' : '')
})
const snapshotReady = computed(() => snapshot.data.value != null && (!localMode.value || generation.value != null))
const captured=(path:string)=>snapshotReady.value?withGeneration(path,generation.value):null
const market = useQuery<ContextReadView>(()=>captured('/api/workspace/market-context'))
const usMarkets = useQuery<UsMarketsReadView>(()=>captured('/api/workspace/us-markets-research'))
const hs300Ratio = useQuery<{status:string;reason?:string;items?:Record<string,unknown>[];research_only?:boolean;actionable?:boolean;changes_grade?:boolean;qualification?:string;calibration_status?:string}>(()=>snapshotReady.value ? '/api/workspace/hs300-ratio' : null)
const sectors = useQuery<Record<string, unknown>>(()=>captured('/api/workspace/sectors'))
const discovery = useQuery<Record<string, unknown>>(()=>snapshot.data.value&&!localMode.value?'/api/workspace/discovery':null)
const indexCache=useQuery<ContextReadView>(()=>captured('/api/workspace/indexes'))
const layoutReady=computed(()=>!!board.value?.layoutReady && !snapshot.loading.value && !market.loading.value && !usMarkets.loading.value && !sectors.loading.value && !indexCache.loading.value && !hs300Ratio.loading.value)
const indexHistoryAvailable = computed(() => !localMode.value && market.data.value?.index_history_available !== false)
const contextCards = computed(() => {
  const items=(Array.isArray(market.data.value?.latest_view)?market.data.value!.latest_view:[]).map(record).filter(x=>['index','tradable_proxy'].includes(String(x.context_kind)))
  for(const cached of indexCache.data.value?.items??[]){
    const at=items.findIndex(x=>x.context_id===cached.context_id)
    if(at<0) items.push(cached)
    else if(items[at].observed_value==null||String(cached.source_timestamp).slice(0,10)>String(items[at].source_timestamp??'').slice(0,10))items[at]=cached
  }
  return items
})
function hasContextValue(item: Record<string, unknown>) {
  return numeric(item.observed_value) != null && contextStatus(item) !== 'unavailable'
}
const visibleContextCards = computed(() => localMode.value
  ? contextCards.value.filter(hasContextValue)
  : contextCards.value)
const missingContext = computed(() => localMode.value
  ? contextCards.value.filter(item => !hasContextValue(item)).map(item => {
      const note = record(item.display_time).note
      return {
        label: String(item.label ?? item.context_id ?? '未命名观察'),
        reason: typeof note === 'string' && note.trim() ? note : '原因未提供',
      }
    })
  : [])
const contextSummary = computed(() => {
  const cards = visibleContextCards.value
  const missing = missingContext.value.length
  const coverage = missing ? ' · ' + cards.length + '/' + contextCards.value.length + ' 项可用' : ''
  if (!cards.length) return '暂无可用市场数据' + coverage
  if (cards.every(item => ['historical', 'stale'].includes(contextStatus(item)))) return '最近可用观察' + coverage
  if (missing || market.data.value?.availability === 'partial') return '部分市场数据可用' + coverage
  return '市场观察'
})
const selectedContextId = ref(''), indexPeriod=ref('1d')
const selectedContext = computed(() => contextCards.value.find(x => String(x.context_id) === selectedContextId.value))
const selectedIndexSupported = computed(() => INDEX_HISTORY_CONTEXTS.has(selectedContextId.value))
const contextHistory = useQuery<IndexChart>(() => indexHistoryAvailable.value && selectedContextId.value ? `/api/workspace/indexes/${encodeURIComponent(selectedContextId.value)}/chart?limit=500&interval=${indexPeriod.value}` : null)
function contextStatus(item: Record<string, unknown>) {
  return String(record(item.display_time).status ?? item.freshness ?? 'unavailable')
}
function displayStatus(item:Record<string,unknown>){
  const key=contextStatus(item)
  const names:Record<string,string>={historical:'历史日线观察',stale:'已过展示窗口',recent_observation:'近期观察（非实时资格）',unverified:'源时间待核验',unavailable:'尚无数据',mock:'演示',degraded:'已降级',unknown:'未知'}
  return names[key]??key
}
function openContext(item: Record<string, unknown>) {
  const code = String(item.display_code ?? '').trim()
  if (item.is_tradable_proxy && code) { void router.push(withGeneration(`/etf/${encodeURIComponent(code)}`,generation.value)); return }
  if (!indexHistoryAvailable.value) return
  selectedContextId.value = String(item.context_id ?? '')
}
function openContextWithSpace(event: KeyboardEvent, item: Record<string, unknown>) {
  if (!indexHistoryAvailable.value && !(item.is_tradable_proxy && item.display_code)) return
  event.preventDefault()
  openContext(item)
}
async function syncIndex() {
  if (!canSync.value || !indexHistoryAvailable.value || !selectedIndexSupported.value) return
  busy.value=true; error.value=''; notice.value=''
  try { const r=await api<{job:DataJob}>('/api/workspace/data-jobs',{method:'POST',body:{task:'index_history',codes:[],lookback_days:1800,request_key:crypto.randomUUID()}});activeTasks.value=[r.job.job_id]; notice.value='三只 A 股指数历史已排队；完成后点重新读取。历史缓存跨重启保留。' }
  catch(e){error.value=errorText(e)}finally{busy.value=false}
}
const allBoards = computed(() => (Array.isArray(sectors.data.value?.boards) ? sectors.data.value!.boards : []).map(record))
const breadth = computed(() => allBoards.value.filter(x => x.board_type === 'market'))
const sectorKind = ref('industry'), sectorFilter = ref(''), showAll = ref(false)
const filtered = computed(() => allBoards.value.filter(x => x.board_type === sectorKind.value && (!sectorFilter.value || String(x.sector_name).includes(sectorFilter.value))).sort((a,b) => (numeric(b.sector_pct_change) ?? -Infinity) - (numeric(a.sector_pct_change) ?? -Infinity)))
const sectorItems = computed(() => filtered.value.slice(0, showAll.value ? 2000 : 12))
const drawerOpen = ref(false)
const selectedSector = ref<SectorItem | null>(null)
function openSectorDrawer(s: unknown) {
  selectedSector.value = (s as SectorItem) ?? null
  drawerOpen.value = true
}
const dataHealth=ref<InstanceType<typeof DataHealth>|null>(null)
const activeTasks=ref<string[]>([]),prepareLimit=ref(10),prepareScale=ref(0),plan=ref<{codes:string[];items:{ts_code:string;name:string;bars:number;market_cap_cny:number|null}[];note:string}|null>(null)
const busy = ref(false), notice = ref(''), error = ref('')
const canSync = computed(() => snapshotReady.value && !localMode.value && (session.role === 'admin' || !session.identifier))
const storage=useQuery<Record<string,unknown>>(()=>canSync.value?'/api/workspace/storage':null)
async function previewHistory(){error.value='';try{plan.value=await api('/api/workspace/catalog-preparation?limit='+prepareLimit.value+'&minimum_scale='+prepareScale.value*1e8)}catch(e){error.value=errorText(e)}}
async function prepareHistory(){if(!plan.value?.codes.length)return;error.value='';try{const r=await api<{job:DataJob}>('/api/workspace/data-jobs',{method:'POST',body:{task:'prepare_history',codes:plan.value.codes,lookback_days:1500,request_key:crypto.randomUUID()}});activeTasks.value=[r.job.job_id];notice.value='已确认加入研究池并排队下载 '+plan.value.codes.length+' 只历史；收藏与持仓不变。';plan.value=null}catch(e){error.value=errorText(e)}}
async function jobFinished(){await reload();await storage.reload()}
function panelStatus(value:Record<string,unknown>|null) {
  if(!value)return ''
  const labels:Record<string,string>={optional_refresh_failed:'本批次可选采集失败，未伪造数据。',not_refreshed_today:'本日尚无可复用的刷新结果。',fast_slot_reuses_same_day_refresh:'沿用同日先前刷新；不是本时段新采集。',local_display_generation_unavailable:'指定批次不可用；未自动切换批次。',market_context_not_published:'该批次未发布市场上下文。'}
  return labels[String(value.reason)]??(value.availability==='unavailable'?'该批次暂无可用数据。':'')
}
function bytes(value:unknown){return typeof value==='number'?num(value/1024/1024)+' MiB':'未测得'}
async function syncDiscovery() {
  busy.value = true; error.value = ''; notice.value = ''
  try { const result=await api<{jobs:{job_id:string;created:boolean}[]}>('/api/workspace/discovery/refresh', { method: 'POST' });activeTasks.value=result.jobs.map(j=>j.job_id); notice.value = result.jobs.some(j=>j.created)?'目录与板块已受理，下面显示进度；完成后自动重新读取。':'已找到现有任务（运行中或5分钟防重复窗口）；显示其实际状态，未重复发起采集。'; await discovery.reload() }
  catch (e) { error.value = errorText(e) } finally { busy.value = false }
}
async function reload() { await snapshot.reload(); await Promise.all([market.reload(), usMarkets.reload(), hs300Ratio.reload(), sectors.reload(), discovery.reload(), board.value?.reload(), contextHistory.reload(), indexCache.reload(), dataHealth.value?.reload()]) }
async function refreshVisible() { await snapshot.refresh(); return Promise.all([market.refresh(), usMarkets.refresh(), hs300Ratio.refresh(), sectors.refresh(), discovery.refresh(), board.value?.refresh(), contextHistory.refresh(), indexCache.refresh(), dataHealth.value?.reload()]) }
useVisibleRefresh(refreshVisible)
let savedScroll: number | null = null
onActivated(async () => {
  await nextTick()
  if (!route.hash && savedScroll !== null) window.scrollTo(0, savedScroll)
})
onDeactivated(() => { savedScroll = window.scrollY })
async function recompute(){if(busy.value)return;busy.value=true;error.value='';try{const r=await api<{job:DataJob}>('/api/workspace/data-jobs',{method:'POST',body:{task:'recompute',request_key:crypto.randomUUID()}});activeTasks.value=[r.job.job_id];notice.value='已排队重算已存历史：不重新取行情，不调用模型。完成后点击重新读取；可在设置查看任务。'}catch(e){error.value=errorText(e)}finally{busy.value=false}}
</script>
<template><section :data-overview-layout="layoutReady ? 'ready' : 'pending'">
  <header class="page-heading overview-heading">
  <h1>市场总览</h1>
  <button type="button" class="button" @click="reload" :disabled="snapshot.loading.value" title="重新读取">
    <RefreshCw :size="17" aria-hidden="true"/><span>重新读取</span>
  </button>
  <div class="overview-batch">
    <p v-if="localMode && snapshotReady" class="small-note batch-summary" :class="{ historical: snapshot.data.value?.is_stale }" id="overview-batch-summary" data-testid="local-bundle-generation" role="status">{{ resultSummary }}</p>
  <p v-else-if="localMode && !snapshot.error.value" class="notice" role="status">暂无 ETF 结果，请稍后重新读取。</p>
  </div>
</header>
<p v-if="snapshot.error.value" class="notice" role="status">{{ snapshotReady ? '暂时无法更新，仍显示上一次结果。' : '暂时无法读取 ETF 结果，请稍后重试。' }}</p>
<div v-if="route.query.mode === '1430'" class="notice warning-notice">14:30 研究观察 · 尚未完成验证。</div>
<nav class="section-tabs overview-tabs" aria-label="总览内容">
  <a href="#etf-decisions" :class="{ active: !['#market-pulse', '#market-boards'].includes(route.hash) }">基金列表</a>
  <a href="#market-pulse" :class="{ active: route.hash === '#market-pulse' }">宏观与美股</a>
  <a href="#market-boards" :class="{ active: route.hash === '#market-boards' }">行业与概念</a>
</nav>

  <!-- 1. PRIMARY HERO: ETF 决策快照矩阵 (Top Fold) -->
  <section class="etf-decisions-section">
    <OriginalDecisionBoard ref="board" :batch-in-heading="localMode && snapshotReady
      ? (snapshot.data.value?.is_stale ? 'historical' : 'shown') : undefined" :generation="generation" :ready="snapshotReady" :eager="route.hash === '#market-pulse' || route.hash === '#market-boards'"/>
    <details v-if="localMode && snapshotReady" class="small-note" data-testid="local-bundle-diagnostics">
      <summary>查看批次信息</summary>
      <p>批次 {{ generation }} · 生成 {{ stamp(snapshot.data.value?.generated_at) }}</p><p v-if="snapshot.error.value">{{ snapshot.error.value }}</p>
    </details>
  </section>
  <DataHealth v-if="canSync" ref="dataHealth"/>

  <!-- 2. 大盘与美股研究联动 -->
  <DeferredContent as="section" id="market-pulse" class="market-pulse-section" role="region" aria-label="宏观与美股" tabindex="0" :ready="layoutReady" :eager="route.hash === '#market-boards'" :estimated-height="2000">
    <UsMarketsResearchCard :view="usMarkets.data.value" :error="usMarkets.error.value"/>
    <p v-if="market.error.value" data-testid="market-context-read-error" class="notice warning-notice" role="alert">市场数据读取失败，保留同批次上次结果：{{market.error.value}}</p>
    <ContextReadStatus v-if="market.data.value?.read_contract" data-testid="market-context-status" :view="market.data.value" :summary="contextSummary" :missing="missingContext"/>
    <div class="cards market-context-cards"><article v-for="item in visibleContextCards" :key="String(item.context_id)" class="stat-card market-context-card" :class="{interactive:indexHistoryAvailable || item.is_tradable_proxy && item.display_code}" :role="indexHistoryAvailable || item.is_tradable_proxy && item.display_code ? 'button' : undefined" :tabindex="indexHistoryAvailable || item.is_tradable_proxy && item.display_code ? 0 : undefined" @click="openContext(item)" @keydown.enter="openContext(item)" @keydown.space="openContextWithSpace($event, item)"><div class="label">{{ item.label }}</div><div class="value">{{ num(item.observed_value) }} <span class="delta" :class="direction(numeric(item.today_pct_change))">{{ pct(numeric(item.today_pct_change) == null ? null : Number(item.today_pct_change)/100) }}</span></div><small>{{item.freshness==='historical'?(item.is_partial?'盘中日线未收盘':'最近历史收盘'):'最近观测'}} · {{ item.source ?? '尚未取得指数数据' }} · {{ record(item.display_time).precision === 'date_assumed' ? record(item.display_time).date_label : item.freshness === 'historical' && item.source_timestamp ? String(item.source_timestamp).slice(0,10) : stamp(item.source_timestamp) }} · {{ displayStatus(item) }}<small v-if="record(item.display_time).note">{{record(item.display_time).note}}</small></small><span class="small-note">{{ item.is_tradable_proxy && item.display_code ? '打开对应 ETF K 线' : indexHistoryAvailable ? '查看指数 K 线' : '本地展示包未发布指数历史' }}</span></article>
      <article v-if="!visibleContextCards.length && !market.data.value?.read_contract" class="stat-card"><div class="label">市场指数</div><div class="value">{{ localMode ? '暂无可用市场数据' : '待同步' }}</div></article></div>
    <section v-if="indexHistoryAvailable && selectedContext" class="card market-context-detail" aria-live="polite"><div class="card-header"><div><h2>{{selectedContext.label}} · 指数 K 线</h2><small>最近历史收盘 {{num(contextHistory.data.value?.summary?.price)}} · {{pct(contextHistory.data.value?.summary?.change_ratio)}} · {{contextHistory.data.value?.source_as_of??'尚未同步'}}；不冒充今日实时</small></div><div class="actions"><button v-if="canSync && selectedIndexSupported" class="button small" :disabled="busy" @click="syncIndex">下载指数历史</button><button class="button small" @click="contextHistory.reload()">重新读取 K 线</button><button class="button small" @click="selectedContextId=''">关闭</button></div></div><p v-if="!selectedIndexSupported" class="notice" role="status">当前版本仅支持三个 A 股指数历史下载；该指数保留原有观测卡片，暂不提供 OHLC 缓存。</p><PageState :loading="contextHistory.loading.value" :error="contextHistory.error.value" :empty="!contextHistory.data.value?.available" title="指数历史尚未准备" :description="selectedIndexSupported ? '需要管理员下载真实开高低收数据。旧点位快照不拼成蜡烛图；下载失败保留已有历史。' : '当前版本暂不支持该指数的历史 OHLC 缓存；保留原有观测，不拼造蜡烛图。'" @retry="contextHistory.reload"><EtfChart v-if="contextHistory.data.value?.available" :data="contextHistory.data.value" :label="String(selectedContext.label)" @period="indexPeriod=$event"/></PageState></section>
  </DeferredContent>

  <!-- 3. 市场宽度与沪深300被动比例 -->
  <section class="card section hs300-ratio-card" data-testid="hs300-ratio-card" aria-labelledby="hs300-ratio-heading"><div class="card-header"><div><h2 id="hs300-ratio-heading">沪深300 被动配置比例</h2><p>研究快照：ETF 市值 / 沪深300 成分股流通市值。仅用于研究上下文。</p></div><span class="small-note">不进入评分或仓位</span></div><div class="card-body"><div v-if="hs300Ratio.data.value?.status==='available'" class="hs300-ratio-grid"><article v-for="item in hs300Ratio.data.value.items" :key="String(item.numerator_basis)" class="hs300-ratio-item"><strong>{{ item.numerator_basis === 'aum_at_nav' ? '单位净值口径' : '收盘口径' }}</strong><span class="value">{{ typeof item.ratio === 'number' ? (item.ratio * 100).toFixed(3) + '%' : '—' }}</span><small>{{ item.trade_date }} · 滞后 {{ item.lag_days }} 天 · {{ item.observation_kind ?? '研究快照' }}</small></article></div><p v-else class="muted">暂无可用比例数据。</p></div></section>
  <div class="card section" data-testid="full-market-breadth"><div class="card-header"><h2>全市场涨跌宽度</h2><small>独立 A 股快照，非 ETF 样本</small></div><div class="card-body"><div v-for="item in breadth" :key="String(item.sector_name)" class="actions"><strong>{{ item.sector_name }}</strong><span class="bull">上涨 {{ num(record(item.breadth).up,0) }}</span><span class="bear">下跌 {{ num(record(item.breadth).down,0) }}</span><span>平盘 {{ num(record(item.breadth).flat,0) }}</span><small>{{ item.source_as_of }}</small></div><p v-if="!breadth.length" class="muted">尚无全市场宽度快照，缺失项不填零。</p></div></div>

  <!-- 4. 行业与概念板块 -->
  <section id="market-boards" class="card section" aria-labelledby="boards-heading"><div class="card-header"><div><h2 id="boards-heading">行业与概念板块</h2><p>读取原有行业 / 概念 / 全市场快照；每类数据独立显示。</p></div><button v-if="canSync" class="button" :disabled="busy" @click="syncDiscovery">同步市场目录与板块</button></div>
    <p v-if="sectors.error.value" class="notice warning-notice" role="alert">板块读取失败，保留同批次上次结果：{{sectors.error.value}}</p>
    <p v-if="panelStatus(sectors.data.value)" class="notice" data-testid="sector-status">{{panelStatus(sectors.data.value)}}</p>
    <div class="toolbar"><button class="button" :class="{primary:sectorKind==='industry'}" @click="sectorKind='industry';showAll=false">行业板块</button><button class="button" :class="{primary:sectorKind==='concept'}" @click="sectorKind='concept';showAll=false">概念板块</button><input v-model="sectorFilter" aria-label="筛选板块" placeholder="筛选板块名称"/><small>{{ filtered.length }} 个板块 · 可搜索基金 {{ discovery.data.value?.catalog_count ?? '—' }} 个</small></div>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p><p v-if="error" class="notice warning-notice" role="alert">{{ error }}</p>
    <div v-if="!localMode" class="card-body"><p v-if="discovery.data.value?.catalog_warning" class="warning-notice">{{discovery.data.value?.catalog_warning}}</p><small>工作器最近心跳：{{stamp(discovery.data.value?.worker_last_seen_at)}}。无心跳时任务只会排队，需启动同版本 worker。</small><TaskProgress v-for="id in activeTasks" :key="id" :id="id" @finished="jobFinished"/></div><div v-if="!sectorItems.length" class="card-body muted">{{ sectors.error.value || '该类别尚无数据。同步任务完成后会显示；其他类别的数据不会被一起隐藏。' }}<span v-if="localMode"> 请在本机更新后重新读取。</span><span v-else-if="!canSync"> 请管理员在总览同步。</span></div>
    <div class="sector-grid">
      <article
        v-for="s in sectorItems"
        :key="String(s.board_type)+String(s.sector_name)"
        class="sector-tile interactive"
        :class="direction(s.sector_pct_change)"
        tabindex="0"
        :aria-label="`打开${s.sector_name}板块研判抽屉`"
        @click="openSectorDrawer(s)"
        @keydown.enter="openSectorDrawer(s)"
      >
        <strong>{{ s.sector_name }}</strong>
        <span class="numeric">{{ pct(numeric(s.sector_pct_change)==null?null:Number(s.sector_pct_change)/100) }}</span>
        <small>{{ s.is_mock ? '演示数据' : '板块日期 ' + (s.source_as_of ?? '未知') }} · 来源核验状态未发布</small>
        <div class="tile-actions">
          <button type="button" class="button small primary sector-analyze-btn" @click.stop="openSectorDrawer(s)">研判 / K线 →</button>
          <RouterLink class="text-button" :to="{path:'/analysis',query:{q:String(s.sector_name)}}" @click.stop>查找相关 ETF →</RouterLink>
        </div>
      </article>
    </div>
    <div class="table-footer"><span>板块快照日期 {{ sectors.data.value?.source_as_of ?? '未知' }}；匹配 ETF 按名称 / 主题检索，不冒充成分映射。板块数据未含来源核验字段，来源状态待核，不默认已验证。</span><button v-if="filtered.length>12" class="button small" @click="showAll=!showAll">{{ showAll?'收起':'显示全部板块' }}</button></div>
    <div v-if="!localMode" class="card-body"><span v-for="job in (Array.isArray(discovery.data.value?.jobs)?discovery.data.value!.jobs:[])" :key="String(record(job).task)" class="small-note">{{ record(job).task }}：<Badge :value="String(record(job).status)"/> {{ stamp(record(job).finished_at ?? record(job).created_at) }}　</span><RouterLink to="/settings">查看采集步骤和失败原因</RouterLink></div>
  </section>

  <!-- 5. 离线工具与预测边界 (Collapsible) -->
  <details v-if="canSync" class="card section"><summary class="card-header">优先准备 ETF 历史与存储检查</summary><div class="card-body"><p>目录可搜索不等于历史已下载。先预览最多30只，再确认加入研究池；按已知市场市值/成交额优先，未知规模排后。不会下载所有市场基金。</p><div class="toolbar"><label>每批 <input v-model.number="prepareLimit" type="number" min="1" max="30" style="width:80px"/></label><label>已知市值至少 <input v-model.number="prepareScale" type="number" min="0" max="1000" style="width:90px"/>亿元</label><button class="button" @click="previewHistory">预览历史准备清单</button></div><div v-if="plan"><p>{{plan.note}}</p><p v-for="item in plan.items" :key="item.ts_code">{{item.name}} {{item.ts_code}} · 已存 {{item.bars}} 根 · {{item.market_cap_cny==null?'市值未知':num(item.market_cap_cny/1e8)+'亿元'}}</p><button class="button primary" :disabled="!plan.codes.length" @click="prepareHistory">确认准备 {{plan.codes.length}} 只历史</button></div><p>当前数据库 {{bytes(storage.data.value?.database_bytes)}} · 已存日线 {{storage.data.value?.daily_bar_rows??'—'}} 条 · 应用所在文件系统可用 {{bytes(storage.data.value?.application_disk_free_bytes)}}</p><small>{{storage.data.value?.note}}。E盘归档使用 docs/HISTORY_STORAGE_V103.md 中的只读导出流程；不会同步正在运行的SQLite文件。</small><div v-if="!localMode" class="toolbar" style="margin-top: 12px;"><button class="button" :disabled="busy" @click="recompute">重算已存历史指标</button><span class="small-note">已有 K 线但决策快照为空：可先离线重算。单只基金数据不全，不影响其他标的；无历史时在 ETF 详情补齐。</span></div></div></details>
  <details class="card section" @toggle="openOutlook"><summary class="card-header">日／周／月预测的计算与边界</summary><div class="card-body"><p v-if="localMode">研究结果由本地计算。打开基金详情的“未来情景预测”，可查看约 60 个交易日的三个月历史频率和样本说明。</p><OutlookPanel v-else-if="outlookOpened && snapshot.data.value"/></div></details>
  <SectorDrawer v-if="drawerOpen" v-model="drawerOpen" :sector="selectedSector" :generation="generation" />
</section></template>
<style scoped>
.overview-heading { display:grid; align-items:center; grid-template-columns:auto 1fr auto; gap:8px 20px; margin-bottom:8px }
.overview-heading h1 { font-size:clamp(22px, 2.2vw, 28px); line-height:1.3; margin:0 }
.overview-heading .button { grid-area:1 / 3 }
.overview-batch { min-width:0 }
.overview-batch p { margin:0; line-height:1.6 }
.batch-summary.historical { color:var(--warn) }
.overview-tabs { margin-bottom:16px; gap:26px; border-color:var(--border) }
.overview-tabs a { font-size:13px; min-height:42px; font-weight:550 }
@media (max-width:940px) {
  .overview-heading { grid-template-columns:auto 1fr }
  .overview-heading .button { grid-column:2; justify-self:end; width:44px; height:44px; padding:0; border-radius:50% }
  .overview-heading .button span { position:absolute; clip-path:inset(50%); width:1px; height:1px; overflow:hidden; white-space:nowrap }
  .overview-batch { grid-column:1 / -1 }
  .overview-tabs { gap:18px; margin-bottom:12px }
}

.market-context-card.interactive { cursor: pointer; }
.market-context-card:focus-visible { outline: 2px solid var(--accent, #27c5d8); outline-offset: 2px; }
.market-context-card .small-note { display: block; margin-top: 8px; }
.market-context-detail { margin-top: 16px; }
.market-context-chart { display: block; width: 100%; min-height: 150px; color: var(--accent, #27c5d8); background: rgba(0, 0, 0, .12); border-radius: 8px; }
.hs300-ratio-card { margin-top: 16px; }
.hs300-ratio-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; margin-top: 8px; }
.hs300-ratio-item { padding: 12px; border: 1px solid var(--border, #24292f); border-radius: 6px; background: rgba(0, 0, 0, 0.08); display: flex; flex-direction: column; gap: 4px; }
.hs300-ratio-item strong { font-size: 13px; color: var(--text, #c9d1d9); }
.hs300-ratio-item .value { font-size: 20px; font-weight: 600; color: var(--accent, #27c5d8); }
.hs300-ratio-item small { color: var(--muted, #8b949e); font-size: 11px; }
.sector-tile.interactive { cursor: pointer; transition: transform 0.15s ease, border-color 0.15s ease; }
.sector-tile.interactive:hover { border-color: var(--accent, #27c5d8); }
.sector-tile.interactive:focus-visible { outline: 2px solid var(--accent, #27c5d8); outline-offset: 2px; }
.tile-actions { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 8px; flex-wrap: wrap; }
.sector-analyze-btn { font-size: 11px; padding: 2px 8px; }
</style>
