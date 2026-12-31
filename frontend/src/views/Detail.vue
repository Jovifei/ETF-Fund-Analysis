<script setup lang="ts">
import {computed,defineAsyncComponent,ref} from 'vue'
import {useRoute} from 'vue-router'
import {useQuery} from '../lib/query'
import {useVisibleRefresh} from '../lib/useVisibleRefresh'
import {num,pct,direction,stamp,levelPrice,record,numeric,historicalQuote,quoteChange} from '../lib/format'
import type {Detail,ChartData,SupportLevel} from '../lib/types'
import PageState from '../components/PageState.vue'
import Badge from '../components/Badge.vue'
import FavoriteButton from '../components/FavoriteButton.vue'
import HistoryLoader from '../components/HistoryLoader.vue'
import IndicatorReadings from '../components/IndicatorReadings.vue'
import AvailabilityMatrix from '../components/AvailabilityMatrix.vue'
import { availabilityReason } from '../lib/availability'
import {withGeneration} from '../lib/generation'
import ForecastCards from '../components/ForecastCards.vue'
import SampleFrequency from '../components/SampleFrequency.vue'
import CloseHistory from '../components/CloseHistory.vue'
import type {Forecast} from '../lib/types'
import {ChartCandlestick, ChartNoAxesCombined, Sparkles} from 'lucide-vue-next'
const EtfChart = defineAsyncComponent(() => import('../components/EtfChart.vue'))
const OutlookPanel = defineAsyncComponent(() => import('../components/OutlookPanel.vue'))
const ResearchPanel = defineAsyncComponent(() => import('../components/ResearchPanel.vue'))
const route=useRoute(),code=computed(()=>String(route.params.code??'').toUpperCase()),interval=ref('1d'),tab=ref<'chart'|'forecast'|'ai'>(route.query.tab==='ai'?'ai':route.query.tab==='forecast'?'forecast':'chart')
const latestLocation=computed(()=>{const query={...route.query};delete query.generation;return{path:route.path,query,hash:route.hash}})
const detailQuery=useQuery<Detail & {research_source?:'database'|'local_bundle'}>(()=>withGeneration('/api/workspace/instruments/'+encodeURIComponent(code.value),typeof route.query.generation==='string'?route.query.generation:undefined))
// A pinned view must not combine a different fund or generation with the requested chart.
const detailMismatch = computed(() => {
  const value = detailQuery.data.value
  const generation = route.query.generation
  if (!value) return false
  return value.instrument?.ts_code !== code.value || (generation !== undefined &&
    (typeof generation !== 'string' || value.generation == null || String(value.generation) !== generation))
})
const q = {
  ...detailQuery,
  data: computed(() => detailMismatch.value ? null : detailQuery.data.value),
  error: computed(() => detailMismatch.value ? '基金代码或批次不匹配，请重新读取。' : detailQuery.error.value),
}
const chartUrl=computed(()=>q.data.value?.read_as_of?withGeneration('/api/workspace/instruments/'+encodeURIComponent(code.value)+'/chart?interval='+interval.value+'&limit=500&as_of='+encodeURIComponent(q.data.value.read_as_of),q.data.value.generation):null)
const chartQuery=useQuery<ChartData>(chartUrl)
const chartView=computed(()=>{
  const chart=chartQuery.data.value,detail=q.data.value
  if (!chart || !detail || chart.ts_code !== code.value || chart.interval !== interval.value || chart.as_of !== detail.read_as_of) return null
  return detail.generation == null || chart.generation === detail.generation ? chart : null
})
const chart={...chartQuery,data:chartView}
const boardReference = computed(() => {
  const detail = q.data.value
  const row = detail?.decision
  const current = chartView.value
  if (!current || !detail?.indicator_as_of || !row || row.ts_code !== code.value
      || current.generation !== detail.generation
      || detail.daily_as_of !== detail.indicator_as_of
      || !detail.chart_series_id || detail.chart_series_id !== current.series_id
      || !detail.indicator_input_hash || detail.indicator_input_hash !== current.input_hash
      || detail.indicator_basis === 'intraday_provisional_research'
      || (row.grade_final != null && row.grade_final !== row.grade)) return null
  return { ts_code: row.ts_code, grade: row.grade, as_of: detail.indicator_as_of }
})
useVisibleRefresh(()=>q.refresh())
const chartPeriods=computed(()=>[{id:'1d',name:'日 K'},{id:'1w',name:'周 K'},{id:'1mo',name:'月 K'},{id:'30m',name:'30 分钟'},{id:'60m',name:'小时 K'}].filter(p=>q.data.value?.research_source!=='local_bundle'||['1d','1w','1mo'].includes(p.id)))
const chartBasis = ref<'raw' | 'research' | null>(null)
const researchBars = computed(() => {
  const current = chart.data.value
  return chartBasis.value === 'research' && current?.basis_transition && current.research_bars?.length ? current.research_bars : null
})
const sr = computed(() => {
  const current = chart.data.value
  if (!current) return interval.value === '1d' ? q.data.value?.support_resistance : null
  if (researchBars.value) {
    return current.research_sr_overlay_allowed ? current.research_support_resistance : null
  }
  if (!current.sr_overlay_allowed || current.raw_overlay_allowed === false ||
      (current.basis_transition === true && current.raw_overlay_allowed !== true)) return null
  return current.support_resistance
})
const entry=computed(()=>record(q.data.value?.decision?.entry_exit_ref))
const pricePosition = computed(() => {
  const labels: Record<string, string> = { inside_band: '位于区间内', above_resistance: '高于压力区', below_support: '低于支撑区' }
  return labels[String(entry.value.position)] ?? '区间位置待核对'
})
// Gate the summary and the full panel from the same detail read, including explicit missing horizons.
const studies = computed<Record<string, Forecast>>(() => {
  const detail = q.data.value
  const gate = detail?.availability?.forecasts
  const rows: Record<string, Forecast> = {}
  for (const days of [1, 3, 7, 20, 60]) {
    const value = detail?.forecasts?.[days]
    const check = gate?.by_horizon?.[days]
    const blocked = gate?.status === 'unavailable' || (check && check.status !== 'available')
    if (!blocked) {
      if (value) rows[days] = value
      continue
    }
    rows[days] = { ...value, unavailable_reason: value?.unavailable_reason || check?.reason_code || gate?.reason_code || 'forecast_values_unavailable',
          p_up: null, expected_return: null, q10: null, q50: null, q90: null }
  }
  return rows
})
const themeRank=computed(()=>record(q.data.value?.decision?.theme_relative_strength))
const isHistorical = computed(() => q.data.value && historicalQuote(q.data.value.quote))
const displayedChange = computed(() => q.data.value && quoteChange(q.data.value.quote))
const closeDate = computed(() => {
  const source = q.data.value?.quote.source_time
  return typeof source === 'string' && /^\d{4}-\d{2}-\d{2}/.test(source) ? source.slice(0, 10) : '日期待核验'
})
const quoteWarning = computed(() => {
  const warnings: Record<string, string> = {
    stale: '报价已过期，仅供回看。', degraded: '报价来源已降级，不能当作实时行情。',
    unverified: '报价时间未核验，不能当作实时行情。', historical_close: '仅有历史收盘价，没有实时行情。',
  }
  return warnings[String(q.data.value?.quote.status)] ?? ''
})
const decisionExplanation=computed(()=>q.data.value?.decision_explanation)
const reasonLabels:Record<string,string>={instrument_disabled:'该标的未启用研究池，仍可查看已有数据。',history_not_prepared:'尚未准备历史行情；需要时可点击下方按钮明确发起。',history_qualification_blocked:'历史数据资格未通过，受影响指标与决策保持阻断。',unexplained_price_discontinuity:'历史价格有无法解释的断点，研究指标与决策保持阻断。',invalid_ohlc:'历史 OHLC 不合法，图表不使用该记录。',ambiguous_price_basis:'历史记录混用了不同价格口径。',price_basis_mismatch:'原始行情与调整研究口径不同，无法映射的叠加线已隐藏。',indicator_values_unavailable:'当前没有可用的指标值。',indicator_snapshot_after_read_time:'指标快照晚于本次读取时点，未用于本次展示。',forecast_snapshot_after_read_time:'预测快照晚于本次读取时点，未用于本次展示。',forecast_not_generated:'当前没有可用预测；这不会隐藏价格和图表。',decision_snapshot_after_read_time:'决策快照晚于本次读取时点，未用于本次展示。',decision_not_generated:'当前没有生成研究决策快照。',quote_unavailable:'当前没有可显示的报价。',no_previous_snapshot:'暂无上一次决策快照可比较。',instrument_absent_from_previous_snapshot:'该标的不在上一次决策快照中。',volume_missing_or_unverified:'成交量缺失或单位未核验；量能相关研究不可用。'}
function reasonLabel(code:unknown){return typeof code==='string'?reasonLabels[code]??availabilityReason(code):'原因未记录'}
function decisionDeltaText(){const delta=record(decisionExplanation.value?.comparison);if(delta.status==='available'){if(delta.grade_changed)return `结论由 ${String(delta.previous_grade??'未知')} 变为 ${String(delta.current_grade??'未知')}`;if(delta.data_status_changed)return `研究数据状态由 ${String(delta.previous_data_status??'未知')} 变为 ${String(delta.current_data_status??'未知')}`;return '结论与数据状态均未变化'}return reasonLabel(delta.reason_code)}
function evidenceCaveatText() {
  const codes = decisionExplanation.value?.evidence_caveats ?? []
  if (!codes.length) return '当前未记录额外数据阻断。'
  const causes = codes.map(code => reasonLabel(code).replace(/。$/, ''))
  return [...new Set(causes)].join('。') + '。'
}
function zoneText(level:SupportLevel|number|null|undefined){
  const rec=record(level)
  const low=numeric(rec.zone_low), high=numeric(rec.zone_high)
  if(low!=null&&high!=null&&low!==high) return `${num(low,3)}–${num(high,3)}`
  return num(levelPrice(level as SupportLevel),3)
}
function distance(level: SupportLevel | number | null | undefined) {
  if (!chart.data.value?.available) return null
  const price = levelPrice(level)
  const reference = researchBars.value ? researchBars.value.at(-1)?.close : q.data.value?.quote.price
  if (price == null || !reference || !Number.isFinite(reference) || reference <= 0) return null
  return price / reference - 1
}
const distanceLabel = computed(() => researchBars.value ? '较研究收盘' : '较最后报价')
const supportLevelContext = computed(() => {
  if (!sr.value) return '暂无与图表口径匹配的价位'
  const basis = researchBars.value ? '研究价' : chart.data.value ? '图表价' : '价格口径待核验'
  return '聚类价格带 · ' + basis + ' · ' + (sr.value.source_as_of_date ? '价位截至 ' + sr.value.source_as_of_date : '价位日期未知')
})
</script>
<template><div v-if="typeof route.query.generation==='string'" class="pinned-bar"><span>固定批次</span><RouterLink class="button" data-testid="read-latest-generation" :to="latestLocation">最新批次</RouterLink></div><PageState :loading="q.loading.value&&!q.data.value" :error="q.data.value?'':q.error.value" :empty="!q.data.value" @retry="q.reload"><template v-if="q.data.value"><div v-if="q.error.value" class="notice warning-notice" role="status">详情刷新失败，下面保留上次成功读取的数据：{{q.error.value}}</div><div class="page-heading fund-heading"><div><p class="eyebrow">{{q.data.value.instrument.kind}} / {{code}} / {{q.data.value.instrument.theme_l1}}</p><h1>{{q.data.value.instrument.name}} <span class="grade" :data-grade="q.data.value.decision?.grade">{{q.data.value.decision?.grade??'研究决策未生成'}}</span></h1><div data-testid="detail-research-summary">
  <p class="fund-reason" v-if="decisionExplanation?.primary_basis || q.data.value.decision?.grade_reason">{{decisionExplanation?.primary_basis || q.data.value.decision?.grade_reason}}</p>
  <p class="as-of">指标截至 {{q.data.value.indicator_as_of??'未知'}}</p>
