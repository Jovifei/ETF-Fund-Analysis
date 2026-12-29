<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { direction, numeric, observedBy, pct, record } from '../lib/format'

const props = defineProps<{ rows: Record<string, unknown>[]; generatedAt: unknown }>()

// One column per observed instrument. The order is by change, never by time.
const snapshot = computed(() => {
  const codes = new Set<string>()
  const values: { name: string; change: number }[] = []
  let date = '', basis = ''
  for (const row of props.rows) {
    if (typeof row.ts_code !== 'string' || !row.ts_code.trim() || codes.has(row.ts_code.trim())) return null
    codes.add(row.ts_code.trim())
    const data = record(row.returns)
    const change = numeric(data.today)
    if (change == null || data.unit !== 'decimal_ratio' || change < -1 || !Number.isFinite(change * 100)) continue
    if (data.basis !== 'dated_quote_observation' && data.basis !== 'confirmed_daily_close') continue
    const day = data.as_of_date
    if (!observedBy(day, props.generatedAt) || day !== data.target_trade_date) continue
    if ((date && date !== day) || (basis && basis !== data.basis)) return null
    date = day
    basis = data.basis
    const name = typeof row.name === 'string' && row.name.trim() ? row.name : row.ts_code
    const duplicate = props.rows.some(other => other !== row && other.name === name)
    values.push({ name: duplicate ? name + ' ' + row.ts_code : name, change })
  }
  if (!values.length) return null
  values.sort((a, b) => b.change - a.change)
  const high = values[0].change, low = values[values.length - 1].change
  const scale = Math.max(Math.abs(high), Math.abs(low)) || 1
  const up = values.filter(v => v.change > 0).length
  const down = values.filter(v => v.change < 0).length
  const flat = values.length - up - down
  const missing = props.rows.length - values.length
  const kind = basis === 'confirmed_daily_close' ? '收盘' : '报价'
  const marks = values.map(v => ({
    change: v.change, text: v.name + ' ' + pct(v.change), height: Math.abs(v.change) / scale * 38,
  }))
  const single = marks.length === 1 ? marks[0].text : ''
  return {
    kind, marks, date, up, down, flat, high, low, missing,
    label: `${date} ETF ${kind}涨跌分布。上涨 ${up}，平盘 ${flat}，下跌 ${down}，缺 ${missing}。按涨跌幅从高到低排列，最高 ${pct(high)}，最低 ${pct(low)}。${single}`,
  }
})
const index = ref(0)
const preview = ref<number | null>(null)
watch(snapshot, () => { index.value = 0; preview.value = null })
const cursor = computed(() => preview.value ?? index.value)
function inspect(event: PointerEvent) {
  if (!snapshot.value || event.buttons || event.pointerType !== 'mouse') return
  const n = snapshot.value.marks.length
  const width = (event.currentTarget as HTMLInputElement).clientWidth
  if (width) preview.value = Math.max(0, Math.min(n - 1, Math.floor(event.offsetX / width * n)))
}
</script>

