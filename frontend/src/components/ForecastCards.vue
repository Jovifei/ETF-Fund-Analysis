<script setup lang="ts">
import { computed } from 'vue'
import { num, pct, frequency, forecastLabel, forecastEvidence, forecastUsable, direction } from '../lib/format'
import type { Forecast } from '../lib/types'

const props = defineProps<{ forecasts: Record<string, Forecast> }>()
const horizons = [
  [1, '明日'], [3, '3日'], [7, '7日'], [20, '一个月'], [60, '3个月'],
] as const
const cards = computed(() => horizons.map(([days, name]) => {
  const value = props.forecasts[days]
  return { days, name, value, ready: forecastUsable(value), evidence: forecastEvidence(value) }
}))
</script>

<template>
  <div class="forecast-report">
    <div class="forecast-grid">
      <article v-for="{ days, name, value, ready, evidence } in cards" :key="days"
        class="forecast-card" :class="{ missing: !ready }">
        <h3>{{ name }} <span>{{ days }} 个交易日</span></h3>
        <template v-if="ready">
          <strong :class="direction(value?.expected_return)">{{ pct(value?.expected_return) }}</strong>
          <p>历史样本平均收益</p>
          <p class="rate">{{ forecastLabel(value) }} {{ frequency(value) }}</p>
          <p v-if="value?.q10 != null && value?.q90 != null">
            历史收益区间<br>{{ pct(value.q10) }} ～ {{ pct(value.q90) }}
          </p>
        </template>
        <strong v-else>当前未提供</strong>
        <p v-if="evidence" class="evidence">{{ evidence }}</p>
        <div class="provenance">
          <span>样本 {{ num(value?.sample_count, 0) }}</span>
          <span>基准 {{ value?.as_of_date ?? '尚未计算' }}</span>
        </div>
        <details v-if="value?.model_version || value?.explanation">
          <summary>模型与说明</summary>
          <p v-if="value.model_version">{{ value.model_version }}</p>
          <p v-if="value.explanation">{{ value.explanation }}</p>
        </details>
      </article>
    </div>
    <p class="small-note">各期限分别计算，3个月约 60 个交易日。收益和上涨频率按相似度加权。上涨指期末收盘高于起点。频率未经校准，历史表现不保证未来收益。</p>
  </div>
</template>

<style scoped>
.forecast-report { container-type: inline-size; margin-top: 12px }
.forecast-grid { grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px }
.forecast-card { display: flex; flex-direction: column; padding: 14px; min-width: 0; overflow-wrap: anywhere }
.forecast-card h3, .provenance { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 2px 8px }
.forecast-card h3 { font-size: 15px; margin: 0 }
.forecast-card h3 span, .provenance, .forecast-card details { font-size: 12px; font-weight: 400; color: var(--muted) }
.forecast-card strong { margin-bottom: 2px; font-variant-numeric: tabular-nums }
.forecast-card p { margin: 0 0 6px; font-size: 12px; line-height: 1.55 }
.forecast-card p.rate { color: inherit; font-variant-numeric: tabular-nums }
.forecast-card.missing { border-style: solid }
.forecast-card.missing .evidence { color: inherit; font-size: 13px; margin-block: 6px 12px }
.provenance { margin-top: auto; border-top: 1px solid #5b4b70; padding-top: 8px; line-height: 1.6 }
.forecast-card summary { cursor: pointer; padding: 7px 0; color: var(--forecast) }
.forecast-card summary:focus-visible { outline: 2px solid currentColor; outline-offset: 2px }
.forecast-report > .small-note { margin-top: 10px; line-height: 1.6 }
@container (max-width: 970px) {
  .forecast-grid { grid-template-columns: repeat(6, minmax(0, 1fr)) }
  .forecast-card { grid-column: span 2 }
  .forecast-card:nth-last-child(-n+2) { grid-column: span 3 }
}
@container (max-width: 620px) {
  .forecast-grid { grid-template-columns: repeat(2, minmax(0, 1fr)) }
  .forecast-grid .forecast-card { grid-column: span 1; padding: 12px }
  .forecast-grid .forecast-card:last-child { grid-column: 1 / -1 }
}
@container (max-width: 300px) {
  .forecast-grid { grid-template-columns: minmax(0, 1fr) }
}
</style>