</div></div><div class="heading-actions"><FavoriteButton :code="code"/><RouterLink class="button" :to="{path:'/holdings',query:{code}}">录入持仓</RouterLink></div></div><div v-if="q.data.value.instrument.enabled===false" class="notice" role="status">{{reasonLabel(q.data.value.availability?.instrument?.reason_code)}}</div><div v-if="q.data.value.quote.is_mock||q.data.value.quote.status==='mock'" class="notice warning-notice" role="status">演示/Mock 报价，不可操作。</div>
 <p v-if="q.data.value.is_stale" class="stale-line" data-testid="local-bundle-status" role="status">当前为历史数据，仅供回看。<span v-if="quoteWarning && q.data.value.quote.status !== 'stale'">{{ quoteWarning }}</span></p>
<p v-else-if="quoteWarning" class="stale-line" role="status">{{ quoteWarning }}</p>
<CloseHistory v-if="chartView && (!chartView.basis_transition || chartBasis) && !q.data.value.history_issue
  && q.data.value.chart_series_id && chartView.series_id === q.data.value.chart_series_id
  && chartView.source_as_of === q.data.value.daily_as_of" :chart="chartView" :research="chartBasis === 'research'"/>
<div class="detail-result-cards" data-testid="detail-result-cards"><article class="stat-card">
  <div class="label">{{ isHistorical ? '历史收盘' : '最后观测价格' }}<Badge v-if="q.data.value.quote.status !== 'historical_close'" :value="q.data.value.quote.status"/></div>
  <div class="value" :class="direction(displayedChange)">
    {{ num(q.data.value.quote.price, 3) }}
    <span v-if="displayedChange != null" class="delta">{{ pct(displayedChange) }}</span>
  </div>
  <small v-if="isHistorical">收盘 · {{ closeDate }}</small>
  <small v-else>{{ displayedChange == null ? '报价' : '报价涨跌' }} · {{ stamp(q.data.value.quote.source_time) }}</small>
