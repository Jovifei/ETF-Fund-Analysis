<script setup lang="ts">
import {ref,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {useQuery} from '../lib/query'
import {num,pct,direction,quoteChange,historicalQuote} from '../lib/format'
import type {SearchItem} from '../lib/types'
import PageState from '../components/PageState.vue'
import Badge from '../components/Badge.vue'
import FavoriteButton from '../components/FavoriteButton.vue'
const route=useRoute(),router=useRouter(),text=ref(String(route.query.q??'')),search=ref(text.value),offset=ref(0),sort=ref('relevance'),minimum=ref(0),q=useQuery<{items:SearchItem[];total:number;has_more:boolean;match_context?:{expanded:boolean;terms:string[];note:string}}>(()=>'/api/search/instruments?limit=100&offset='+offset.value+'&q='+encodeURIComponent(search.value)+'&sort='+sort.value+'&min_scale='+minimum.value*1e8)
watch(()=>route.query.q,value=>{text.value=String(value??'');search.value=text.value;offset.value=0})
function openInstrument(code:string){ void router.push('/etf/'+code) }
function openRow(event:MouseEvent|KeyboardEvent, code:string){ const target=event.target as HTMLElement|null; if (target?.closest('a,button,input,select')) return; openInstrument(code) }
</script>
<template><div class="page-heading"><div><h1>ETF 分析</h1><p>选择一只 ETF，进入唯一的 K 线、指标、价位与研究页面。</p></div></div><div class="card"><form class="toolbar catalog-filters" @submit.prevent="search=text;offset=0"><input v-model="text" aria-label="筛选基金目录" placeholder="代码、名称或行业" maxlength="64"/><button class="button primary" aria-label="搜索目录">搜索</button><select v-model="sort" aria-label="基金排序" @change="offset=0"><option value="relevance">关联优先</option><option value="scale">市场市值优先</option><option value="turnover">成交额优先</option></select><label>已知市值至少 <select v-model.number="minimum" aria-label="市值筛选" @change="offset=0"><option :value="0">不限</option><option :value="1">1亿元</option><option :value="5">5亿元</option><option :value="10">10亿元</option></select></label><span class="muted" style="font-size:11px">全品类 ETF / LOF 目录；未加入研究池的基金同样可搜索</span></form><div v-if="q.data.value?.match_context?.expanded" class="notice">关联词：{{q.data.value?.match_context?.terms.join('、')}}。按名称、主题与跟踪指数匹配，不代表该 ETF 持有本板块全部公司。</div><PageState title="当前已同步目录中没有匹配项" description="不是市场上不存在基金。可缩短名称，或回总览检查目录同步和上游失败；目录仅几十只通常是初始化样本。支付宝场外联接基金与场内ETF不是同一证券。" :loading="q.loading.value" :error="q.error.value" :empty="!q.data.value?.items.length" @retry="q.reload"><div class="table-scroll"><table><thead><tr><th>基金</th><th>行业</th><th class="numeric">观测价格</th><th class="numeric">报价涨跌</th><th class="numeric">市场市值</th><th>数据</th><th>操作</th></tr></thead><tbody><tr v-for="item in q.data.value?.items" :key="item.ts_code" class="catalog-row" tabindex="0" @click="openRow($event,item.ts_code)" @keydown.enter.self="openInstrument(item.ts_code)"><td class="name-cell"><RouterLink :to="'/etf/'+item.ts_code" @click.stop>{{item.name}}</RouterLink><small>{{item.ts_code}} · {{item.kind}}</small><small v-if="item.match_reason">{{item.match_reason}}</small></td><td>{{item.theme??'—'}}</td><td class="numeric">{{num(item.quote.price,3)}}<small v-if="historicalQuote(item.quote)">历史收盘</small></td><td class="numeric" :class="direction(quoteChange(item.quote))">{{pct(quoteChange(item.quote))}}</td><td class="numeric">{{item.market_cap_cny==null?'未知':num(item.market_cap_cny/1e8)+' 亿'}}<small>{{item.metadata_as_of??''}}</small></td><td><Badge :value="item.quote.status"/></td><td><FavoriteButton :code="item.ts_code"/><RouterLink class="button small" :to="'/etf/'+item.ts_code" @click.stop>打开分析</RouterLink></td></tr></tbody></table></div></PageState><div class="table-footer"><span>匹配 {{q.data.value?.total??0}} 个 · 第 {{Math.floor(offset/100)+1}} 页 · 来源覆盖以实际同步为准</span><div class="actions"><button class="button small" :disabled="offset===0" @click="offset=Math.max(0,offset-100)">上一页</button><button class="button small" :disabled="!q.data.value?.has_more" @click="offset+=100">下一页</button></div></div><p class="card-body small-note">市值不是基金净资产；未知市值保留在末尾，不因缺少字段被全量隐藏。目录不等于计算池。新基金可打开详情查看数据缺口，并明确初始化；搜索本身不抓行情。<RouterLink to="/#market-boards">返回总览同步目录</RouterLink></p></div></template>
<style scoped>
.catalog-filters {
  display:grid; align-items:stretch; justify-content:start;
  grid-template-columns:minmax(165px,360px) max-content max-content max-content;
}
.catalog-filters .muted { grid-column:1/-1 }
.catalog-filters :is(input,button,select) { min-height:36px; min-width:0 }
.catalog-filters label select { align-self:stretch }
@media (max-width:850px) {
  .catalog-filters { grid-template-columns:minmax(0,1fr) auto; grid-template-rows:1fr 1fr }
  .catalog-filters label { justify-content:space-between }
}
@media (max-width:680px) {
  .catalog-filters :is(input,button,select) { min-height:44px }
}
@media (max-width:420px) {
  .catalog-filters > :is(select,label) { grid-column:1/-1 }
  .catalog-filters .button { padding-inline:10px }
}
.catalog-row { cursor: pointer; }
.catalog-row:focus-visible td { outline: 2px solid var(--accent, #27c5d8); outline-offset: -2px; }
</style>
