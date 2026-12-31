<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import {withGeneration} from '../lib/generation'
import { num, pct, record, stamp, grades, returnLabel } from '../lib/format'
import { decisionRows, historicalClose, explainStatus, shortStatus, resultGrade, sectorTimingDigest } from '../lib/decisionSummary'
import DeferredContent from './DeferredContent.vue'
import SampleFrequency from './SampleFrequency.vue'
import type {Forecast} from '../lib/types'
import {forecastUsable, direction} from '../lib/format'
const props=defineProps<{board:Record<string,unknown>|null;filter:string;outcome?:string|null;horizon:number;eager?:boolean;items?:Record<string,unknown>[];favoritesOnly?:boolean}>()
const emit=defineEmits<{controls:[value:{filter:string;horizon:number}];reset:[]}>()
const rows=computed(()=>props.items ?? decisionRows(props.board,props.filter)
  .filter(row=>props.outcome == null || resultGrade(row) === props.outcome))
const page=ref(0), pageSize=6, root=ref<HTMLElement|null>(null)
const sectorTiming=computed(()=>sectorTimingDigest(props.board))
const groupNames=computed(()=>[...new Set([...grades,'数据异常',...rows.value.map(row=>String(row.grade??'未知分级'))])])
const ordered=computed(()=>groupNames.value.flatMap(grade=>rows.value.filter(r=>String(r.grade??'未知分级')===grade)))
const pageCount=computed(()=>Math.max(1,Math.ceil(ordered.value.length/pageSize)))
const visibleRows=computed(()=>ordered.value.slice(page.value*pageSize,(page.value+1)*pageSize))
const groups=computed(()=>groupNames.value.map(grade=>({grade,rows:visibleRows.value.filter(r=>String(r.grade??'未知分级')===grade)})).filter(g=>g.rows.length))
watch(()=>props.board,async()=>{
  const active=document.activeElement
  if (!(active instanceof HTMLElement) || !root.value?.contains(active) || !active.closest('.mobile-decision-row')) return
  await nextTick()
  if (!active.isConnected && document.activeElement === document.body) {
    root.value?.querySelector<HTMLInputElement>('input[aria-label="筛选决策标的"]')?.focus({preventScroll:true})
  }
})
watch([()=>props.filter,()=>props.outcome,()=>props.horizon,()=>props.board?.generation??props.board?.snapshot_id],()=>{page.value=0})
watch(pageCount,count=>{page.value=Math.min(page.value,count-1)})
async function selectPage(value:number){
  page.value=Math.max(0,Math.min(pageCount.value-1,value))
  await nextTick()
  root.value?.querySelector<HTMLElement>('.mobile-instrument')?.focus()
}
function forecast(row:Record<string,unknown>):Forecast{return record(record(row.forecasts)[String(props.horizon)])}
function filterInput(event:Event){emit('controls',{filter:(event.target as HTMLInputElement).value.slice(0,128),horizon:props.horizon})}
function horizonInput(event:Event){emit('controls',{filter:props.filter,horizon:Number((event.target as HTMLSelectElement).value)})}
</script>
<template>
  <section ref="root" class="mobile-decision-board" data-testid="mobile-decision-board" aria-label="ETF 决策快照窄屏摘要">
      <div class="mobile-decision-controls">
    <label>
      <input :value="filter" maxlength="128" aria-label="筛选决策标的" placeholder="代码、名称或分级" @input="filterInput"/>
    </label>
    <label>
      <select :value="horizon" aria-label="研究期限" @change="horizonInput">
        <option v-for="h in [1,3,7,20,60]" :key="h" :value="h">{{ h === 60 ? '60 日 · 约三个月' : h + ' 个交易日' }}</option>
      </select>
    </label>
  </div>
  <p v-if="board && (filter || outcome || favoritesOnly || board.is_stale)" class="small-note mobile-count" role="status">
    {{rows.length}} 只标的<span v-if="outcome"> · {{outcome}}</span>
    <span v-if="board.is_stale"> · 仅供回看</span>
    <button v-if="filter || outcome || favoritesOnly" type="button" class="text-button" @click="emit('reset')">清除筛选</button>
    <span v-if="favoritesOnly"> · 只看自选</span>
  </p>
  <p v-if="!board" role="status">等待决策快照。</p><p v-else-if="!rows.length" role="status">没有匹配标的。</p>
    <section v-for="group in groups" :key="group.grade" class="mobile-decision-group">
      <h3>{{ group.rows.every(row => row.grade_reason === 'selected_horizon_grade_not_published') ? '分级未发布' : group.grade }} <small>本页 {{group.rows.length}}</small></h3>
      <DeferredContent as="article" v-for="row in group.rows" :key="String(row.ts_code)" :eager="eager" class="mobile-decision-row" data-testid="mobile-decision-row">
        <template #preview><RouterLink :to="withGeneration(`/etf/${row.ts_code}`,board?.generation as string|number|undefined)" class="mobile-instrument"><strong>{{row.name}}</strong><span class="mono">{{row.ts_code}}</span><span class="mobile-link-hint" aria-hidden="true">›</span></RouterLink></template>
        <div class="rationale"><p class="mobile-reason">{{ row.grade_reason === 'selected_horizon_grade_not_published' ? '所选期限的分级未发布' : row.grade_reason || '原因待核验' }}</p>
        <p class="small-note row-health">{{shortStatus(row)}}</p></div>
        <div class="mobile-price-pair"><div><small>历史收盘 · {{historicalClose(row).date??'日期未知'}}</small><strong>{{num(historicalClose(row).price,3)}}</strong></div><div><small>{{ returnLabel(row.returns) }} · {{record(row.returns).as_of_date??'日期待核验'}}</small><strong :class="direction(record(row.returns).today)">{{pct(record(row.returns).today)}}</strong></div></div>
        <p class="small-note">支撑带 {{num(record(record(row.entry_exit_ref).support_zone).low,3)}}–{{num(record(record(row.entry_exit_ref).support_zone).high,3)}} · 压力带 {{num(record(record(row.entry_exit_ref).resistance_zone).low,3)}}–{{num(record(record(row.entry_exit_ref).resistance_zone).high,3)}} · {{record(row.theme_relative_strength).label??'主题相对强弱不足'}}</p>
        <div class="mobile-study">
  <small>{{ horizon }} 日历史上涨频率 · 相似样本，未校准</small>
  <SampleFrequency :value="forecast(row)"/>
