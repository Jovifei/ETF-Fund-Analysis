<script setup lang="ts">
import {nextTick, ref} from 'vue'
import {useQuery} from '../lib/query'
import {api,errorText} from '../lib/api'
import {num,pct,direction,quoteChange,historicalQuote,stamp} from '../lib/format'
import type {SearchItem} from '../lib/types'
import PageState from '../components/PageState.vue'
import Badge from '../components/Badge.vue'
import {useFavorites} from '../stores/favorites'
const favorites=useFavorites()
const q=useQuery<{items:(SearchItem&{id:number;note?:string;unpriced_reason?:string|null})[];pricing_note?:string|null}>('/api/workspace/watchlist'),message=ref(''),busy=ref(false)
const title = ref<HTMLElement | null>(null)
const table = ref<HTMLTableElement | null>(null)
async function remove(id: number, index: number, event: MouseEvent) {
  if (busy.value) return
  const trigger = event.currentTarget
  const focused = trigger === document.activeElement
  if (!window.confirm('只取消自选，不会删除持仓。继续吗？')) return
  busy.value = true
  message.value = ''
  try {
    await api('/api/watchlist/entries/'+id, { method: 'DELETE' })
    await q.reload()
    await favorites.reload()
  } catch (e) {
    message.value = errorText(e)
  } finally {
    busy.value = false
    await nextTick()
    // Never steal focus from a control the user reached while waiting.
    if (focused && title.value && document.activeElement === document.body) {
      if (trigger instanceof HTMLButtonElement && trigger.isConnected) {
        trigger.focus()
      } else {
        const names = table.value?.querySelectorAll<HTMLAnchorElement>('.name-cell a')
        const next = names?.[index] ?? names?.[index - 1] ?? title.value
        next.focus()
      }
    }
  }
}
</script>
<template><div class="page-heading"><div><h1 ref="title" tabindex="-1">我的自选</h1><p>可暂存关注或已持有的基金代码；未录入份额与成本时不计算持仓金额。</p></div><RouterLink class="button primary" to="/analysis">＋ 发现 ETF</RouterLink></div><div v-if="message" class="notice" role="alert">{{message}}</div><p v-if="q.data.value?.pricing_note" class="notice" role="status">{{q.data.value.pricing_note}}</p><div class="card"><PageState :loading="q.loading.value" :error="q.error.value" :empty="!q.data.value?.items.length" title="还没有自选 ETF" description="使用顶部搜索，选择“加入自选”；查看图表不要求先添加自选。" @retry="q.reload">
<div class="table-scroll watchlist">
  <table ref="table" aria-label="我的自选">
    <thead>
      <tr>
        <th scope="col">ETF</th>
        <th scope="col">行业</th>
        <th scope="col" class="numeric">观测价格</th>
        <th scope="col" class="numeric">报价涨跌</th>
        <th scope="col">数据状态</th>
        <th scope="col">操作</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="(item, index) in q.data.value?.items" :key="item.id">
        <td class="name-cell">
          <RouterLink :to="'/etf/'+item.ts_code">{{item.name}}</RouterLink>
          <small>{{item.ts_code}}</small>
        </td>
        <td class="theme">{{item.theme}}</td>
        <td class="numeric"><span class="compact-label" aria-hidden="true">观测价格</span>{{num(item.quote.price,3)}}<small v-if="historicalQuote(item.quote)">历史收盘</small></td>
        <td class="numeric" :class="direction(quoteChange(item.quote))"><span class="compact-label" aria-hidden="true">报价涨跌</span>{{pct(quoteChange(item.quote))}}</td>
        <td class="quote-status">
          <Badge :value="item.quote.status"/>
          <small v-if="item.quote.source_time || !item.unpriced_reason">{{stamp(item.quote.source_time)}}</small>
          <small v-if="item.unpriced_reason">{{item.unpriced_reason==='not_published_in_bundle'?'本批次未覆盖':'暂无报价'}}</small>
        </td>
        <td class="watch-actions">
          <div class="button-row">
            <RouterLink class="button small" :to="{path:'/holdings',query:{code:item.ts_code}}">录入持仓</RouterLink>
            <button class="text-button" :disabled="busy" @click="remove(item.id, index, $event)">取消自选</button>
          </div>
        </td>
      </tr>
    </tbody>
  </table>
</div>
</PageState></div></template>

<style scoped>
.watchlist { container: watchlist / inline-size; }
table { table-layout: fixed; white-space: normal; overflow-wrap: anywhere; }
th, td { padding-inline: 12px; }
th:first-child, th:last-child { width: 24%; }
th:nth-child(5) { width: 19%; }
.compact-label { display: none; }
.button-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.button-row > * { min-width: 0; min-height: 44px; padding-inline: 6px; white-space: normal; }

@container watchlist (max-width: 850px) {
  table, tbody { display: block; }
  thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  tbody tr {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
    padding: 16px;
  }
  tbody tr + tr { border-top: 1px solid var(--border); }
  tbody td { padding: 0; border: 0; min-width: 0; }
  .name-cell a { font-size: 14px; }
  .theme { color: var(--muted); text-align: right; }
  td small, .quote-status .badge { font-size: 11px; }
  td.numeric { text-align: left; font-size: 16px; }
  .compact-label { display: block; color: var(--muted); font: 12px/1.5 sans-serif; margin-bottom: 4px; }
  .quote-status, .watch-actions { grid-column: 1 / -1; }
  .quote-status { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; }
  .quote-status small { margin: 0; }
  .button-row { gap: 12px; }
  .button-row > * { font-size: 13px; }
}
</style>
