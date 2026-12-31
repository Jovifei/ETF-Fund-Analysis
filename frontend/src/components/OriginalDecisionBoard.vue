<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Star, Search, ChevronDown, ScanEye, TableProperties } from 'lucide-vue-next'
import { useQuery } from '../lib/query'
import { useFavorites } from '../stores/favorites'
import { errorText } from '../lib/api'
import { num, pct, direction, returnLabel, wyckoffLabel, dowLabel, atrRiskLabel, wyckoffDetail, dowDetail, atrDetail, record, numeric, forecastUsable } from '../lib/format'
import { decisionRows, historicalClose, explainStatus, shortStatus, publishedResultGrades, resultGrade } from '../lib/decisionSummary'
import DecisionSummary from './DecisionSummary.vue'
import FundMoves from './FundMoves.vue'
import SampleFrequency from './SampleFrequency.vue'
import type { Forecast } from '../lib/types'
import { withGeneration } from '../lib/generation'
import DeferredContent from './DeferredContent.vue'

const props = defineProps<{generation?: string|number|null; ready?: boolean; eager?: boolean; batchInHeading?: 'shown' | 'historical'}>()
const favorites = useFavorites(), favoriteError = ref('')
const router = useRouter(), frame = ref<HTMLIFrameElement | null>(null), height = ref(900)
const horizon = ref(1), filter = ref(''), revision = ref(0), ready = ref(false)
const showIframe = ref(false), selectedGrade = ref('all'), onlyFavorites = ref(false)
const selectedOutcome = ref<string | null>(null)
const detailed = ref(false)

function switchColumns() {
  detailed.value = !detailed.value
  if (!detailed.value) selectedGrade.value = 'all'
}
function switchLegacy() {
  showIframe.value = !showIframe.value
  detailed.value = false
  onlyFavorites.value = false
  selectAggregate('all')
}

// Query the horizon the user actually selected. The response carries decision_horizon
// (the batch's captured horizon) — when they differ, rows arrive with grade=数据异常
// and grade_reason=selected_horizon_grade_not_published; the UI explains that openly
// instead of silently substituting another horizon.
const q = useQuery<Record<string, unknown>>(() => props.ready === false ? null : withGeneration(`/api/decision-board?horizon=${horizon.value}&view=matrix`, props.generation))
// Every board view shares the overview's selected generation.
const displayed = computed(() => {
  const board = q.data.value
  if (props.generation == null) return board
  return board?.generation != null && String(board.generation) === String(props.generation) ? board : null
})
const horizonMismatch = computed(() => {
  const captured = displayed.value?.decision_horizon
  return typeof captured === 'number' && captured !== horizon.value
})
const resultRows = computed(() => !horizonMismatch.value ? decisionRows(displayed.value, '') : [])
const resultCounts = computed(() => {
  const counts = new Map(publishedResultGrades.map(grade => [grade, 0]))
  for (const row of resultRows.value) {
    const grade = resultGrade(row)
    counts.set(grade, (counts.get(grade) ?? 0) + 1)
  }
  return Array.from(counts, ([grade, count]) => ({ grade, count }))
})
const resultTradeDate = computed(() => {
  const date = displayed.value?.target_trade_date
  return typeof date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(date) ? date : '未知'
})
function selectOutcome(grade: string) {
  selectedOutcome.value = selectedOutcome.value === grade ? null : grade
  selectedGrade.value = 'all'
}
function selectAggregate(grade: string) {
  selectedOutcome.value = null
  selectedGrade.value = grade
}
function resetBoard() {
  filter.value = ''
  onlyFavorites.value = false
  selectAggregate('all')
  revision.value += 1
}
function zoneText(value: unknown) {
  const zone = record(value), low = numeric(zone.low), high = numeric(zone.high)
  return low == null || high == null ? '—' : `${num(low, 3)}–${num(high, 3)}`
}

const rows = computed(() => decisionRows(displayed.value, filter.value))

const gradeCounts = computed(() => {
  const all = decisionRows(displayed.value, '')
  const counts: Record<string, number> = { all: all.length, bull: 0, neutral: 0, bear: 0, invalid: 0 }
  for (const r of all) {
    const g = String(r.grade ?? '')
    if (['可加仓', '可入场'].includes(g)) counts.bull++
    else if (['中性观察', '可试探', '观望'].includes(g)) counts.neutral++
    else if (g === '减仓') counts.bear++
    else if (g === '数据异常') counts.invalid++
  }
  return counts
})

