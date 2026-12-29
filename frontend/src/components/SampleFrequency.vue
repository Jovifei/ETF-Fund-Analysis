<script setup lang="ts">
import { computed } from 'vue'
import type { Forecast } from '../lib/types'
import { forecastEvidence, forecastUsable, frequency } from '../lib/format'

import { availabilityReason } from '../lib/availability'

const props = defineProps<{ value?: Forecast }>()
const ready = computed(() => forecastUsable(props.value))
const evidence = computed(() => {
  const reason = props.value?.unavailable_reason
  return reason === 'forecast_values_unavailable' || reason === 'forecast_feature_shortage'
    ? availabilityReason(reason) : forecastEvidence(props.value)
})
</script>

<template>
  <span class="study-frequency">
    <strong v-if="ready">{{ frequency(value) }}</strong>
    <strong v-else class="missing">暂无频率</strong>
    <small v-if="evidence">{{ evidence }}</small>
  </span>
</template>

<style scoped>
.study-frequency { display:flex; align-items:baseline; flex-wrap:wrap; gap:2px 8px; line-height:1.5; white-space:normal }
.study-frequency strong { color:var(--forecast); font-size:15px; font-weight:650; font-variant-numeric:tabular-nums }
.study-frequency .missing { font-size:12px; font-weight:500; color:var(--muted) }
.study-frequency small { color:var(--muted); font-size:11px; overflow-wrap:anywhere }
</style>