<template>
  <div v-if="snapshot" class="moves" data-testid="fund-moves">
    <div class="move-heading">
      <strong>ETF 涨跌分布</strong>
      <time :datetime="snapshot.date">{{ snapshot.date }} · {{ snapshot.kind }}</time>
      <span v-if="snapshot.missing" class="missing">缺 {{ snapshot.missing }}</span>
    </div>
    <div class="tally">
      <span>上涨<b class="bull">{{ snapshot.up }}</b></span>
      <span>平盘<b>{{ snapshot.flat }}</b></span>
      <span>下跌<b class="bear">{{ snapshot.down }}</b></span>
    </div>
    <div class="strip">
      <div class="bars" :style="{ '--step': (100 / snapshot.marks.length) + '%' }">
        <div role="img" :aria-label="snapshot.label">
        <svg :viewBox="`0 0 ${snapshot.marks.length * 10} 82`" preserveAspectRatio="none" aria-hidden="true">
          <line x1="0" x2="100%" y1="41" y2="41" stroke="var(--border)" vector-effect="non-scaling-stroke" />
          <rect v-for="(mark, i) of snapshot.marks" :key="i" :x="i * 10 + 1.5" width="7" rx="1.5"
            :y="mark.change > 0 ? 41 - mark.height : mark.change === 0 ? 40 : 41"
            :height="mark.change === 0 ? 2 : mark.height" :class="direction(mark.change)" fill="currentColor" data-move>
            <title>{{ mark.text }}</title>
          </rect>
        </svg>
        </div>
        <template v-if="snapshot.marks.length > 1">
          <input type="range" min="0" :max="snapshot.marks.length - 1" step="1" v-model.number="index"
            :aria-label="'按涨跌幅浏览' + snapshot.kind" :aria-valuetext="snapshot.marks[index].text"
            @keydown="preview = null" @pointerdown="preview = null"
            @pointermove="inspect" @pointerleave="preview = null"/>
          <div class="probe" :class="{ hover: preview !== null }" aria-hidden="true">
            <i :style="{ left: ((cursor + .5) * 100 / snapshot.marks.length) + '%' }"/>
            <span :class="{ opposite: cursor >= snapshot.marks.length / 2 }">{{ snapshot.marks[cursor].text }}</span>
          </div>
        </template>
      </div>
      <div class="extrema">
        <span :class="direction(snapshot.high)">{{ pct(snapshot.high) }}</span>
        <span :class="direction(snapshot.low)">{{ pct(snapshot.low) }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.moves {
  display:grid; grid-template-columns:minmax(128px, 40%) minmax(0, 1fr); gap:5px 12px;
  padding:12px 0 12px var(--research-inset); align-items:center;
  font-variant-numeric:tabular-nums; color:var(--muted); font-size:12px;
}
.move-heading { grid-column:1 / -1; display:flex; flex-wrap:wrap; gap:4px 12px; align-items:baseline }
.move-heading strong { color:var(--text); font-size:14px; font-weight:600 }
.missing { color:var(--warn) }
.tally { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:8px }
.tally b { display:block; color:var(--text); font:600 26px/1.12 var(--stats-font, system-ui); margin-top:3px; letter-spacing:-.03em }
.tally .bull, rect.bull { color:var(--bull) }
.tally .bear, rect.bear { color:var(--bear) }
.strip { grid-column:2; grid-row:2; display:grid; grid-template-columns:1fr auto; gap:8px; align-items:stretch; min-width:0 }
.bars { position:relative; min-width:0 }
.bars:focus-within { outline:2px solid var(--accent); outline-offset:3px; border-radius:4px }
input, .probe { position:absolute; inset:0; width:100%; height:100%; padding:0; margin:0 }
input { appearance:none; opacity:0; cursor:ew-resize; touch-action:pan-y }
input::-webkit-slider-thumb { appearance:none; width:var(--step); height:100% }
input::-moz-range-thumb { width:var(--step); height:100%; border:0 }
.probe { display:none; pointer-events:none }
.bars:focus-within .probe, .probe.hover { display:block }
.probe i { position:absolute; inset-block:0; border-left:1px dashed var(--text) }
.probe span { position:absolute; right:0; top:0; max-width:100%; line-height:1.4; background:var(--bg);
  color:var(--text); padding:3px 6px; border-radius:6px; overflow-wrap:anywhere; font-weight:600 }
.probe .opposite { inset:auto auto 0 0 }
svg { display:block; width:100%; height:48px; min-width:0 }
@container distribution (max-width:900px) {
  .strip { display:block }
  .strip .extrema { display:none }
  .tally { gap:5px }
  .tally b { font-size:23px }
}
.extrema { display:flex; font-size:11px; flex-direction:column; justify-content:space-between; text-align:right; font-weight:600 }
@media (max-width: 680px) {
  .moves { grid-template-columns:minmax(0, 44%) minmax(0,1fr); padding:11px var(--research-inset) 4px }
  .move-heading { gap:5px 9px }
  .tally { gap:4px }
  .tally b { font-size:24px }
  .strip { display:block }
  .extrema { display:none }
}
</style>