const filteredRows = computed(() => {
  let list = rows.value
  if (selectedOutcome.value !== null) list = list.filter(row => resultGrade(row) === selectedOutcome.value)
  if (onlyFavorites.value) {
    list = list.filter(r => !!favorites.entries[String(r.ts_code)])
  }
  if (selectedGrade.value === 'bull') {
    list = list.filter(r => ['可加仓', '可入场'].includes(String(r.grade ?? '')))
  } else if (selectedGrade.value === 'neutral') {
    list = list.filter(r => ['中性观察', '可试探', '观望'].includes(String(r.grade ?? '')))
  } else if (selectedGrade.value === 'bear') {
    list = list.filter(r => String(r.grade ?? '') === '减仓')
  } else if (selectedGrade.value === 'invalid') {
    list = list.filter(r => String(r.grade ?? '') === '数据异常')
  }
  return list
})

const focusRows = computed(() => horizonMismatch.value ? [] : filteredRows.value
  .filter(row => ['可加仓', '减仓'].includes(String(row.grade))))

const sharedFocusName = computed(() => {
  const [first, next] = focusRows.value
  return !!next && first.name === next.name
})

const focusPreview = computed(() => {
  const [first, next] = focusRows.value
  if (!first) return ''
  if (sharedFocusName.value) {
    const full = [first, next].map(row => String(row.ts_code))
    const short = full.map(code => code.split('.')[0])
    const codes = short[0] === short[1] ? full : short
    if (first.grade === next.grade) return first.grade + ' · ' + first.name + ' ' + codes.join(' / ')
    return first.name + ' · ' + [first, next].map((row, i) => row.grade + ' ' + codes[i]).join(' / ')
  }
  return focusRows.value.slice(0, 2).map(row => row.grade + ' · ' + row.name).join('　')
})

// Repeat row context only when it differs within the visible table.
const sharedReturnLabel = computed(() => {
  const labels = new Set(filteredRows.value.map(row => returnLabel(row.returns)))
  return labels.size === 1 ? [...labels][0] : null
})
const sharedCloseDate = computed(() => {
  const dates = filteredRows.value.map(row => historicalClose(row).date)
  return dates.length > 1 && dates[0] && dates.every(d => d === dates[0]) ? dates[0] : null
})
const allSectorsDeferred = computed(() => filteredRows.value.length > 1 && filteredRows.value.every(row => {
  const sector = record(row.sector)
  return sector.available === false && sector.reason_code === 'optional_not_refreshed'
}))
function sectorLabel(row: Record<string, unknown>) {
  const sector = record(row.sector)
  if (sector.available === false && sector.reason_code === 'optional_not_refreshed') return '板块未更新'
  return sector.label ?? row.theme_l1 ?? ''
}
function forecast(row: Record<string, unknown>): Forecast {
  return record(record(row.forecasts)[String(horizon.value)])
}
function sampleReturn(row: Record<string, unknown>) {
  const value = forecast(row)
  return forecastUsable(value) ? value.expected_return : null
}

function mobileControls(value: {filter: string; horizon: number}) {
  if (![1, 3, 7, 20, 60].includes(value.horizon)) return
  revision.value += 1; filter.value = value.filter.slice(0, 128); horizon.value = value.horizon
}

function toggleFav(code: string) {
  favoriteError.value = ''
  favorites.toggle(code).catch(e => { favoriteError.value = errorText(e) })
}

function navigateTo(code: string) {
  const board = displayed.value
  if (board) void router.push(withGeneration(`/etf/${code}`, board.generation as string|number|undefined))
}

function deliver() {
  if (ready.value) {
    frame.value?.contentWindow?.postMessage({
      type: 'etf-board:state',
      board: displayed.value,
      favorites: Object.keys(favorites.entries),
      favoriteBusy: Object.keys(favorites.busy).filter(code => favorites.busy[code]),
      revision: revision.value,
      horizon: horizon.value,
      filter: filter.value,
      error: q.error.value
    }, window.location.origin)
  }
}

