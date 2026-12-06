<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import {withGeneration} from '../lib/generation'
import { num, pct, record, stamp, grades } from '../lib/format'
import { decisionRows, historicalClose, explainStatus, shortStatus, resultGrade, sectorTimingDigest } from '../lib/decisionSummary'
import DeferredContent from './DeferredContent.vue'
const props=defineProps<{board:Record<string,unknown>|null;filter:string;outcome?:string|null;horizon:number;eager?:boolean}>()
const emit=defineEmits<{controls:[value:{filter:string;horizon:number}]}>()
const rows=computed(()=>decisionRows(props.board,props.filter)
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
function forecast(row:Record<string,unknown>){return record(record(row.forecasts)[String(props.horizon)])}
function filterInput(event:Event){emit('controls',{filter:(event.target as HTMLInputElement).value.slice(0,128),horizon:props.horizon})}
function horizonInput(event:Event){emit('controls',{filter:props.filter,horizon:Number((event.target as HTMLSelectElement).value)})}
</script>
<template>
  <section ref="root" class="mobile-decision-board" data-testid="mobile-decision-board" aria-label="ETF 决策快照窄屏摘要">
    <p class="small-note">与完整指标表使用同一快照；点标的查看完整指标。研究状态不是交易授权。</p>
    <div class="mobile-decision-controls">
      <label>筛选决策标的<input :value="filter" maxlength="128" aria-label="筛选决策标的" placeholder="代码、名称或分级" @input="filterInput"/></label>
      <label>研究期限<select :value="horizon" aria-label="研究期限" @change="horizonInput"><option v-for="h in (board?.read_model_version==='local-display-v2'?[1,3,7,20,60]:[1,3,7,20,60])" :key="h" :value="h">{{h}} 个交易日</option></select></label>
    </div>
    <p v-if="board" class="small-note" role="status">{{rows.length}} 只标的<span v-if="outcome"> · {{outcome}}</span><span v-if="board.is_stale"> · 仅供回看</span></p>
    <p v-if="sectorTiming.available" class="small-note" data-testid="sector-timing-strip" role="status">
      板块观察（研究向）· {{ sectorTiming.headline }}
      <span v-if="sectorTiming.calibrationStatus"> · {{ sectorTiming.calibrationStatus }}</span>
    </p>
    <p v-if="!board" role="status">等待决策快照。</p><p v-else-if="!rows.length" role="status">没有匹配标的。</p>
    <section v-for="group in groups" :key="group.grade" class="mobile-decision-group">
      <h3>{{group.grade}} <small>本页 {{group.rows.length}} 个</small></h3>
      <DeferredContent as="article" v-for="row in group.rows" :key="String(row.ts_code)" :eager="eager" class="mobile-decision-row" data-testid="mobile-decision-row">
        <template #preview><RouterLink :to="withGeneration(`/etf/${row.ts_code}`,board?.generation as string|number|undefined)" class="mobile-instrument"><strong>{{row.name}}</strong><span class="mono">{{row.ts_code}}</span><span>查看完整指标 →</span></RouterLink></template>
        <p class="mobile-reason">{{ row.grade_reason === 'selected_horizon_grade_not_published' ? '所选期限的分级未发布' : row.grade_reason || '原因待核验' }}</p>
        <p class="small-note">{{shortStatus(row)}}</p>
        <div class="mobile-price-pair"><div><small>历史收盘 · {{historicalClose(row).date??'日期未知'}}</small><strong>{{num(historicalClose(row).price,3)}}</strong></div><div><small>涨跌幅 · {{record(row.returns).as_of_date??'日期待核验'}}</small><strong>{{pct(record(row.returns).today)}}</strong></div></div>
        <p class="small-note">支撑带 {{num(record(record(row.entry_exit_ref).support_zone).low,3)}}–{{num(record(record(row.entry_exit_ref).support_zone).high,3)}} · 压力带 {{num(record(record(row.entry_exit_ref).resistance_zone).low,3)}}–{{num(record(record(row.entry_exit_ref).resistance_zone).high,3)}} · {{record(row.theme_relative_strength).label??'主题相对强弱不足'}}</p>
        <details class="mobile-metrics"><summary>指标与 {{horizon}} 日研究</summary><div class="mobile-price-pair">
          <div><small>MACD DIF / DEA</small><span>{{num(record(row.macd).dif,4)}} / {{num(record(row.macd).dea,4)}}</span></div>
          <div><small>KDJ J / RSI</small><span>{{num(record(row.kdj).j)}} / {{num(record(row.rsi).value)}}</span></div>
          <div><small>均线状态</small><span>{{record(row.ma).label??'未知'}}</span></div><div><small>量能状态</small><span>{{record(row.volume).label??'未知'}}</span></div>
        </div><p>研究收益 {{pct(forecast(row).expected_return)}} · {{forecast(row).calibration_status??'not_calibrated'}}<br/><small>基准 {{forecast(row).as_of_date??'未知'}}；未校准结果不作为操作指令。盘中观察不能冒充已校准 EOD 预测。</small></p>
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
  <details class="decision-reason-list">
    <summary>查看数据详情</summary>
    <p class="small-note">当前筛选下 {{ rows.length }} 只标的数据状态及原因。</p>
    <p v-for="row in rows" :key="String(row.ts_code)"><RouterLink :to="withGeneration(`/etf/${row.ts_code}`,board?.generation as string|number|undefined)">{{row.name}} · {{row.ts_code}}</RouterLink><span>{{explainStatus(row)}}</span></p>
  </details>
</template>
