<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Star, Search } from 'lucide-vue-next'
import { useQuery } from '../lib/query'
import { useFavorites } from '../stores/favorites'
import { errorText } from '../lib/api'
import { num, pct, direction, wyckoffLabel, dowLabel, atrRiskLabel, wyckoffDetail, dowDetail, atrDetail, record, numeric, stamp } from '../lib/format'
import { decisionRows, historicalClose, explainStatus, shortStatus, publishedResultGrades, resultGrade } from '../lib/decisionSummary'
import DecisionSummary from './DecisionSummary.vue'
import { withGeneration } from '../lib/generation'
import DeferredContent from './DeferredContent.vue'

const props = defineProps<{generation?: string|number|null; ready?: boolean; eager?: boolean}>()
const favorites = useFavorites(), favoriteError = ref('')
const router = useRouter(), frame = ref<HTMLIFrameElement | null>(null), height = ref(900)
const horizon = ref(1), filter = ref(''), revision = ref(0), ready = ref(false)
const showIframe = ref(false), selectedGrade = ref('all'), onlyFavorites = ref(false)
const selectedOutcome = ref<string | null>(null)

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
const focusRows = computed(() => resultRows.value.filter(row => ['可加仓', '减仓'].includes(String(row.grade))))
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
  onlyFavorites.value = false
  showIframe.value = false
  revision.value += 1
  filter.value = ''
}
function selectAggregate(grade: string) {
  selectedOutcome.value = null
  selectedGrade.value = grade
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

function forecast(row: Record<string, unknown>) {
  return record(record(row.forecasts)[String(horizon.value)])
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

watch([horizon, () => displayed.value?.generation], () => { selectedOutcome.value = null })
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
<template><section id="etf-decisions" class="card section original-board" aria-labelledby="decision-heading">
  <div v-if="displayed && resultRows.length" class="result-intro" data-testid="result-counts">
    <div><h2>基金研究结果</h2><p>交易日 {{ resultTradeDate }} · {{ resultRows.length }} 只标的<span v-if="displayed.is_stale"> · 仅供回看</span></p></div>
    <div class="result-totals" role="group" aria-label="按研究结论筛选">
      <button v-for="{ grade, count } in resultCounts" :key="grade" type="button"
        :aria-pressed="selectedOutcome === grade" :disabled="count === 0 && selectedOutcome !== grade"
        @click="selectOutcome(grade)">{{ grade }} <strong>{{ count }}</strong></button>
    </div>
  </div>
  <section v-if="focusRows.length" class="result-focus" aria-labelledby="focus-heading">
    <div class="result-focus-heading"><h2 id="focus-heading">优先关注</h2><p>显示本批次的可加仓与减仓研究结论</p></div>
    <div class="result-focus-grid">
      <article v-for="row in focusRows.slice(0, 4)" :key="String(row.ts_code)" class="result-focus-card" data-testid="result-focus-card">
        <div class="result-focus-top"><div><span class="result-code">{{ row.ts_code }}</span><h3>{{ row.name }}</h3></div><span class="result-grade">{{ row.grade }}</span></div>
        <p class="result-price"><strong>{{ num(historicalClose(row).price, 3) }}</strong><span>历史收盘 · {{ historicalClose(row).date ?? '日期未知' }}</span></p>
        <div class="result-levels"><span>研究支撑带 <strong>{{ zoneText(record(row.entry_exit_ref).support_zone) }}</strong></span><span>研究压力带 <strong>{{ zoneText(record(row.entry_exit_ref).resistance_zone) }}</strong></span></div>
        <p v-if="typeof row.grade_reason === 'string' && row.grade_reason" class="result-reason">{{ row.grade_reason }}</p>
        <button type="button" class="result-focus-link" data-testid="result-focus-link" @click="navigateTo(String(row.ts_code))">查看详情 →</button>
      </article>
    </div>
    <p v-if="focusRows.length > 4" class="small-note"><a href="#decision-heading">在基金列表中查看其余 {{ focusRows.length - 4 }} 只</a></p>
  </section>
  <div class="card-header"><div><h2 id="decision-heading">ETF 决策研判矩阵</h2><p>查看研究分级、收盘行情和关键价位。点击标的查看详情。</p></div>
    <div class="actions">
      <button type="button" class="text-button" @click="showIframe = !showIframe">
        {{ showIframe ? '切回原生表格' : '原版嵌入视图' }}
      </button>
      <button class="button small" :disabled="q.loading.value" @click="q.reload">重新读取快照</button>
    </div>
  </div>
  <p v-if="q.error.value" class="notice warning-notice" role="alert">{{ q.error.value }}</p>
  <p v-if="horizonMismatch" class="notice warning-notice" role="status" data-testid="horizon-mismatch-notice">
    所选期限（{{ horizon }} 日）的分级在本批次未发布：批次分级按 {{ (q.data.value as Record<string, unknown>)?.decision_horizon }} 日档采集，因此下表「决策分级」列显示为数据异常；「{{ horizon }} 日研究收益」列为该期限的真实预测值。不用其他期限顶替分级。
  </p>
  <DecisionSummary :board="displayed" :filter="filter" :outcome="selectedOutcome" :horizon="horizon" :eager="eager" @controls="mobileControls"/>
  <p v-if="favoriteError" class="notice" role="alert">{{favoriteError}}</p>
  <p v-if="!displayed" role="status">{{ q.loading.value ? '正在读取决策快照。' : '暂无可用决策快照。' }}</p>

  <div v-if="!showIframe" class="native-decision-wrapper">
    <div class="board-toolbar">
      <div class="grade-filter-group" role="group" aria-label="分级筛选">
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

      <div class="board-filter-controls">
        <label class="board-search">
          <Search :size="13"/>
          <input v-model="filter" placeholder="搜索代码、名称…" aria-label="搜索决策标的">
        </label>
        <label class="board-horizon">
          <span>研究期限</span>
          <select v-model.number="horizon" aria-label="研究期限">
            <option :value="1">1 日</option>
            <option :value="3">3 日</option>
            <option :value="7">7 日</option>
            <option :value="20">20 日</option>
            <option :value="60">60 日</option>
          </select>
        </label>
        <button type="button" class="fav-toggle-btn" :class="{ active: onlyFavorites }" @click="onlyFavorites = !onlyFavorites">
          <Star :size="13"/>
          <span>{{ onlyFavorites ? '已选自选' : '只看自选' }}</span>
        </button>
      </div>
    </div>

    <DeferredContent v-if="displayed" class="table-scroll decision-table-wrap" :estimated-height="900" :eager="eager" tabindex="0" role="region" aria-label="完整指标表格">
      <table class="decision-table">
        <thead>
          <tr>
            <th scope="col" style="width: 38px">自选</th>
            <th scope="col">标的 / 代码</th>
            <th scope="col" class="numeric">最新收盘</th>
            <th scope="col" class="numeric">涨跌幅</th>
            <th scope="col">决策分级</th>
            <th scope="col">MACD (DIF/DEA)</th>
            <th scope="col" class="numeric">KDJ-J</th>
            <th scope="col" class="numeric">RSI</th>
            <th scope="col" class="numeric">{{ horizon }}日研究收益</th>
            <th scope="col">威科夫结构</th>
            <th scope="col">道氏趋势</th>
            <th scope="col">ATR 波动</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in filteredRows"
            v-memo="[row, horizon, !!favorites.entries[String(row.ts_code)]]"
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
              <small class="mono">{{ row.ts_code }} · {{ record(row.sector).label ?? row.theme_l1 ?? '' }}</small>
            </td>
            <td class="numeric mono">
              {{ num(historicalClose(row).price, 3) }}<small class="muted mono"> · {{ historicalClose(row).date ?? '无日期' }}</small>
            </td>
            <td class="numeric mono" :class="direction(record(row.returns).today)">
              {{ pct(record(row.returns).today) }}
            </td>
            <td>
              <span class="grade" :data-grade="row.grade">{{ row.grade ?? '未知' }}</span>
              <small class="row-status">{{ shortStatus(row) }}</small>
              <details class="reason-detail" @click.stop>
                <summary>原因</summary>
                <div class="reason-detail-body">{{ explainStatus(row) }}</div>
              </details>
            </td>
            <td class="mono">
              {{ num(record(row.macd).dif, 3) }} / {{ num(record(row.macd).dea, 3) }}
            </td>
            <td class="numeric mono">{{ num(record(row.kdj).j, 1) }}</td>
            <td class="numeric mono">{{ num(record(row.rsi).value, 1) }}</td>
            <td class="numeric mono" :class="direction(forecast(row).expected_return)">
              {{ pct(forecast(row).expected_return) }}
            </td>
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
          </tr>
          <tr v-if="!filteredRows.length">
            <td colspan="12" class="empty-cell">没有匹配条件的标的，请调整筛选条件。</td>
          </tr>
        </tbody>
      </table>
    </DeferredContent>
    <div class="table-footer">
      <span>已展示 {{ filteredRows.length }} / {{ rows.length }} 只标的 · 点击任意标的进入多周期技术分析</span>
      <span class="small-note">not_calibrated · 收益区间不代表确定性保证</span>
    </div>
  </div>

  <iframe v-else-if="displayed" ref="frame" title="原版 ETF 决策快照" src="/internal/decision-board-frame" :style="{ height: height + 'px' }"
    style="width:100%;border:0;display:block" @load="ready=true;deliver()"/>
</section></template>
<style scoped>
.result-intro{display:flex;align-items:center;justify-content:space-between;gap:24px;margin:0 0 24px;padding:24px 28px;background:#193c40;color:#f3f8f4;border-radius:14px}
.result-intro h2{font-size:23px;margin:0}.result-intro p:last-child{color:#c5d9d0;font-size:12px;margin:7px 0 0}
.result-totals{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.result-totals button{padding:8px 10px;border:1px solid #80a69e;border-radius:7px;background:transparent;color:#e2eee8;font-size:12px;text-align:left;white-space:nowrap}
.result-totals button[aria-pressed="true"]{background:#e2eee8;color:#193c40}
.result-totals button:focus-visible{outline:2px solid #f8d89e;outline-offset:2px}
.result-totals button:disabled{opacity:.65}
.result-totals strong{font-size:16px;font-variant-numeric:tabular-nums}
.result-focus{padding:0 20px 24px}.result-focus-heading h2{font-size:18px;margin:0}.result-focus-heading p{color:var(--muted);font-size:12px;margin:4px 0 14px}.result-focus-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.result-focus-card{min-width:0;background:#f5f9f5;color:#19342e;border:1px solid #d8e7dc;border-radius:12px;padding:18px}.result-focus-top{display:flex;justify-content:space-between;gap:8px}.result-focus-card h3{margin:3px 0;font-size:16px}.result-code{color:#5c7870;font-size:12px}.result-grade{align-self:flex-start;color:#175e4b;background:#dcefe5;padding:3px 7px;border-radius:6px;font-size:12px;font-weight:700}.result-price{display:flex;align-items:baseline;gap:8px;margin:17px 0 12px}.result-price strong{font-size:24px;font-variant-numeric:tabular-nums}.result-price span{font-size:12px;color:#5a756d}.result-levels{display:grid;grid-template-columns:1fr 1fr;gap:10px;border-top:1px solid #dbe8df;padding-top:12px}.result-levels span{font-size:12px;color:#5a756d}.result-levels strong{display:block;color:#19342e;font-size:14px;font-variant-numeric:tabular-nums}.result-focus-link{padding:0;margin-top:16px;border:0;background:none;color:#126c58;font-weight:700;cursor:pointer}.result-focus-link:focus-visible{outline:2px solid #b8713e;outline-offset:3px}
.result-reason{margin:12px 0 0;color:#45675d;font-size:12px;overflow-wrap:anywhere}
@media(max-width:600px){.result-intro{padding:20px;align-items:stretch;flex-direction:column;gap:16px}.result-focus{padding:0 14px 20px}.result-focus-grid{grid-template-columns:1fr}}
.decision-table { table-layout:fixed; min-width:1500px; }
.decision-table th,.decision-table .name-cell { white-space:normal; overflow-wrap:anywhere; }
.decision-table td { position: relative; }
.row-status { display: block; font-size: 10px; color: var(--muted, #8b949e); margin-top: 2px; }
.reason-detail { margin-top: 2px; font-size: 10px; }
.reason-detail > summary { color: var(--muted, #8b949e); cursor: pointer; }
.reason-detail > summary::-webkit-details-marker { display: none; }
.reason-detail > summary::before { content: '▸ '; }
.reason-detail[open] > summary::before { content: '▾ '; }
.reason-detail[open] > summary { color: var(--text, #c9d1d9); }
.reason-detail-body { position: absolute; z-index: 30; left: 4px; min-width: 220px; max-width: 320px;
  background: var(--bg, #161b22); color: var(--text, #c9d1d9); border: 1px solid var(--border, #24292f);
  border-radius: 6px; padding: 8px 10px; font-size: 11px; box-shadow: 0 4px 12px rgba(0,0,0,.4); }
.structure-detail { display: inline-block; }
.structure-detail > summary { list-style: none; cursor: help; }
.structure-detail > summary::-webkit-details-marker { display: none; }
.structure-detail[open] .structure-detail-body { position: absolute; z-index: 30; min-width: 220px; max-width: 320px;
  background: var(--bg, #161b22); color: var(--text, #c9d1d9); border: 1px solid var(--border, #24292f);
  border-radius: 6px; padding: 8px 10px; font-size: 11px; box-shadow: 0 4px 12px rgba(0,0,0,.4); }
.structure-detail:focus-within { outline: 2px solid var(--accent, #27c5d8); outline-offset: 1px; }
</style>