function receive(event: MessageEvent) {
  if (event.origin !== window.location.origin || event.source !== frame.value?.contentWindow) return
  const value = event.data
  if (value?.type === 'etf-board:ready') { ready.value = true; deliver() }
  if (value?.type === 'etf-board:height' && Number.isFinite(value.height)) height.value = Math.max(240, Math.min(100000, value.height))
  if (value?.type === 'etf-board:controls' && [1, 3, 7, 20, 60].includes(value.horizon) && Number.isSafeInteger(value.revision) && value.revision >= revision.value) {
    revision.value = value.revision; horizon.value = value.horizon; filter.value = String(value.filter ?? '').slice(0, 128)
  }
  if (value?.type === 'etf-board:favorite' && typeof value.code === 'string' && /^\d{6}\.(SH|SZ|BJ)$/.test(value.code)) {
    favoriteError.value = ''; favorites.toggle(value.code).catch(e => { favoriteError.value = errorText(e) })
  }
  if (value?.type === 'etf-board:navigate' && typeof value.code === 'string' && /^\d{6}\.(SH|SZ|BJ)$/.test(value.code)) {
    navigateTo(value.code)
  }
}

watch([horizon, () => displayed.value?.generation], () => selectAggregate('all'))
watch([displayed, q.error, horizon, filter, revision, () => favorites.entries, () => favorites.busy], deliver)
onMounted(() => {
  window.addEventListener('message', receive)
  favorites.ensure().catch(e => { favoriteError.value = errorText(e) })
})
onBeforeUnmount(() => window.removeEventListener('message', receive))
defineExpose({
  layoutReady: computed(() => !q.loading.value),
  reload: () => q.reload(),
  refresh: () => q.refresh()
})
</script>
<template>
<section id="etf-decisions" class="card section original-board" aria-labelledby="decision-heading">
  <div v-if="!showIframe && displayed && resultRows.length" class="result-intro" data-testid="result-counts">
    <p v-if="!batchInHeading" class="result-stamp">交易日 {{ resultTradeDate }} · {{ resultRows.length }} 只标的<span v-if="displayed.is_stale"> · 仅供回看</span></p>
    <p v-else-if="displayed.is_stale && batchInHeading !== 'historical'" class="result-stamp late-history" role="status">该批次已过期，仅供回看</p>
    <FundMoves :rows="resultRows" :generated-at="displayed.generated_at"/>
    <div class="result-totals" role="group" aria-label="按研究结论筛选"
         :aria-describedby="batchInHeading ? 'overview-batch-summary' : undefined">
      <button v-for="{ grade, count } in resultCounts" :key="grade" :data-grade="grade" type="button"
        :aria-pressed="selectedOutcome === grade" :disabled="count === 0 && selectedOutcome !== grade"
        @click="selectOutcome(grade)">
        <span>{{ grade }} <strong>{{ count }}</strong></span>
      </button>
    </div>
  </div>
  <details v-if="!showIframe && focusRows.length" class="result-focus">
    <summary>
      <span class="focus-label"><ScanEye :size="16" aria-hidden="true"/>优先关注 {{ focusRows.length }}</span>
      <span class="focus-preview" :class="{ paired: sharedFocusName }" :title="focusPreview">{{ focusPreview }}</span>
      <ChevronDown :size="15" aria-hidden="true"/>
    </summary>
    <div class="result-focus-grid">
      <article v-for="row in focusRows.slice(0, 4)" :key="String(row.ts_code)" class="result-focus-card" data-testid="result-focus-card">
        <div class="focus-heading">
          <h3>{{ row.name }} <small>{{ row.ts_code }}</small></h3>
          <span class="grade" :data-grade="row.grade">{{ row.grade }}</span>
        </div>
        <div class="result-levels">
          <span>历史收盘 · {{ historicalClose(row).date ?? '日期未知' }}<strong>{{ num(historicalClose(row).price, 3) }}</strong></span>
          <span>研究支撑带<strong>{{ zoneText(record(row.entry_exit_ref).support_zone) }}</strong></span>
          <span>研究压力带<strong>{{ zoneText(record(row.entry_exit_ref).resistance_zone) }}</strong></span>
        </div>
        <p v-if="typeof row.grade_reason === 'string' && row.grade_reason">{{ row.grade_reason }}</p>
        <button type="button" class="text-button" data-testid="result-focus-link" @click="navigateTo(String(row.ts_code))">查看详情 →</button>
      </article>
    </div>
    <p v-if="focusRows.length > 4" class="small-note"><a href="#decision-heading">在基金列表中查看其余 {{ focusRows.length - 4 }} 只</a></p>
  </details>

  <div class="card-header board-heading">
    <h2 id="decision-heading">基金研判</h2>
    <div class="actions">
      <button v-if="!showIframe" type="button" class="button small mode-button" data-testid="indicator-mode"
        :aria-pressed="detailed" @click="switchColumns">
        <TableProperties :size="15" aria-hidden="true"/>{{ detailed ? '精简列表' : '完整指标' }}
      </button>
      <button type="button" class="text-button legacy-mode" :class="{ returning: showIframe }" @click="switchLegacy">
        {{ showIframe ? '切回原生表格' : '原版嵌入视图' }}
      </button>
    </div>
    <div v-if="!showIframe" class="board-filter-controls" :class="{ detailed }">
      <span class="list-size" role="status">{{ filteredRows.length }} 只<span v-if="selectedOutcome"> · {{ selectedOutcome }}</span></span>
      <button v-if="selectedOutcome || selectedGrade !== 'all' || filter || onlyFavorites" type="button" class="text-button clear-board" @click="resetBoard">清除筛选</button>
      <label class="board-search">
        <Search :size="13"/>
        <input v-model="filter" maxlength="128" placeholder="筛选基金、代码或行业" aria-label="搜索决策标的">
      </label>
      <label class="board-horizon">
        <span>研究期限</span>
        <select v-model.number="horizon" aria-label="研究期限">
          <option :value="1">1 日</option>
          <option :value="3">3 日</option>
          <option :value="7">7 日</option>
          <option :value="20">20 日</option>
          <option :value="60">60 日 · 约三个月</option>
        </select>
      </label>
      <button type="button" class="fav-toggle-btn" :class="{ active: onlyFavorites }" :aria-pressed="onlyFavorites" @click="onlyFavorites = !onlyFavorites">
        <Star :size="13"/>
        <span>{{ onlyFavorites ? '已选自选' : '只看自选' }}</span>
      </button>
    </div>
    <div class="grade-filter-group" v-show="detailed && !showIframe" role="group" aria-label="分级筛选">
      <button type="button" class="grade-pill" :class="{ active: selectedGrade === 'all' && selectedOutcome === null }" :aria-pressed="selectedGrade === 'all' && selectedOutcome === null" @click="selectAggregate('all')">
        全部 <span class="count">{{ gradeCounts.all }}</span>
      </button>
      <button type="button" class="grade-pill bull" :class="{ active: selectedGrade === 'bull' }" :aria-pressed="selectedGrade === 'bull'" @click="selectAggregate('bull')">
        可加仓 / 可入场 <span class="count">{{ gradeCounts.bull }}</span>
      </button>
      <button type="button" class="grade-pill neutral" :class="{ active: selectedGrade === 'neutral' }" :aria-pressed="selectedGrade === 'neutral'" @click="selectAggregate('neutral')">
        中性观察 <span class="count">{{ gradeCounts.neutral }}</span>
      </button>
      <button type="button" class="grade-pill bear" :class="{ active: selectedGrade === 'bear' }" :aria-pressed="selectedGrade === 'bear'" @click="selectAggregate('bear')">
        减仓回避 <span class="count">{{ gradeCounts.bear }}</span>
      </button>
      <button v-if="gradeCounts.invalid > 0" type="button" class="grade-pill warn" :class="{ active: selectedGrade === 'invalid' }" :aria-pressed="selectedGrade === 'invalid'" @click="selectAggregate('invalid')">
        数据异常 <span class="count">{{ gradeCounts.invalid }}</span>
      </button>
    </div>
  </div>
  <p v-if="q.error.value" class="notice warning-notice" role="alert">{{ q.error.value }}</p>
  <p v-if="horizonMismatch" class="notice warning-notice" role="status" data-testid="horizon-mismatch-notice">
    所选期限为 {{ horizon }} 个交易日。本批只发布了 {{ displayed?.decision_horizon }} 日分级。未发布的分级不作替代，历史样本只看所选期限。
  </p>
  <div v-if="!detailed" class="phone-summary">
    <DecisionSummary :board="displayed" :filter="filter" :outcome="selectedOutcome" :horizon="horizon"
      :items="filteredRows" :eager="eager" :favorites-only="onlyFavorites" @reset="resetBoard" @controls="mobileControls"/>
  </div>
  <p v-if="favoriteError" class="notice" role="alert">{{ favoriteError }}</p>
  <p v-if="!displayed" role="status">{{ q.loading.value ? '正在读取决策快照。' : '暂无可用决策快照。' }}</p>

  <div v-if="!showIframe" class="native-decision-wrapper" :class="{ detailed }">
    <DeferredContent v-if="displayed" class="table-scroll decision-table-wrap" :estimated-height="900" :eager="eager" tabindex="0" role="region" aria-label="完整指标表格">
      <table class="decision-table" :class="{ compact: !detailed }">
          <caption>样本收益及上涨频率为历史相似样本统计，未经校准。</caption>
        <thead>
          <tr>
            <th scope="col" class="fav-heading">自选</th>
            <th scope="col">基金 / 代码<small v-if="allSectorsDeferred">板块未更新</small></th>
            <th scope="col" class="numeric">历史收盘<small v-if="sharedCloseDate">{{ sharedCloseDate }}</small></th>
            <th scope="col" class="numeric">{{ sharedReturnLabel ?? '涨跌幅' }}</th>
            <th scope="col">决策分级</th>
            <template v-if="detailed">
              <th scope="col" class="technical">MACD (DIF/DEA)</th>
              <th scope="col" class="technical numeric">KDJ-J</th>
              <th scope="col" class="technical numeric">RSI</th>
            </template>
            <th v-else scope="col">研究支撑 / 压力</th>
            <th scope="col" class="numeric">{{ horizon }}日样本收益</th>
            <template v-if="detailed">
              <th scope="col" class="technical">威科夫结构</th>
              <th scope="col" class="technical">道氏趋势</th>
              <th scope="col" class="technical">ATR 波动</th>
            </template>
            <th v-else scope="col">{{ horizon }}日历史上涨频率</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in filteredRows"
            v-memo="[row, detailed, horizon, !!favorites.entries[String(row.ts_code)]]"
            :key="String(row.ts_code)"
            class="decision-row"
            tabindex="0"
            @click="navigateTo(String(row.ts_code))"
            @keydown.enter.self="navigateTo(String(row.ts_code))"
          >
            <td class="fav-cell" @click.stop="toggleFav(String(row.ts_code))">
              <button type="button" class="star-btn" :aria-label="favorites.entries[String(row.ts_code)] ? '取消自选' : '设为自选'">
                <Star :size="15" :class="{ filled: favorites.entries[String(row.ts_code)] }"/>
              </button>
            </td>
            <td class="name-cell">
              <strong>{{ row.name }}</strong>
              <small class="mono">{{ row.ts_code }}<template v-if="!allSectorsDeferred && sectorLabel(row)"> · {{ sectorLabel(row) }}</template></small>
            </td>
            <td class="numeric mono">
              {{ num(historicalClose(row).price, 3) }}<small v-if="!sharedCloseDate" class="close-date">{{ historicalClose(row).date ?? '无日期' }}</small>
            </td>
            <td class="numeric mono" :class="direction(record(row.returns).today)">
              {{ pct(record(row.returns).today) }}
              <small v-if="!sharedReturnLabel" class="close-date">{{ returnLabel(row.returns) }}</small>
            </td>
            <td>
              <span class="grade" :data-grade="row.grade">{{ row.grade_reason === 'selected_horizon_grade_not_published' ? '分级未发布' : row.grade ?? '未知' }}</span>
              <small class="row-status">{{ shortStatus(row) }}</small>
              <details class="reason-detail" @click.stop>
                <summary>原因</summary>
                <div class="reason-detail-body">{{ explainStatus(row) }}</div>
              </details>
            </td>
            <template v-if="detailed">
                <td class="mono">
                {{ num(record(row.macd).dif, 3) }} / {{ num(record(row.macd).dea, 3) }}
              </td>
              <td class="numeric mono">{{ num(record(row.kdj).j, 1) }}</td>
              <td class="numeric mono">{{ num(record(row.rsi).value, 1) }}</td>
              </template>
              <td v-else class="zones">
                <span><i>支撑</i> {{ zoneText(record(row.entry_exit_ref).support_zone) }}</span>
                <span><i>压力</i> {{ zoneText(record(row.entry_exit_ref).resistance_zone) }}</span>
              </td>
              <td class="study-return numeric mono" :class="direction(sampleReturn(row))">
                {{ pct(sampleReturn(row)) }}
              </td>
              <template v-if="detailed">
                <td>
                <details class="structure-detail" @click.stop>
                  <summary class="structure-badge wyckoff" :title="wyckoffDetail(row.structure_v1 as any)">{{ wyckoffLabel(row.structure_v1 as any) }}</summary>
                  <div class="structure-detail-body">{{ wyckoffDetail(row.structure_v1 as any) }}</div>
                </details>
              </td>
              <td>
                <details class="structure-detail" @click.stop>
                  <summary class="structure-badge dow" :title="dowDetail(row.structure_v1 as any)">{{ dowLabel(row.structure_v1 as any) }}</summary>
                  <div class="structure-detail-body">{{ dowDetail(row.structure_v1 as any) }}</div>
                </details>
              </td>
              <td>
                <details class="structure-detail" @click.stop :class="String((row.structure_v1 as any)?.atr_risk_bucket ?? '')">
                  <summary class="structure-badge atr" :class="String((row.structure_v1 as any)?.atr_risk_bucket ?? '')" :title="atrDetail(row.structure_v1 as any)">{{ atrRiskLabel(row.structure_v1 as any) }}</summary>
                  <div class="structure-detail-body">{{ atrDetail(row.structure_v1 as any) }}</div>
                </details>
              </td>
              </template>
              <td v-else><SampleFrequency :value="forecast(row)"/></td>
            </tr>
          <tr v-if="!filteredRows.length">
            <td :colspan="detailed ? 12 : 8" class="empty-cell">没有匹配条件的标的，请调整筛选条件。</td>
          </tr>
        </tbody>
      </table>
    </DeferredContent>
    <div class="table-footer">
      <span>{{ filteredRows.length }} / {{ gradeCounts.all }} 只基金 · 选择基金查看走势与依据</span>
      <span class="small-note">历史上涨频率取自相似样本，不代表未来概率</span>
    </div>
  </div>

  <iframe v-else-if="displayed" ref="frame" title="原版 ETF 决策快照" src="/internal/decision-board-frame" :style="{ height: height + 'px' }"
    style="width:100%;border:0;display:block" @load="ready=true;deliver()"/>
