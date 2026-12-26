<script setup lang="ts">
import {computed,defineAsyncComponent,ref} from 'vue'
import {useRoute} from 'vue-router'
import {useQuery} from '../lib/query'
import {useVisibleRefresh} from '../lib/useVisibleRefresh'
import {num,pct,direction,stamp,levelPrice,record,numeric} from '../lib/format'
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
const EtfChart = defineAsyncComponent(() => import('../components/EtfChart.vue'))
const OutlookPanel = defineAsyncComponent(() => import('../components/OutlookPanel.vue'))
const ResearchPanel = defineAsyncComponent(() => import('../components/ResearchPanel.vue'))
const route=useRoute(),code=computed(()=>String(route.params.code??'').toUpperCase()),interval=ref('1d'),tab=ref<'chart'|'forecast'|'ai'>(route.query.tab==='ai'?'ai':route.query.tab==='forecast'?'forecast':'chart')
const latestLocation=computed(()=>{const query={...route.query};delete query.generation;return{path:route.path,query,hash:route.hash}})
const q=useQuery<Detail & {research_source?:'database'|'local_bundle'}>(()=>withGeneration('/api/workspace/instruments/'+encodeURIComponent(code.value),typeof route.query.generation==='string'?route.query.generation:undefined))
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
const chartBasis = ref<'raw' | 'research'>('raw')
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
const themeRank=computed(()=>record(q.data.value?.decision?.theme_relative_strength))
const decisionExplanation=computed(()=>q.data.value?.decision_explanation)
const reasonLabels:Record<string,string>={instrument_disabled:'该标的未启用研究池，仍可查看已有数据。',history_not_prepared:'尚未准备历史行情；需要时可点击下方按钮明确发起。',history_qualification_blocked:'历史数据资格未通过，受影响指标与决策保持阻断。',unexplained_price_discontinuity:'历史价格有无法解释的断点，研究指标与决策保持阻断。',invalid_ohlc:'历史 OHLC 不合法，图表不使用该记录。',ambiguous_price_basis:'历史记录混用了不同价格口径。',price_basis_mismatch:'原始行情与调整研究口径不同，无法映射的叠加线已隐藏。',indicator_values_unavailable:'当前没有可用的指标值。',indicator_snapshot_after_read_time:'指标快照晚于本次读取时点，未用于本次展示。',forecast_snapshot_after_read_time:'预测快照晚于本次读取时点，未用于本次展示。',forecast_not_generated:'当前没有可用预测；这不会隐藏价格和图表。',decision_snapshot_after_read_time:'决策快照晚于本次读取时点，未用于本次展示。',decision_not_generated:'当前没有生成研究决策快照。',quote_unavailable:'当前没有可显示的报价。',no_previous_snapshot:'暂无上一次决策快照可比较。',instrument_absent_from_previous_snapshot:'该标的不在上一次决策快照中。',volume_missing_or_unverified:'成交量缺失或单位未核验；量能相关研究不可用。'}
function reasonLabel(code:unknown){return typeof code==='string'?reasonLabels[code]??availabilityReason(code):'原因未记录'}
function decisionDeltaText(){const delta=record(decisionExplanation.value?.comparison);if(delta.status==='available'){if(delta.grade_changed)return `结论由 ${String(delta.previous_grade??'未知')} 变为 ${String(delta.current_grade??'未知')}`;if(delta.data_status_changed)return `研究数据状态由 ${String(delta.previous_data_status??'未知')} 变为 ${String(delta.current_data_status??'未知')}`;return '结论与数据状态均未变化'}return reasonLabel(delta.reason_code)}
function evidenceCaveatText(){const values=decisionExplanation.value?.evidence_caveats??[];return values.length?values.map(reasonLabel).join('；'):'当前未记录额外数据阻断。'}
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
  if (!sr.value) return '暂无匹配价位'
  const basis = researchBars.value ? '研究价格序列' : chart.data.value ? '图表价格序列' : '价格口径待核验'
  return '价位截至 ' + (sr.value.source_as_of_date ?? '未知') + ' · ' + basis
})
</script>
<template><div v-if="typeof route.query.generation==='string'" class="toolbar"><span class="small-note">当前查看固定批次；批次过期或已回收时可主动读取最新数据。</span><RouterLink class="button" data-testid="read-latest-generation" :to="latestLocation">读取最新批次</RouterLink></div><PageState :loading="q.loading.value&&!q.data.value" :error="q.data.value?'':q.error.value" :empty="!q.data.value" @retry="q.reload"><template v-if="q.data.value"><div v-if="q.error.value" class="notice warning-notice" role="status">详情刷新失败，下面保留上次成功读取的数据：{{q.error.value}}</div><div class="page-heading"><div><p class="eyebrow">{{q.data.value.instrument.kind}} / {{code}} / {{q.data.value.instrument.theme_l1}}</p><h1>{{q.data.value.instrument.name}} <span class="grade" :data-grade="q.data.value.decision?.grade">{{q.data.value.decision?.grade??'研究决策未生成'}}</span></h1><div data-testid="detail-research-summary">
  <p v-if="decisionExplanation?.primary_basis || q.data.value.decision?.grade_reason">{{decisionExplanation?.primary_basis || q.data.value.decision?.grade_reason}}</p>
  <p>指标截至 {{q.data.value.indicator_as_of??'未知'}}</p>