</article><article class="stat-card"><div class="label">支撑带</div><div class="value">{{zoneText(sr?.nearest_support)}}</div><small>{{distanceLabel}} {{pct(distance(sr?.nearest_support))}} · {{pricePosition}}</small></article><article class="stat-card"><div class="label">压力带</div><div class="value">{{zoneText(sr?.nearest_resistance)}}</div><small>{{distanceLabel}} {{pct(distance(sr?.nearest_resistance))}} · {{String(themeRank.label??'主题相对强弱不足')}}</small></article><article class="stat-card"><div class="label">我的每份成本</div><div class="value">{{num(q.data.value.holding?.cost_price,3)}}</div><small v-if="q.data.value.holding">盈亏 <span :class="direction(q.data.value.holding.pnl_ratio)">{{pct(q.data.value.holding.pnl_ratio)}}</span></small><small v-else>持仓未录入</small></article></div>
  <div class="level-source">{{ supportLevelContext }}</div>
<section class="quarter-panel" data-testid="quarter-evidence" aria-label="三个月研究样本">
  <div><h2>三个月 · 60 个交易日</h2><small>历史相似样本上涨频率 · 未校准</small></div>
  <SampleFrequency :value="studies[60]"/>
</section>
<p v-if="decisionExplanation?.evidence_caveats?.length" class="notice warning-notice" role="status">{{ evidenceCaveatText() }}</p>
  <div v-if="q.data.value.history_issue" class="notice warning-notice" role="status">历史资格阻断：{{q.data.value.history_issue}}。原始 K 线未改写。</div>