</section></template>
<style scoped>
.original-board { margin-top:0; border-radius:16px }
.result-stamp.late-history { color:var(--warn) }
.result-stamp { padding:14px 18px 0; font-size:12px; margin:0; color:var(--muted) }
.result-totals { display:grid; grid-template-columns:repeat(6,minmax(0,1fr)); gap:8px; padding:14px var(--research-inset) }
.result-totals button {
  --tone:var(--muted);
  display:grid; grid-template-columns:minmax(0,1fr); align-items:center;
  min-width:0; padding:10px 14px; border:1px solid transparent;
  background:var(--raised); color:var(--text); font-size:13px; border-radius:11px;
}
.result-totals [data-grade="可加仓"], .result-totals [data-grade="可入场"] { --tone:var(--bull) }
.result-totals [data-grade="可试探"] { --tone:var(--accent) }
.result-totals [data-grade="减仓"] { --tone:var(--bear) }
.result-totals [data-grade="数据异常"] { --tone:var(--warn) }
.result-totals button:disabled { color:var(--muted); background:transparent; border-color:var(--border); opacity:1 }
.result-totals button:not(:disabled):hover, .result-totals button[aria-pressed="true"] { border-color:var(--tone); background:color-mix(in srgb, var(--tone) 10%, var(--card)) }
.result-totals button[aria-pressed="true"] { box-shadow:inset 0 0 0 1px var(--tone) }
.result-totals button > span:first-child { display:flex; align-items:center; justify-content:space-between; gap:4px }
.result-totals strong { font:600 24px/1.2 var(--stats-font,system-ui); font-variant-numeric:tabular-nums; color:var(--tone) }
.result-totals :disabled strong { color:inherit }
.result-focus { border-block:1px solid var(--border); padding-inline:var(--research-inset); background:color-mix(in srgb, var(--accent) 4%, var(--card)) }
.result-focus summary { display:flex; align-items:center; gap:18px; min-height:44px; cursor:pointer; list-style:none }
.result-focus summary::-webkit-details-marker { display:none }
.focus-preview { color:var(--muted); font-size:12px; white-space:nowrap; text-overflow:ellipsis; overflow:hidden; flex:1 }
.focus-label { display:flex; align-items:center; gap:8px; white-space:nowrap; font-weight:600; font-size:13px; color:var(--accent) }
.focus-preview.paired { white-space:normal; overflow-wrap:anywhere; font-variant-numeric:tabular-nums }
.result-focus[open] summary > svg { transform:rotate(180deg) }
.result-focus-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(410px,100%),1fr)); gap:10px; padding-bottom:14px }
.result-focus-card { padding:14px 16px; min-width:0; border-radius:8px; border:1px solid var(--border); background:var(--card); overflow-wrap:anywhere }
.focus-heading, .result-levels { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:10px }
.focus-heading h3 { margin:0; font-size:15px }
.focus-heading small, .result-levels, .result-focus-card p { color:var(--muted); font-size:12px; font-weight:400 }
.result-levels { margin-block:12px; font-variant-numeric:tabular-nums }
.result-levels strong { display:block; color:var(--text); font-size:14px; margin-top:4px }
.board-heading { align-items:center; flex-wrap:wrap; padding:8px var(--research-inset); gap:10px 20px; border-bottom:1px solid var(--border) }
.mode-button, .legacy-mode { min-height:44px }
.board-heading h2 { font-size:16px; margin:0 }
.mode-button[aria-pressed="true"] { color:var(--accent); border-color:var(--accent) }
.legacy-mode { color:var(--muted); font-size:12px }
.board-filter-controls { flex:1 1 530px; min-width:0 }
.board-heading .actions { margin-right:auto }
.board-heading .grade-filter-group { flex-basis:100% }
.list-size { font-weight:600; font-size:13px }
.clear-board { font-size:12px }
.board-search { margin-left:auto; min-width:0 }
.board-search:focus-within { outline:2px solid var(--accent); outline-offset:2px }
.board-horizon select, .fav-toggle-btn, .board-search { min-height:44px; font-size:12px }
.decision-table .fav-heading { width:50px; text-align:center }
.decision-table { table-layout:fixed; min-width:1500px }
.decision-table caption { caption-side:bottom; color:var(--muted); text-align:left; white-space:normal; font-size:12px; padding:10px 16px }
.decision-table.compact { min-width:0; width:100%; font-variant-numeric:tabular-nums }
.compact th:first-child { width:46px }
.compact th:nth-child(2) { width:17% }
.compact th:nth-child(3) { width:12% }
.compact th:nth-child(4) { width:10% }
.compact th:nth-child(5) { width:13% }
.compact th:nth-child(6) { width:17% }
.compact th:nth-child(7) { width:11% }
.decision-table.compact th, .decision-table.compact td { padding:10px; white-space:normal; overflow-wrap:anywhere }
.decision-table.compact th { font-size:12px; line-height:1.5; text-wrap:balance }
.decision-table.compact td { font-size:13px; line-height:1.45 }
.compact .grade { font-size:12px; white-space:normal; display:table; padding:3px 7px; margin-bottom:3px }
.compact td.name-cell strong { font-size:14px; line-height:1.5 }
.zones i { color:var(--muted); font-size:11px; font-style:normal; margin-right:4px }
.decision-table th small { display:block; font-size:11px; font-weight:400; margin-top:3px }
.compact td.name-cell small, .close-date { color:var(--muted); font-size:11px; line-height:1.4 }
.compact .zones span { display:block; font-size:12px; line-height:1.8 }
.compact td.numeric { font-size:14px; font-weight:550 }
.decision-table.compact .fav-cell { padding-inline:4px; text-align:center }
.star-btn { color:var(--muted); width:30px; height:34px; justify-content:center; align-items:center }
.compact .reason-detail { display:inline; margin-left:6px }
.compact .reason-detail summary { display:inline-block }
.compact .row-status { display:inline-block }
@media(max-width:680px) { .star-btn { min-width:38px; min-height:42px } }
.decision-table-wrap:focus-visible { outline-offset:-3px }
@media(min-width:681px) {
  .result-intro:has(.moves) {
    display:grid; grid-template-columns:minmax(259px,42%) minmax(0,1fr);
    align-items:center; container:distribution / inline-size;
  }
  .result-stamp { grid-column:1 / -1 }
  .moves + .result-totals { padding-block:12px }
  .moves + .result-totals button { min-height:70px; padding:6px 3px }
  .moves + .result-totals button > span:first-child { flex-direction:column; justify-content:center }
  @container distribution (max-width:900px) {
    .moves + .result-totals { grid-template-columns:repeat(3,minmax(0,1fr)); gap:6px }
    .moves + .result-totals button { min-height:44px; padding:5px 6px }
    .moves + .result-totals button > span:first-child { flex-direction:row; justify-content:space-between }
  }
}
@media(min-width:681px) {
  .phone-summary { display:none }
}
@media(min-width:1141px) {
  .decision-table.compact td { padding-block:7px }
}
@media(min-width:681px) and (max-width:1140px) {
  .result-totals button { font-size:12px; padding:10px 7px }
  .result-totals strong { font-size:19px }
  .result-totals { padding-block:12px; gap:6px }
  .decision-table.compact td, .decision-table.compact th { padding:10px 6px; font-size:12px }
  .compact td.name-cell strong { font-size:13px }
  .compact .zones span { font-size:11px }
  .compact :deep(.study-frequency small) { text-wrap:balance }
  .board-filter-controls { column-gap:7px }
}
@media(max-width:680px) {
  .result-totals { grid-template-columns:repeat(3,minmax(0,1fr)); padding-block:9px; gap:6px }
  .result-totals button { font-size:12px; padding:6px 8px; min-height:44px }
  .result-totals strong { font-size:18px }
  .result-focus summary { gap:10px }
  .result-focus summary:has(.paired) {
    display:grid; grid-template-columns:minmax(0,1fr) auto; gap:0 5px; padding-block:3px; line-height:1.4;
  }
  .result-focus summary:has(.paired) > svg { grid-column:2; grid-row:1/3 }
  .result-focus-card { padding:12px }
  .result-levels { display:grid; grid-template-columns:1fr 1fr; gap:8px }
  .result-levels span:first-child { grid-column:1/-1 }
  .result-levels strong { font-size:13px }
  .original-board:has(> .result-focus:not([open]) + .board-heading .board-filter-controls:not(.detailed)) {
    display:grid; grid-template-columns:minmax(0,1fr) auto;
    > * { grid-column:1/-1; min-width:0 }
    > .result-focus { grid-column:1 }
    > .board-heading {
      grid-column:2; padding:1px 5px;
      .actions { align-self:stretch; align-items:stretch }
      h2 { position:absolute; clip-path:inset(50%); width:1px; height:1px; overflow:hidden }
    }
  }
  .board-heading { gap:6px; padding-block:6px; border-bottom:0 }
  .board-heading h2 { font-size:14px }
  .legacy-mode:not(.returning), .native-decision-wrapper:not(.detailed) { display:none }
  .board-filter-controls:not(.detailed) { display:none }
  .board-heading .actions { margin:0 0 0 auto }
  .board-search { margin-left:0; flex:1; min-width:100px }
  .board-search input { min-width:0; width:100% }
  .grade-pill { min-height:44px }
}
@media(max-width:360px) {
  .result-totals button { font-size:11px; padding:7px 5px }
  .result-totals strong { font-size:16px }
}
.decision-table th,.decision-table .name-cell { white-space:normal; overflow-wrap:anywhere; }
.decision-table td { position: relative; }
.row-status { display:block; color:var(--muted); font-size:11px; margin-top:2px }
.reason-detail { font-size:12px; white-space:normal; overflow-wrap:anywhere }
.reason-detail summary { color:var(--accent); cursor:pointer }
.reason-detail-body { padding-block:6px; line-height:1.6 }
.structure-detail { display: inline-block; }
.structure-detail > summary { list-style: none; cursor: help; }
.structure-detail > summary::-webkit-details-marker { display: none; }
.structure-detail[open] .structure-detail-body { position: absolute; z-index: 30; min-width: 220px; max-width: 320px;
  background: var(--bg, #161b22); color: var(--text, #c9d1d9); border: 1px solid var(--border, #24292f);
  border-radius: 6px; padding: 8px 10px; font-size: 11px; box-shadow: 0 4px 12px rgba(0,0,0,.4); }
.structure-detail:focus-within { outline: 2px solid var(--accent, #27c5d8); outline-offset: 1px; }
</style>