</div></div><div class="heading-actions"><FavoriteButton :code="code"/><RouterLink class="button" :to="{path:'/holdings',query:{code}}">录入持仓</RouterLink><button class="button primary" @click="tab='ai'">AI 研究</button></div></div><div v-if="q.data.value.instrument.enabled===false" class="notice" role="status">{{reasonLabel(q.data.value.availability?.instrument?.reason_code)}}</div><div v-if="q.data.value.quote.is_mock||q.data.value.quote.status==='mock'" class="notice warning-notice" role="status">演示/Mock 报价，不可操作。</div>
 <p v-if="q.data.value.is_stale" class="notice warning-notice" data-testid="local-bundle-status" role="status">当前为历史数据，仅供回看。</p>
<div class="cards detail-result-cards" data-testid="detail-result-cards"><article class="stat-card"><div class="label">最后观测价格<Badge :value="q.data.value.quote.status"/></div><div class="value" :class="direction(q.data.value.quote.change_ratio)">{{num(q.data.value.quote.price,3)}}<span class="delta">{{pct(q.data.value.quote.change_ratio)}}</span></div><small>{{stamp(q.data.value.quote.source_time)}} · {{q.data.value.quote.source??'无报价'}}</small></article><article class="stat-card"><div class="label">支撑带 · 聚类价格区</div><div class="value">{{zoneText(sr?.nearest_support)}}</div><small>{{distanceLabel}} {{pct(distance(sr?.nearest_support))}} · {{String(entry.position??'unknown')}}</small><small>{{supportLevelContext}}</small></article><article class="stat-card"><div class="label">压力带 · 聚类价格区</div><div class="value">{{zoneText(sr?.nearest_resistance)}}</div><small>{{distanceLabel}} {{pct(distance(sr?.nearest_resistance))}} · {{String(themeRank.label??'主题相对强弱不足')}}</small><small>{{supportLevelContext}}</small></article><article class="stat-card"><div class="label">我的每份成本</div><div class="value">{{num(q.data.value.holding?.cost_price,3)}}</div><small>持仓盈亏 <span :class="direction(q.data.value.holding?.pnl_ratio)">{{pct(q.data.value.holding?.pnl_ratio)}}</span> · 未录入不估算</small></article></div>
  <details class="detail-meta-toggle">
    <summary class="meta-toggle-summary">
      <span>ℹ️ 数据溯源与计算口径</span>
      <small class="muted">（点击展开 13 项快照元数据）</small>
    </summary>
    <p class="small-note" data-testid="detail-freshness">决策快照 {{stamp(q.data.value.decision_time)}} · 报价源时间 {{q.data.value.quote.source_time??'未知'}} · 抓取 {{q.data.value.quote.fetched_at??'未知'}} · 指标截至 {{q.data.value.indicator_as_of??'未知'}} · 快照 {{q.data.value.snapshot_id??'未生成'}} · 详情读取 {{q.data.value.read_as_of??'未知'}} · K线源日期 {{chart.data.value?.source_as_of??'未知'}} · K线读取 {{chart.data.value?.as_of??'未知'}} · 计算完成 {{chart.data.value?.computed_at??'未知'}} · 显示口径 {{chart.data.value?.display_price_basis??'未知'}} · 研究口径 {{chart.data.value?.research_price_basis??'未知'}} · 指标口径 {{chart.data.value?.indicator_basis??'未知'}} · 输入 {{chart.data.value?.input_hash??'未知'}} · 序列 {{chart.data.value?.series_id??'未知'}}</p>
  </details>
  <section v-if="decisionExplanation" class="card" data-testid="decision-explanation"><div class="card-header"><h2>研究决策说明</h2></div><div class="card-body"><p><strong>当前结论：</strong>{{decisionExplanation.conclusion??'研究决策未生成'}}</p><p><strong>依据：</strong>{{decisionExplanation.primary_basis??reasonLabel(q.data.value.availability?.decision?.reason_code)}}</p><p><strong>与上次：</strong>{{decisionDeltaText()}}</p><p><strong>数据限制：</strong>{{evidenceCaveatText()}}</p><small>计算截止 {{stamp(decisionExplanation.computed_at)}} · actionable=false</small></div></section>
  <AvailabilityMatrix :availability="q.data.value.availability" />
  <div v-if="q.data.value.history_issue" class="notice warning-notice" role="status">历史资格阻断：{{q.data.value.history_issue}}。原始 K 线未改写。</div>