<div v-if="q.data.value.availability?.history?.status==='unavailable'" class="notice" role="status">{{reasonLabel(q.data.value.availability.history.reason_code)}}</div>
<div v-if="q.data.value.availability?.forecasts?.status==='unavailable'" class="notice" role="status">{{reasonLabel(q.data.value.availability.forecasts.reason_code)}}</div>
<div class="section-tabs detail-tabs" role="group" aria-label="详情内容分栏">
  <button :class="{active:tab==='chart'}" :aria-pressed="tab==='chart'" @click="tab='chart'"><ChartCandlestick :size="15" aria-hidden="true"/>图表指标</button>
  <button :class="{active:tab==='forecast'}" :aria-pressed="tab==='forecast'" @click="tab='forecast'"><ChartNoAxesCombined :size="15" aria-hidden="true"/>情景研究</button>
  <button :class="{active:tab==='ai'}" :aria-pressed="tab==='ai'" @click="tab='ai'"><Sparkles :size="15" aria-hidden="true"/>AI 研究</button>
</div>
<template v-if="tab==='chart'">
  <div class="card detail-chart"><div class="line-context">
    <span v-if="q.data.value.research_source === 'local_bundle' && chart.data.value?.available" data-testid="local-history-read-only">本机结果只读 · </span>图表支撑与压力可能早于报价。
  </div><HistoryLoader v-if="q.data.value.research_source !== 'local_bundle' || !chart.data.value?.available" :code="code" :read-only="q.data.value.research_source==='local_bundle'" @updated="q.reload();chart.reload()"/><div v-if="!chart.data.value?.available" class="toolbar" aria-label="切换K线周期"><button class="button" v-for="p in chartPeriods" :key="p.id" @click="interval=p.id">{{p.name}}</button></div><PageState :loading="chart.loading.value" :error="chart.error.value" :empty="!chart.data.value?.available" title="该周期暂无合格数据" :description="chart.data.value?.reason??'日线不会冒充分钟线；请检查数据同步状态。'" @retry="chart.reload"><EtfChart v-if="chart.data.value?.available" :key="code + ':' + interval" :data="chart.data.value" focus-nearest-levels @basis="chartBasis=$event" :cost="q.data.value.holding?.cost_price" :trade-structure="q.data.value.decision?.structure_v1 ?? null" :board-reference="boardReference" :allow-minutes="q.data.value.research_source!=='local_bundle'" @period="interval=$event"/></PageState></div>
  <div v-if="chart.data.value?.core_snapshot_match===false||chart.data.value?.history_truncated" class="notice warning-notice">图表历史与最新指标快照未完全对齐或历史已截断，请核对数据版本；不能把它当作决策快照的精确历史回放。</div>
  <div v-if="chart.data.value?.history_issue||chart.data.value?.qualification==='mock'" class="notice warning-notice">{{chart.data.value?.history_issue?`价格连续性/单位问题：${chart.data.value.history_issue}`:'图表来源为 Mock'}}。未用于操作级信号。</div><div v-if="chart.data.value?.indicator_note" class="notice" role="status">{{chart.data.value.indicator_note}}</div><div v-if="q.data.value.holding&&!chart.data.value?.cost_overlay_allowed" class="notice">当前价格基准不允许直接叠加持仓成本线，避免复权口径混淆。</div>
  <div class="card"><div class="card-header"><div><h2>指标快照数值</h2><p>{{q.data.value.indicator_version}} · {{q.data.value.indicator_as_of}} · 不由 AI 计算</p></div></div><div class="card-body"><IndicatorReadings :readings="chart.data.value?.studies?.readings??[]"/></div></div>