</div>
<details class="mobile-metrics"><summary>指标与 {{horizon}} 日研究</summary><div class="mobile-price-pair">
          <div><small>MACD DIF / DEA</small><span>{{num(record(row.macd).dif,4)}} / {{num(record(row.macd).dea,4)}}</span></div>
          <div><small>KDJ J / RSI</small><span>{{num(record(row.kdj).j)}} / {{num(record(row.rsi).value)}}</span></div>
          <div><small>均线状态</small><span>{{record(row.ma).label??'未知'}}</span></div><div><small>量能状态</small><span>{{record(row.volume).label??'未知'}}</span></div>
        </div><p>研究收益 {{pct(forecastUsable(forecast(row)) ? forecast(row).expected_return : null)}} · {{forecast(row).calibration_status??'not_calibrated'}}<br/><small>基准 {{forecast(row).as_of_date??'未知'}}；未校准结果不作为操作指令。盘中观察不能冒充已校准 EOD 预测。</small></p>
          <p>{{explainStatus(row)}}</p>
          <small>源时间 {{stamp(record(row.quote).source_time)}} · {{record(row.quote).timestamp_verified===true?'源时间已核验':'源时间未核验'}}</small>
        </details>
      </DeferredContent>
    </section>
    <nav v-if="pageCount>1" class="mobile-decision-pagination" aria-label="决策标的分页">
      <button type="button" class="button" :disabled="page===0" @click="selectPage(page-1)">上一页决策标的</button>
      <span role="status" aria-live="polite">第 {{page+1}} / {{pageCount}} 页 · 共 {{rows.length}} 个标的</span>
      <button type="button" class="button" :disabled="page===pageCount-1" @click="selectPage(page+1)">下一页决策标的</button>
    </nav>
  </section>
  <details v-if="sectorTiming.available" class="decision-reason-list">
  <summary>板块观察 · 仅供研究</summary>
  <p data-testid="sector-timing-strip" role="status">{{ sectorTiming.headline }}</p>
</details>
<details class="decision-reason-list">
    <summary>核对数据状态与原因</summary>
    <p class="small-note">当前筛选下 {{ rows.length }} 只标的数据状态及原因。</p>
    <p v-for="row in rows" :key="String(row.ts_code)"><RouterLink :to="withGeneration(`/etf/${row.ts_code}`,board?.generation as string|number|undefined)">{{row.name}} · {{row.ts_code}}</RouterLink><span>{{explainStatus(row)}}</span></p>
  </details>
</template>

<style scoped>
.mobile-decision-board { padding:10px var(--research-inset) 0 }
.mobile-decision-controls { grid-template-columns:minmax(0,1fr) minmax(124px, 40%); gap:10px }
.mobile-decision-controls label { font-size:12px; min-width:0 }
.mobile-decision-controls select,.mobile-decision-controls input { font-size:13px; padding-inline:9px; min-width:0 }
.mobile-count { display:flex; flex-wrap:wrap; gap:4px; align-items:center; margin:7px 0 }
.mobile-count button { margin-left:auto; min-height:40px }
.mobile-decision-group h3 { margin:12px 0 6px; font-size:14px }
.mobile-decision-row { padding:12px; margin-bottom:10px; background:var(--card); border-radius:8px }
.mobile-instrument { display:grid; grid-template-columns:minmax(0,1fr) auto; align-items:center; gap:3px 8px; min-height:44px }
.mobile-instrument strong { font-size:16px; color:var(--text); overflow-wrap:anywhere }
.mobile-instrument .mono { grid-column:1; font-size:12px; color:var(--muted) }
.mobile-instrument .mobile-link-hint { grid-area:1 / 2 / 3; color:var(--muted); font:24px/1 system-ui }
.rationale { display:flex; align-items:baseline; justify-content:space-between; gap:3px 10px; flex-wrap:wrap; margin-block:5px }
.mobile-reason { margin:0; font-size:12px; color:var(--text); line-height:1.5 }
.rationale .row-health { margin:0; font-size:11px }
.mobile-decision-row > .mobile-price-pair { margin:8px 0 4px }
.mobile-decision-row > .mobile-price-pair strong { font:600 23px/1.4 var(--stats-font, system-ui); font-variant-numeric:tabular-nums }
.mobile-decision-board { padding-block:0 12px }
.mobile-decision-controls input, .mobile-decision-controls select { height:auto; min-height:44px }
.mobile-price-pair { gap:10px }
.mobile-price-pair > div { display:flex; flex-direction:column; justify-content:space-between }
@supports (grid-template-rows:subgrid) {
  .mobile-price-pair > div { display:grid; grid-row:span 2; grid-template-rows:subgrid; row-gap:0; align-items:start }
}
.mobile-decision-row p.small-note { margin:3px 0 8px }
.mobile-study { border-block:1px solid var(--border); padding:8px 0 }
.mobile-study > small { display:block; font-size:11px; color:var(--muted); margin-bottom:2px }
.mobile-metrics summary { display:list-item; padding-top:13px }
</style>