<div v-if="['stale','degraded','unverified','historical_close'].includes(String(q.data.value.quote.status))" class="notice" role="status">报价状态 {{q.data.value.quote.status}}，不是实时可操作行情。</div>
<div v-if="q.data.value.availability?.history?.status==='unavailable'" class="notice" role="status">{{reasonLabel(q.data.value.availability.history.reason_code)}}</div>
<div v-if="q.data.value.availability?.forecasts?.status==='unavailable'" class="notice" role="status">{{reasonLabel(q.data.value.availability.forecasts.reason_code)}}</div>
<div class="section-tabs" aria-label="详情内容分栏">
  <button :class="{active:tab==='chart'}" @click="tab='chart'">📈 技术图表与指标</button>
  <button :class="{active:tab==='forecast'}" @click="tab='forecast'">🎯 未来情景预测</button>
  <button :class="{active:tab==='ai'}" @click="tab='ai'">🤖 AI 研究与证据</button>
</div>
<template v-if="tab==='chart'">
  <div class="card"><div class="card-header"><div><h2>K 线与技术指标</h2><p>默认显示当前图表口径的最近支撑线和压力线，价位可能早于最后报价。</p></div></div><HistoryLoader :code="code" :read-only="q.data.value.research_source==='local_bundle'" @updated="q.reload();chart.reload()"/><div v-if="!chart.data.value?.available" class="toolbar" aria-label="切换K线周期"><button class="button" v-for="p in chartPeriods" :key="p.id" @click="interval=p.id">{{p.name}}</button></div><PageState :loading="chart.loading.value" :error="chart.error.value" :empty="!chart.data.value?.available" title="该周期暂无合格数据" :description="chart.data.value?.reason??'日线不会冒充分钟线；请检查数据同步状态。'" @retry="chart.reload"><EtfChart v-if="chart.data.value?.available" :key="code + ':' + interval" :data="chart.data.value" focus-nearest-levels @basis="chartBasis=$event" :cost="q.data.value.holding?.cost_price" :trade-structure="q.data.value.decision?.structure_v1 ?? null" :board-reference="boardReference" :allow-minutes="q.data.value.research_source!=='local_bundle'" @period="interval=$event"/></PageState></div>
  <div v-if="chart.data.value?.core_snapshot_match===false||chart.data.value?.history_truncated" class="notice warning-notice">图表历史与最新指标快照未完全对齐或历史已截断，请核对数据版本；不能把它当作决策快照的精确历史回放。</div>
  <div v-if="chart.data.value?.history_issue||chart.data.value?.qualification==='mock'" class="notice warning-notice">{{chart.data.value?.history_issue?`价格连续性/单位问题：${chart.data.value.history_issue}`:'图表来源为 Mock'}}。未用于操作级信号。</div><div v-if="chart.data.value?.indicator_note" class="notice" role="status">{{chart.data.value.indicator_note}}</div><div v-if="q.data.value.holding&&!chart.data.value?.cost_overlay_allowed" class="notice">当前价格基准不允许直接叠加持仓成本线，避免复权口径混淆。</div>
  <div class="card"><div class="card-header"><div><h2>指标快照数值</h2><p>{{q.data.value.indicator_version}} · {{q.data.value.indicator_as_of}} · 不由 AI 计算</p></div></div><div class="card-body"><IndicatorReadings :readings="chart.data.value?.studies?.readings??[]"/></div></div>
</template>
<template v-else-if="tab==='forecast'">
  <div class="card"><div class="card-header"><div><h2>未来研究情景</h2><p>预测与真实 K 线分离；区间不代表承诺，历史频率不等于校准概率。</p></div></div><div class="card-body"><template v-if="q.data.value.research_source === 'local_bundle'">
    <p class="small-note">本地计算，同一批次内的研究结果。各期限的样本分别核验。</p>
    <ForecastCards :forecasts="q.data.value.forecasts ?? {}"/>
  </template>
  <OutlookPanel v-else :code="code" :forecasts="q.data.value.forecasts"/></div></div>
</template>
<ResearchPanel v-else :code="code"/></template></PageState></template>
<style scoped>
.detail-result-cards { margin: 18px 0; }
.detail-result-cards .stat-card { border-radius: 12px; }
.detail-result-cards .value { font-variant-numeric: tabular-nums; }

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
  display: flex;
  align-items: center;
  gap: 8px;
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