</template>
<template v-else-if="tab==='forecast'">
  <div class="card"><div class="card-header"><div><h2>未来研究情景</h2><p>预测与真实 K 线分离；区间不代表承诺，历史频率不等于校准概率。</p></div></div><div class="card-body"><template v-if="q.data.value.research_source === 'local_bundle'">
    <p class="small-note">本地计算，同一批次内的研究结果。各期限的样本分别核验。</p>
    <ForecastCards :forecasts="studies"/>
  </template>
  <OutlookPanel v-else :code="code" :forecasts="studies"/></div></div>
</template>
<ResearchPanel v-else :code="code"/>
<details class="detail-meta-toggle">
    <summary class="meta-toggle-summary">
      <span>数据溯源与计算口径</span>
    </summary>
    <p v-if="q.data.value.research_source === 'local_bundle'">需要补充行情时，先在本机计算并发布，再读取最新批次。</p>
  <p class="small-note" data-testid="detail-freshness">报价来源 {{q.data.value.quote.source??'无报价'}} · 决策快照 {{stamp(q.data.value.decision_time)}} · 报价源时间 {{q.data.value.quote.source_time??'未知'}} · 抓取 {{q.data.value.quote.fetched_at??'未知'}} · 指标截至 {{q.data.value.indicator_as_of??'未知'}} · 快照 {{q.data.value.snapshot_id??'未生成'}} · 详情读取 {{q.data.value.read_as_of??'未知'}} · K线源日期 {{chart.data.value?.source_as_of??'未知'}} · K线读取 {{chart.data.value?.as_of??'未知'}} · 计算完成 {{chart.data.value?.computed_at??'未知'}} · 显示口径 {{chart.data.value?.display_price_basis??'未知'}} · 研究口径 {{chart.data.value?.research_price_basis??'未知'}} · 指标口径 {{chart.data.value?.indicator_basis??'未知'}} · 输入 {{chart.data.value?.input_hash??'未知'}} · 序列 {{chart.data.value?.series_id??'未知'}}</p>
  </details>
  <details v-if="decisionExplanation" class="detail-meta-toggle" data-testid="decision-explanation">
  <summary class="meta-toggle-summary">研究决策说明 · 与上次对比</summary>
  <p><strong>当前结论</strong> {{decisionExplanation.conclusion??'研究决策未生成'}}</p>
  <p><strong>依据</strong> {{decisionExplanation.primary_basis??reasonLabel(q.data.value.availability?.decision?.reason_code)}}</p>
  <p><strong>与上次相比</strong> {{decisionDeltaText()}}</p>
  <small>计算截止 {{stamp(decisionExplanation.computed_at)}} · actionable=false</small>
