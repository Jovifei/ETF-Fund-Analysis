<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { isCalendarDay, num, observedBy } from '../lib/format'
import type { ChartData } from '../lib/types'

const props = defineProps<{ chart: ChartData; research?: boolean }>()
const fill = useId()
const cursor = ref<number | null>(null)
const series = computed(() => {
  const c = props.chart
  if (!observedBy(c.source_as_of, c.as_of) || /^mock$/i.test(c.qualification ?? '')) return null
  if (c.available !== true || c.interval !== '1d' || c.history_issue || c.adjust !== 'none'
    || c.display_price_basis !== 'source_adjustment:none') return null
  if (props.research && (!c.basis_transition || !c.research_price_basis_id
    || c.research_price_basis !== 'official_split_adjusted_price_research_not_total_return')) return null
  const source = props.research ? c.research_bars : c.bars
  if (!Array.isArray(source)) return null
  const bars = source.slice(-60)
  if (bars.length < 2 || bars.at(-1)?.date !== c.source_as_of) return null
  for (const [i, bar] of bars.entries()) {
    if (!bar || !isCalendarDay(bar.date) || (i && bar.date <= bars[i - 1].date)
      || !Number.isFinite(bar.close) || bar.close <= 0 || bar.is_partial
      || (bar.high != null && (!Number.isFinite(bar.high) || bar.close > bar.high))
      || (bar.low != null && (!Number.isFinite(bar.low) || bar.close < bar.low))
      || ('is_forecast' in bar && bar.is_forecast) || /^mock/i.test(bar.source ?? '')) return null
  }
  const prices = bars.map(d => d.close)
  const low = Math.min(...prices), high = Math.max(...prices)
  const points = bars.map((bar, i) => ({
    x: i / (bars.length - 1) * 100,
    y: high === low ? 50 : 6 + (high - bar.close) / (high - low) * 88,
    label: bar.date, price: num(bar.close, 3),
  }))
  const line = points.map(p => `${p.x},${p.y}`).join(' ')
  return { points, line, end: points.length - 1 }
})
watch(series, () => { cursor.value = null })
const selected = computed(() => series.value?.points[cursor.value ?? series.value.end])
</script>

<template>
  <figure v-if="series && selected" data-testid="close-history" class="history">
    <figcaption>
      <div class="caption">近 {{ series.points.length }} 日收盘 · {{ research ? '拆分调整' : '未复权' }}</div>
      <strong>{{ selected.price }}</strong>
      <time :datetime="selected.label">{{ selected.label }}</time>
    </figcaption>
    <div class="history-graph">
      <div class="trace">
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <defs><linearGradient :id="fill" x2="0" y2="1">
            <stop stop-color="currentColor" stop-opacity=".29"/>
            <stop offset="1" stop-color="currentColor" stop-opacity=".01"/>
          </linearGradient></defs>
          <polygon :points="`0,100 ${series.line} 100,100`" :fill="`url(#${fill})`"/>
          <polyline :points="series.line" fill="none" stroke="currentColor" stroke-width="2.5"
            vector-effect="non-scaling-stroke" stroke-linejoin="round" stroke-linecap="round"/>
        </svg>
        <i class="marker" :style="{ left: selected.x + '%' }" aria-hidden="true">
          <i :style="{ top: selected.y + '%' }"/>
        </i>
        <input type="range" min="0" :max="series.end" step="1" :value="cursor ?? series.end"
          :aria-label="research ? '按交易日浏览拆分调整收盘价' : '按交易日浏览未复权收盘价'" :aria-valuetext="selected.label + ' 收盘 ' + selected.price"
          @input="cursor = ($event.target as HTMLInputElement).valueAsNumber">
      </div>
      <div class="axis" aria-hidden="true">
        <span>{{ series.points[0].label.slice(5) }}</span>
        <span>{{ series.points[series.end].label.slice(5) }}</span>
      </div>
    </div>
  </figure>
</template>

<style scoped>
.history {
  margin:12px 0; padding:18px var(--research-inset); background:var(--card); border-radius:16px;
  display:grid; grid-template-columns:auto minmax(0, 1fr); align-items:center; gap:6%;
  font-size:12px; font-variant-numeric:tabular-nums; color:var(--muted);
}
figcaption { line-height:1.5 }
strong { display:block; color:var(--text); font:600 clamp(28px, 3vw, 42px)/1.2 var(--stats-font, system-ui); margin:4px 0; letter-spacing:-.025em }
.history-graph { min-width:0; margin-right:5px }
.trace { position:relative; height:100px; color:#6cabff }
svg { display:block; width:100%; height:100%; overflow:visible }
.marker { position:absolute; inset-block:0; border-left:1px dashed currentColor }
.marker i { position:absolute; left:-.5px; width:9px; height:9px; transform:translate(-50%,-50%); border-radius:50%; background:currentColor; box-shadow:0 0 0 4px #6cabff35 }
input { position:absolute; inset:0; width:100%; height:100%; margin:0; padding:0; cursor:ew-resize; opacity:0; touch-action:pan-y }
.trace:focus-within { outline:2px solid var(--accent); outline-offset:5px; border-radius:4px }
.axis { display:flex; justify-content:space-between; margin-top:8px; font-size:11px }
@media(max-width:680px) {
  .history { padding-block:12px; gap:16px; grid-template-columns:minmax(0, 37%) minmax(0, 1fr) }
  .caption { font-size:11px }
  strong { overflow-wrap:anywhere }
  .trace { height:68px }
}
</style>