</details>
<AvailabilityMatrix :availability="q.data.value.availability" />
</template></PageState></template>
<style scoped>


.stale-line { flex-wrap:wrap; color:var(--warn); font-size:12px; display:flex; align-items:center; gap:8px; margin:10px 0 }
.stale-line::before { content:""; height:6px; width:6px; border-radius:50%; background:currentColor }
.fund-heading p.fund-reason { color:var(--text); font-size:13px }
.fund-heading .grade { font-size:12px; display:inline-block; vertical-align:middle }
.line-context { padding:12px 16px 0; color:var(--muted); font-size:12px; line-height:1.6 }
.pinned-bar { display:flex; align-items:center; justify-content:space-between; gap:10px; margin-bottom:12px; padding-bottom:10px; border-bottom:1px solid var(--border); color:var(--muted); font-size:12px }
.fund-heading { flex-direction:row; align-items:center; gap:12px; margin-bottom:14px }
.fund-heading h1 { font-size:clamp(21px, 2.4vw, 30px) }
.fund-heading p { line-height:1.6; margin-top:4px }
.fund-heading .as-of { font-size:12px }
.detail-result-cards { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); margin:12px 0 0; border-radius:10px; border:1px solid var(--border); background:var(--card) }
.detail-result-cards .stat-card { border:0; padding:16px var(--research-inset); border-radius:0; min-width:0; border-left:1px solid var(--border); background:transparent }
.detail-result-cards .stat-card:first-child { border:0 }
.detail-result-cards .value { font-size:clamp(16px,1.45vw,22px); line-height:1.55; font-variant-numeric:tabular-nums; margin-block:5px }
.detail-result-cards .stat-card small { line-height:1.5; font-size:11px }
.detail-result-cards .label { line-height:max(22px, 1.6em); align-items:flex-start; align-content:flex-start }
@supports (grid-template-rows:subgrid) {
  .detail-result-cards .stat-card { display:grid; grid-row:span 3; grid-template-rows:subgrid; align-items:start }
  .detail-result-cards .label { align-self:stretch }
}
@supports not (grid-template-rows:subgrid) {
  /* Older WebViews need space for the quote badge, even when it wraps. */
  .detail-result-cards .label { min-height:2em }
  @media (max-width:420px), (min-width:1051px) and (max-width:1140px) {
    .detail-result-cards .label { min-height:calc(3em + 16px) }
  }
}
.level-source { color:var(--muted); font-size:11px; margin:7px 0 14px }
.quarter-panel { display:flex; gap:14px 28px; align-items:center; border-left:3px solid var(--forecast); background:color-mix(in srgb,var(--forecast) 6%,var(--card)); padding:12px var(--research-inset); padding-left:calc(var(--research-inset) - 2px); border-radius:4px 9px 9px 4px; margin-bottom:10px }
.quarter-panel h2 { font-size:14px; margin-bottom:4px }
.quarter-panel > div { flex-shrink:0 }
.quarter-panel small { font-size:12px; color:var(--muted) }
.quarter-panel :deep(.study-frequency strong:not(.missing)) { font-size:21px }
.detail-tabs { gap:26px; margin:12px 0 }
.detail-tabs button { display:inline-flex; gap:7px; align-items:center; font-size:14px; min-height:44px }
@media(max-width:980px) {
  .detail-result-cards { grid-template-columns:repeat(2,minmax(0,1fr)) }
  .detail-result-cards .stat-card:nth-child(odd) { border-left:0 }
  .detail-result-cards .stat-card:nth-child(n+3) { border-top:1px solid var(--border) }
}
@media(max-width:680px) {
  .fund-heading .button, .pinned-bar .button { min-height:42px }
  .pinned-bar { padding-bottom:6px; margin-bottom:8px }
  .fund-heading { gap:6px; margin:0 0 8px; display:grid; grid-template-columns:minmax(0,1fr) auto; align-items:start }
  .fund-heading .heading-actions { width:auto; display:grid; justify-items:end; justify-content:end; gap:2px }
  .fund-heading .heading-actions .button { padding-inline:8px; font-size:12px }
  .fund-heading .eyebrow { margin-bottom:3px }
  .fund-heading h1 { line-height:1.45; font-size:20px }
  .fund-heading .grade { font-size:11px }
  .fund-heading .as-of { margin-top:2px }
  .fund-heading .fund-reason { overflow-wrap:anywhere }
  .level-source { margin:6px 0 9px }
  .detail-result-cards .stat-card { padding-block:9px }
  .detail-result-cards .value { font-size:19px }
  .quarter-panel { flex-wrap:wrap; gap:6px; padding-block:10px }
  .quarter-panel > div { flex-shrink:1 }
  .detail-tabs { display:flex; gap:8px; justify-content:space-between }
  .detail-tabs button { font-size:13px; gap:5px }
}
.detail-meta-toggle {
  margin: 8px 0 16px;
  background: rgba(255, 255, 255, 0.02);
  border: 1px solid var(--border, #24292f);
  border-radius: 6px;
  padding: 6px 12px;
}
.meta-toggle-summary {
  cursor: pointer;
  font-size: 12px;
  color: var(--muted, #8b949e);
  user-select: none;
  display:list-item;
  padding-block:6px;
}
.meta-toggle-summary:hover {
  color: var(--text, #c9d1d9);
}
.detail-meta-toggle[open] .meta-toggle-summary {
  margin-bottom: 6px;
  border-bottom: 1px dashed rgba(255, 255, 255, 0.08);
  padding-bottom: 4px;
}
</style>
